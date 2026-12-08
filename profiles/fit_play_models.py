"""Fit the outfield catch model and the infield out model, and score each play with them.

Each step reads ``raw.pitches``, fits a logistic curve and writes one temp table:
``_tmp_of_plays`` or ``_tmp_if_plays``. The fielder season aggregate reads them.
"""

from __future__ import annotations

import logging
import math
from datetime import date

import numpy as np
import pandas as pd

from db.statcast_codes import batter_retired, play_outs
from profiles.base import ComputorBase
from profiles.field_geometry import (
    AVG_FIELDER_POS,
    AVG_THROW_VELO,
    DEFAULT_SPRINT_SPEED_FPS,
    FIRST_BASE,
    IF_AWAY_FROM_BAG_PENALTY_S,
    INFIELD_EXCHANGE_TIME,
    OF_GOING_BACK_PENALTY_FPS,
    _classify_direction_of,
    _estimate_gb_travel_time,
    _estimate_hang_time,
    _euclidean_hc,
    _fit_logistic_model,
    _hc_to_feet,
    _nearest_position,
    _predict_proba,
    _quick_auc,
    _sprint_speed_map,
    _throw_time,
)
from profiles.sql import (
    SQL_IN_PLAY,
    sql_seasons,
)

log = logging.getLogger("player_profile_computor")


class PlayModelsMixin(ComputorBase):
    """Fits the catch and out models and writes the per-play temp tables."""

    # ------------------------------------------------------------------
    # The outfield catch probability and OAA
    # ------------------------------------------------------------------

    def _compute_outfield_catch_probability(
        self, seasons: list[int], asof: date | None = None
    ) -> None:
        """Fit the outfield catch-probability model and score each play's OAA.

        The steps follow Statcast's method:
          1. Estimate the hang time from the launch speed and angle.
          2. Measure the distance from the fielder's average start to the ball.
          3. Divide the distance by the opportunity time (the hang time + 0.4 s):
             the speed needed.
          4. Add 1 ft/s to the speed needed when the fielder goes back (Tango).
          5. Fit a logistic curve: P(catch) from the speed needed.
          6. Credit 1 - P for a catch and -P for a miss.

        Writes ``_tmp_of_plays``. ``asof`` keeps ``raw.pitches`` to
        ``game_date <= asof``.
        """
        log.info("Computing outfield catch probability …")
        season_list = sql_seasons(seasons)
        date_cutoff = f"AND game_date <= DATE '{asof.isoformat()}'" if asof is not None else ""

        df = self._conn.execute(f"""
            SELECT
                game_pk || '-' || at_bat_number || '-' || pitch_number AS pitch_id_str,
                game_pk,
                season,
                stand,
                fielder_7, fielder_8, fielder_9,
                fielded_by,
                hc_x, hc_y,
                launch_speed, launch_angle, spray_angle,
                hit_distance_sc,
                bb_type,
                events
            FROM pg.raw.pitches
            WHERE season IN ({season_list})
              {date_cutoff}
              -- SIM-457: every ball in play is a catch OPPORTUNITY. The old
              -- `type='X'` kept only the plays that became outs, so 44% of
              -- chances — the ones that fell for hits — were invisible and
              -- catch probability read near 100%.
              AND {SQL_IN_PLAY}
              AND events IS NOT NULL
              -- A home run leaves the field: no outfielder can catch it, so
              -- it is not a catch opportunity. `type='X'` used to exclude
              -- home runs implicitly (X = out, no run); the widened filter
              -- must exclude them explicitly or ~5.5k/season enter as
              -- "missed catches" charged to whoever plays nearest the wall.
              AND events <> 'home_run'
              AND hc_x IS NOT NULL AND hc_y IS NOT NULL
              AND launch_speed IS NOT NULL AND launch_angle IS NOT NULL
              -- Outfield plays: fly balls, line drives, and popups
              -- Exclude ground balls (handled by infield model)
              AND bb_type IN ('fly_ball', 'line_drive', 'popup')
              AND launch_angle > 10
              -- Ball reached outfield (hc_y < ~150 in hc coordinates)
              AND hc_y < 160
        """).fetchdf()

        if len(df) < 500:
            log.warning("  Too few outfield plays (%d) — skipping", len(df))
            return

        log.info("  Loaded %d outfield plays", len(df))

        rows = []
        for _, r in df.iterrows():
            # The play belongs to the outfielder whose average start is nearest the ball.
            stand = r["stand"] if r["stand"] in ("L", "R") else "R"
            best_pos, distance_hc = _nearest_position(
                r["hc_x"], r["hc_y"], stand, ("LF", "CF", "RF")
            )

            pos_to_col = {"LF": "fielder_7", "CF": "fielder_8", "RF": "fielder_9"}
            fielder_id = r[pos_to_col[best_pos]]
            if pd.isna(fielder_id):
                continue

            fx, fy = AVG_FIELDER_POS[best_pos].get(stand, AVG_FIELDER_POS[best_pos]["R"])
            distance_ft = _hc_to_feet(distance_hc)

            hang_time = _estimate_hang_time(r["launch_speed"], r["launch_angle"])
            if hang_time is None or hang_time < 1.0:
                continue

            # Opportunity time ≈ hang time + 0.4 s (pitch release to contact).
            opportunity_time = hang_time + 0.4

            if opportunity_time <= 0.5:
                continue
            speed_needed = distance_ft / opportunity_time

            direction_cat, going_back = _classify_direction_of(
                fx, fy, r["hc_x"], r["hc_y"], best_pos
            )
            if going_back:
                speed_needed += OF_GOING_BACK_PENALTY_FPS

            # The label: did the outfielder catch the ball? A catch retires the
            # batter. A force_out or fielders_choice_out is an out, not a catch:
            # the ball hit the ground. A field_error dropped; a hit fell in.
            caught = batter_retired(r["events"])

            rows.append(
                {
                    "pitch_id_str": r["pitch_id_str"],
                    "game_pk": r["game_pk"],
                    "season": r["season"],
                    "fielder_id": int(fielder_id),
                    "position": best_pos,
                    "hang_time": hang_time,
                    "distance_needed": distance_ft,
                    "speed_needed": speed_needed,
                    "direction_back": going_back,
                    "direction_cat": direction_cat,
                    "caught": caught,
                }
            )

        plays = pd.DataFrame(rows)
        if len(plays) < 200:
            log.warning("  Too few valid OF plays (%d) after processing", len(plays))
            return

        X = plays[["speed_needed"]].values
        y = plays["caught"].astype(int).values

        model = _fit_logistic_model(X, y)
        if model is None:
            log.error("  OF catch probability model fit failed")
            return

        plays["catch_probability"] = _predict_proba(model, X)

        # The clip keeps one play from carrying an extreme credit.
        plays["catch_probability"] = plays["catch_probability"].clip(0.01, 0.99)

        # Statcast's star ratings: 5 stars is the hardest catch.
        plays["star_rating"] = pd.cut(
            plays["catch_probability"],
            bins=[0, 0.25, 0.50, 0.75, 0.90, 1.01],
            labels=[5, 4, 3, 2, 1],
        ).astype(int)

        plays["oaa_credit"] = np.where(
            plays["caught"],
            1.0 - plays["catch_probability"],
            -plays["catch_probability"],
        )

        self._conn.register("of_plays", plays)
        self._conn.execute("""
            DROP TABLE IF EXISTS _tmp_of_plays;
            CREATE TABLE _tmp_of_plays AS SELECT * FROM of_plays;
        """)
        self._conn.unregister("of_plays")

        log.info(
            "  OF catch probability computed: %d plays, model AUC ~%.3f",
            len(plays),
            _quick_auc(y, plays["catch_probability"].values),
        )

    # ------------------------------------------------------------------
    # The infield OAA
    # ------------------------------------------------------------------

    def _compute_infield_oaa(self, seasons: list[int], asof: date | None = None) -> None:
        """Fit the infield out-probability model and score each play's OAA.

        The model reads one number per play, the time margin: the
        batter-runner's time to first base minus the defense's time. The
        defense's time is the ball's travel to the fielder, the exchange and
        the throw to first base. A fielder who moves away from first base
        loses time. The inputs follow Statcast's infield model: the fielder's
        distance to the ball, the ball's speed, the throw distance and the
        batter-runner's speed.

        Writes ``_tmp_if_plays``. ``asof`` keeps ``raw.pitches`` to
        ``game_date <= asof``. The sprint speed board carries no date, so the
        per-row lookup takes the Savant season shift in Python: the season
        that contains the cutoff reads the prior season's speed.
        """
        log.info("Computing infield OAA …")
        season_list = sql_seasons(seasons)
        asof_date = asof or date.today()
        date_cutoff = f"AND game_date <= DATE '{asof_date.isoformat()}'" if asof is not None else ""

        df = self._conn.execute(f"""
            SELECT
                game_pk || '-' || at_bat_number || '-' || pitch_number AS pitch_id_str,
                game_pk,
                season,
                stand,
                batter,
                fielder_3, fielder_4, fielder_5, fielder_6,
                fielded_by,
                hc_x, hc_y,
                launch_speed, launch_angle, spray_angle,
                bb_type,
                events,
                type
            FROM pg.raw.pitches
            WHERE season IN ({season_list})
              {date_cutoff}
              -- SIM-457: every ground ball is a conversion OPPORTUNITY. The
              -- old `type='X'` kept only the plays that became outs, so the
              -- model trained on a set with almost no failures.
              AND {SQL_IN_PLAY}
              AND events IS NOT NULL
              AND hc_x IS NOT NULL AND hc_y IS NOT NULL
              AND launch_speed IS NOT NULL
              -- Infield plays: ground balls and some line drives
              AND (bb_type = 'ground_ball' OR (bb_type = 'line_drive' AND hc_y > 150))
        """).fetchdf()

        if len(df) < 500:
            log.warning("  Too few infield plays (%d)", len(df))
            return

        log.info("  Loaded %d infield plays", len(df))

        # A cutoff build also loads the prior season, for the season shift below.
        lookup_seasons = set(seasons) | ({asof_date.year - 1} if asof is not None else set())
        batter_speeds = self._conn.execute(f"""
            SELECT player_id, season, sprint_speed
            FROM pg.raw.sprint_speed
            WHERE season IN ({sql_seasons(sorted(lookup_seasons))})
        """).fetchdf()
        speed_map = _sprint_speed_map(batter_speeds)

        def _speed_lookup_season(row_season: int) -> int:
            """The season whose sprint speed a row reads: the prior season for
            the season that contains the cutoff, whose own row is still growing."""
            if asof is not None and row_season == asof_date.year:
                return asof_date.year - 1
            return row_season

        rows = []
        for _, r in df.iterrows():
            stand = r["stand"] if r["stand"] in ("L", "R") else "R"

            # The play belongs to the infielder whose average start is nearest the ball.
            best_pos, fielder_dist_hc = _nearest_position(
                r["hc_x"], r["hc_y"], stand, ("1B", "2B", "3B", "SS")
            )

            pos_to_col = {
                "1B": "fielder_3",
                "2B": "fielder_4",
                "3B": "fielder_5",
                "SS": "fielder_6",
            }
            fielder_id = r[pos_to_col[best_pos]]
            if pd.isna(fielder_id):
                continue

            fx, fy = AVG_FIELDER_POS[best_pos].get(stand, AVG_FIELDER_POS[best_pos]["R"])
            fielder_dist_ft = _hc_to_feet(fielder_dist_hc)

            throw_dist_hc = _euclidean_hc(r["hc_x"], r["hc_y"], FIRST_BASE[0], FIRST_BASE[1])
            throw_dist_ft = _hc_to_feet(throw_dist_hc)

            ball_travel_time = _estimate_gb_travel_time(
                r["launch_speed"], r["launch_angle"], fielder_dist_ft
            )
            if ball_travel_time is None:
                continue

            throw_velo = AVG_THROW_VELO.get(best_pos, 80.0)
            throw_time = _throw_time(throw_dist_ft, throw_velo)
            defense_time = ball_travel_time + INFIELD_EXCHANGE_TIME + throw_time

            batter_speed = speed_map.get(
                (int(r["batter"]), _speed_lookup_season(int(r["season"]))),
                DEFAULT_SPRINT_SPEED_FPS,
            )
            runner_time = 90.0 / batter_speed  # seconds from home to first

            # A positive margin means the defense has time to spare.
            time_margin = runner_time - defense_time

            direction_cat, going_back = _classify_direction_of(
                fx, fy, r["hc_x"], r["hc_y"], best_pos
            )
            if going_back:
                time_margin -= IF_AWAY_FROM_BAG_PENALTY_S

            # A move away from the throw's target also costs time.
            fx_to_ball = (r["hc_x"] - fx, r["hc_y"] - fy)
            fx_to_base = (FIRST_BASE[0] - fx, FIRST_BASE[1] - fy)
            dot = fx_to_ball[0] * fx_to_base[0] + fx_to_ball[1] * fx_to_base[1]
            mag1 = math.sqrt(fx_to_ball[0] ** 2 + fx_to_ball[1] ** 2)
            mag2 = math.sqrt(fx_to_base[0] ** 2 + fx_to_base[1] ** 2)
            if mag1 > 0 and mag2 > 0:
                cos_angle = dot / (mag1 * mag2)
                if cos_angle < -0.3:  # moving substantially away from 1B
                    time_margin -= 0.10

            # The label: did the defense record at least one out? A force_out
            # or fielders_choice_out counts, though the batter reached. A clean
            # hit, an error or an all-safe fielders_choice counts zero.
            # play_outs also counts a runner thrown out on a hit typed X, as
            # the double-play model and the pools do.
            out_recorded = play_outs(r["events"], r["type"]) > 0

            rows.append(
                {
                    "pitch_id_str": r["pitch_id_str"],
                    "game_pk": r["game_pk"],
                    "season": r["season"],
                    "fielder_id": int(fielder_id),
                    "position": best_pos,
                    "fielder_distance": fielder_dist_ft,
                    "throw_distance": throw_dist_ft,
                    "time_margin": time_margin,
                    "runner_speed": batter_speed,
                    "direction_category": direction_cat,
                    "out_recorded": out_recorded,
                }
            )

        plays = pd.DataFrame(rows)
        if len(plays) < 200:
            log.warning("  Too few valid infield plays (%d) after processing", len(plays))
            return

        X = plays[["time_margin"]].values
        y = plays["out_recorded"].astype(int).values

        model = _fit_logistic_model(X, y)
        if model is None:
            log.error("  Infield OAA model fit failed")
            return

        plays["out_probability"] = _predict_proba(model, X)
        plays["out_probability"] = plays["out_probability"].clip(0.01, 0.99)

        plays["oaa_credit"] = np.where(
            plays["out_recorded"],
            1.0 - plays["out_probability"],
            -plays["out_probability"],
        )

        self._conn.register("if_plays", plays)
        self._conn.execute("""
            DROP TABLE IF EXISTS _tmp_if_plays;
            CREATE TABLE _tmp_if_plays AS SELECT * FROM if_plays;
        """)
        self._conn.unregister("if_plays")

        log.info(
            "  Infield OAA computed: %d plays, model AUC ~%.3f",
            len(plays),
            _quick_auc(y, plays["out_probability"].values),
        )
