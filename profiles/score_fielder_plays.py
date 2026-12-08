"""Score each fielding play: double plays, bunt defense, first-base scooping and errors.

Each step reads ``raw.pitches``, scores each play and writes one temp table:
``_tmp_dp_plays``, ``_tmp_bunt_defense``, ``_tmp_1b_scoop`` or ``_tmp_errors``.
The fielder season aggregate reads them. A step writes no table when its sample is
too small.
"""

from __future__ import annotations

import logging
from datetime import date

import pandas as pd

from db.statcast_codes import batter_retired, play_outs
from profiles.base import ComputorBase
from profiles.build_run_expectancy import RE24_APPROX
from profiles.field_geometry import (
    AVG_FIELDER_POS,
    AVG_THROW_VELO,
    DEFAULT_SPRINT_SPEED_FPS,
    FIRST_BASE,
    INFIELD_EXCHANGE_TIME,
    SECOND_BASE,
    _estimate_gb_travel_time,
    _euclidean_hc,
    _fit_logistic_model,
    _hc_to_feet,
    _predict_proba,
    _sprint_speed_map,
    _throw_time,
)
from profiles.sql import (
    SQL_BATTER_RETIRED,
    SQL_FIELDING_OUT,
    SQL_IN_PLAY,
    sql_seasons,
)

log = logging.getLogger("player_profile_computor")


class FielderPlayMetricsMixin(ComputorBase):
    """Builds the per-play fielder temp tables the season aggregate reads."""

    # ------------------------------------------------------------------
    # The double plays
    # ------------------------------------------------------------------

    def _compute_dp_metrics(self, seasons: list[int], asof: date | None = None) -> None:
        """Fit the double-play model and score each chance (Tango's method).

        A chance is a ground ball with a runner on first only and fewer than
        two outs. The model reads the time margin: each runner's time to his
        base minus the defense's time to that base, the tighter of the two.
        The fielder who fields the ball (the initiator) and the fielder who
        turns the relay (the pivot) each get credit. ``dp_run_value`` is the
        drop in run expectancy over the play.

        Writes ``_tmp_dp_plays``. ``asof`` keeps ``raw.pitches`` to
        ``game_date <= asof``. The sprint speed join takes the Savant season
        shift. The run values read ``self._re_matrix``, which ``run()`` builds
        at the same cutoff before this step.
        """
        log.info("Computing double play metrics …")
        season_list = sql_seasons(seasons)
        asof_date = asof or date.today()
        date_cutoff = f"AND game_date <= DATE '{asof_date.isoformat()}'" if asof is not None else ""

        df = self._conn.execute(f"""
            SELECT
                game_pk || '-' || at_bat_number || '-' || pitch_number AS pitch_id_str,
                game_pk,
                at_bat_number,
                season,
                stand,
                batter,
                on_1b,
                outs,
                fielder_3, fielder_4, fielder_5, fielder_6,
                fielded_by,
                hc_x, hc_y,
                launch_speed, launch_angle,
                bb_type,
                events,
                type,
                field_assist_1, field_assist_2,
                field_putout_1, field_putout_2,
                home_score, away_score, inning, inning_topbot,
                -- runners state for RE24
                (CASE WHEN on_1b IS NOT NULL THEN 1 ELSE 0 END)
                + (CASE WHEN on_2b IS NOT NULL THEN 2 ELSE 0 END)
                + (CASE WHEN on_3b IS NOT NULL THEN 4 ELSE 0 END) AS runners_state
            FROM pg.raw.pitches
            WHERE season IN ({season_list})
              {date_cutoff}
              AND on_1b IS NOT NULL
              AND on_2b IS NULL        -- runner on 1B only (Tango scoping)
              AND on_3b IS NULL
              AND outs < 2
              AND bb_type = 'ground_ball'
              AND events IS NOT NULL
              AND hc_x IS NOT NULL AND hc_y IS NOT NULL
              AND launch_speed IS NOT NULL
        """).fetchdf()

        if len(df) < 200:
            log.warning("  Too few DP opportunities (%d)", len(df))
            return

        log.info("  Loaded %d DP opportunities", len(df))

        # The speeds of the players in derived.baserunner_season_metrics. The
        # SQL join takes the season shift, so the per-row lookup needs none. A
        # player with no row there reads the default speed.
        sprint_speed_season = self._savant_season_sql("bsm.season", asof)
        batter_speeds = self._conn.execute(f"""
            SELECT bsm.player_id, bsm.season,
                   COALESCE(ss.sprint_speed, {DEFAULT_SPRINT_SPEED_FPS}) AS sprint_speed
            FROM derived.baserunner_season_metrics bsm
            LEFT JOIN pg.raw.sprint_speed ss
                ON bsm.player_id = ss.player_id
                AND ss.season = {sprint_speed_season}
            WHERE bsm.season IN ({season_list})
        """).fetchdf()
        speed_map = _sprint_speed_map(batter_speeds)

        rows = []
        for _, r in df.iterrows():
            stand = r["stand"] if r["stand"] in ("L", "R") else "R"

            # The initiator is the fielder who fielded the ball.
            fielded_by = r["fielded_by"]
            if pd.isna(fielded_by):
                continue

            pos_to_col = {
                "1B": "fielder_3",
                "2B": "fielder_4",
                "3B": "fielder_5",
                "SS": "fielder_6",
            }
            initiator_pos = None
            for pos, col in pos_to_col.items():
                if r[col] == fielded_by:
                    initiator_pos = pos
                    break
            if initiator_pos is None:
                continue

            fx, fy = AVG_FIELDER_POS.get(initiator_pos, {}).get(stand, (125, 155))
            fielder_dist_ft = _hc_to_feet(_euclidean_hc(r["hc_x"], r["hc_y"], fx, fy))

            dist_to_2b_ft = _hc_to_feet(
                _euclidean_hc(r["hc_x"], r["hc_y"], SECOND_BASE[0], SECOND_BASE[1])
            )

            dist_2b_to_1b_ft = _hc_to_feet(
                _euclidean_hc(SECOND_BASE[0], SECOND_BASE[1], FIRST_BASE[0], FIRST_BASE[1])
            )

            ball_time = _estimate_gb_travel_time(
                r["launch_speed"], r["launch_angle"], fielder_dist_ft
            )
            if ball_time is None:
                continue

            # The defense's time: the field, the throw to second, the pivot's
            # exchange and the throw to first.
            throw_velo_to_2b = AVG_THROW_VELO.get(initiator_pos, 80.0)
            time_to_2b = (
                ball_time + INFIELD_EXCHANGE_TIME + _throw_time(dist_to_2b_ft, throw_velo_to_2b)
            )

            pivot_exchange = 0.60  # seconds: the pivot's exchange is quicker than the initiator's
            throw_to_1b_time = _throw_time(dist_2b_to_1b_ft, 78.0)  # the pivot's throw, ~78 mph
            total_defense_time = time_to_2b + pivot_exchange + throw_to_1b_time

            runner_1b_id = int(r["on_1b"]) if pd.notna(r["on_1b"]) else 0
            runner_speed = speed_map.get((runner_1b_id, int(r["season"])), DEFAULT_SPRINT_SPEED_FPS)
            runner_time_to_2b = 90.0 / runner_speed

            batter_speed = speed_map.get(
                (int(r["batter"]), int(r["season"])), DEFAULT_SPRINT_SPEED_FPS
            )
            batter_time_to_1b = 90.0 / batter_speed

            # A double play beats the runner at second AND the batter at first,
            # so the tighter margin counts.
            time_margin_2b = runner_time_to_2b - time_to_2b
            time_margin_1b = batter_time_to_1b - total_defense_time
            time_margin = min(time_margin_2b, time_margin_1b)

            # A corner infielder who moves away from second base loses time.
            toward_2b = r["hc_y"] < fy  # ball is closer to 2B than fielder start
            if not toward_2b and initiator_pos in ("3B", "1B"):
                time_margin -= 0.15

            # The label: did the defense turn two?
            dp_turned = r["events"] in ("grounded_into_double_play", "double_play")

            # The outs on the play derive from `events` (db/statcast_codes.py).
            outs_recorded = play_outs(r["events"], r["type"])

            # The pivot is the second assist, when he is one of the four infielders.
            pivot_id = None
            pivot_pos = None
            if pd.notna(r.get("field_assist_2")):
                for pos, col in pos_to_col.items():
                    if r[col] == r["field_assist_2"]:
                        pivot_id = int(r["field_assist_2"])
                        pivot_pos = pos
                        break

            # The run value: the run expectancy before the play minus after it.
            pre_outs = int(r["outs"])
            pre_runners = int(r["runners_state"])
            re_start = self._re_matrix.get(
                (pre_outs, pre_runners), RE24_APPROX.get((pre_outs, pre_runners), 0.5)
            )

            # The state after the play derives from `events`. Every chance has a
            # runner on first only and fewer than two outs, so:
            #   3+ total outs: the inning is over; the run expectancy is 0.
            #   2 outs on the play (a ground-ball, lineout or bunt double
            #     play): both men are out, and the bases are empty.
            #   force_out / fielders_choice_out: the runner is out at second
            #     and the batter reaches; first base is occupied.
            #   batter retired (field_out, sac_bunt): the runner moves up;
            #     second base is occupied.
            #   a runner out on a reach event (a single or an error typed X,
            #     outs_recorded = 1): the runner is out advancing and the
            #     batter is aboard; first base is occupied.
            #   nobody out (a hit, an error, an all-safe fielders' choice):
            #     both men are aboard. A deep single can put the runner on
            #     third; the model reads first and second as the approximation.
            post_outs = pre_outs + outs_recorded
            if post_outs >= 3:
                post_runners = 0
                re_end = 0.0
            elif outs_recorded >= 2:
                post_runners = 0
                re_end = self._re_matrix.get((min(post_outs, 2), post_runners), 0.10)
            else:
                if r["events"] in ("force_out", "fielders_choice_out"):
                    post_runners = 0b001
                elif batter_retired(r["events"]):
                    post_runners = 0b010
                elif outs_recorded == 1:
                    post_runners = 0b001
                else:
                    post_runners = 0b011
                re_end = self._re_matrix.get((min(post_outs, 2), post_runners), 0.30)

            dp_run_value = re_start - re_end  # positive = runs prevented

            rows.append(
                {
                    "pitch_id_str": r["pitch_id_str"],
                    "game_pk": r["game_pk"],
                    "season": r["season"],
                    "initiator_id": int(fielded_by),
                    "initiator_position": initiator_pos,
                    "pivot_id": pivot_id,
                    "pivot_position": pivot_pos,
                    "time_margin": time_margin,
                    "runner_speed": runner_speed,
                    "batter_speed": batter_speed,
                    "fielder_toward_2b": toward_2b,
                    "dp_turned": dp_turned,
                    "outs_recorded": outs_recorded,
                    "re24_start": re_start,
                    "re24_end": re_end,
                    "dp_run_value": dp_run_value,
                }
            )

        dp_plays = pd.DataFrame(rows)
        if len(dp_plays) < 100:
            log.warning("  Too few valid DP plays (%d) after processing", len(dp_plays))
            return

        X = dp_plays[["time_margin"]].values
        y = dp_plays["dp_turned"].astype(int).values

        model = _fit_logistic_model(X, y)
        if model is not None:
            dp_plays["dp_probability"] = _predict_proba(model, X)
            dp_plays["dp_probability"] = dp_plays["dp_probability"].clip(0.01, 0.99)
        else:
            # With no fit, every chance reads the sample's double-play rate.
            league_dp_rate = y.mean()
            dp_plays["dp_probability"] = league_dp_rate

        self._conn.register("dp_plays", dp_plays)
        self._conn.execute("""
            DROP TABLE IF EXISTS _tmp_dp_plays;
            CREATE TABLE _tmp_dp_plays AS SELECT * FROM dp_plays;
        """)
        self._conn.unregister("dp_plays")

        log.info(
            "  DP metrics computed: %d opportunities, DP rate %.1f%%",
            len(dp_plays),
            dp_plays["dp_turned"].mean() * 100,
        )

    # ------------------------------------------------------------------
    # The bunt defense
    # ------------------------------------------------------------------

    def _compute_bunt_defense(self, seasons: list[int], asof: date | None = None) -> None:
        """Build the bunt fielding rates of the first and third basemen into
        ``_tmp_bunt_defense``.

        ``asof`` keeps ``raw.pitches`` to ``game_date <= asof``.
        """
        log.info("Computing bunt defense metrics …")
        season_list = sql_seasons(seasons)
        date_cutoff = f"AND game_date <= DATE '{asof.isoformat()}'" if asof is not None else ""

        self._conn.execute(f"""
            DROP TABLE IF EXISTS _tmp_bunt_defense;
            CREATE TABLE _tmp_bunt_defense AS

            WITH bunt_plays AS (
                SELECT
                    season,
                    fielded_by,
                    fielder_3, fielder_5,
                    events,
                    CASE
                        WHEN fielded_by = fielder_3 THEN '1B'
                        WHEN fielded_by = fielder_5 THEN '3B'
                        ELSE 'other'
                    END AS fielder_position
                FROM pg.raw.pitches
                WHERE season IN ({season_list})
                  {date_cutoff}
                  -- SIM-457: every bunt in play is an opportunity, not only
                  -- the ones that became outs.
                  AND {SQL_IN_PLAY}
                  AND events IS NOT NULL
                  -- Detect bunts: look for 'bunt' in description/events or very low EV + LA
                  AND (
                      events LIKE '%bunt%'
                      OR (launch_speed IS NOT NULL AND launch_speed < 50
                          AND launch_angle IS NOT NULL AND launch_angle BETWEEN -10 AND 30
                          AND bb_type = 'ground_ball'
                          AND hit_distance_sc IS NOT NULL AND hit_distance_sc < 60)
                  )
            )
            SELECT
                fielded_by AS fielder_id,
                fielder_position AS position,
                season,
                COUNT(*) AS bunt_opportunities,
                -- SIM-501a. Question: did the defense record at least one out
                -- on this bunt? A sacrifice counts (the batter is retired); a
                -- bunt single or an error counts zero.
                SUM(CASE WHEN {SQL_FIELDING_OUT} THEN 1 ELSE 0 END) AS bunt_outs_recorded,
                SUM(CASE WHEN {SQL_FIELDING_OUT} THEN 1 ELSE 0 END) * 1.0
                    / NULLIF(COUNT(*), 0) AS bunt_fielding_rate
            FROM bunt_plays
            WHERE fielder_position IN ('1B', '3B')
              AND fielded_by IS NOT NULL
            GROUP BY fielded_by, fielder_position, season
        """)

        log.info("  Bunt defense metrics computed.")

    # ------------------------------------------------------------------
    # The first-base scooping
    # ------------------------------------------------------------------

    def _compute_first_base_scooping(self, seasons: list[int], asof: date | None = None) -> None:
        """Build the first baseman's success rate on long throws into ``_tmp_1b_scoop``.

        A scoop chance is a ground ball fielded by the third baseman or the
        shortstop. ``asof`` keeps ``raw.pitches`` to ``game_date <= asof``.
        """
        log.info("Computing 1B scooping metrics …")
        season_list = sql_seasons(seasons)
        date_cutoff = f"AND game_date <= DATE '{asof.isoformat()}'" if asof is not None else ""

        self._conn.execute(f"""
            DROP TABLE IF EXISTS _tmp_1b_scoop;
            CREATE TABLE _tmp_1b_scoop AS

            WITH scoop_plays AS (
                SELECT
                    season,
                    fielder_3 AS first_baseman_id,
                    field_putout_1,
                    field_putout_2,
                    field_assist_1,
                    fielded_by,
                    events,
                    throwing_error_1,
                    -- A scoop opportunity: throw from deep infield to 1B
                    -- Identified by: putout at 1B on a throw from SS/3B (longer throws)
                    CASE WHEN (fielded_by = fielder_5 OR fielded_by = fielder_6)
                              AND hc_x IS NOT NULL
                              AND bb_type = 'ground_ball'
                         THEN TRUE ELSE FALSE END AS is_scoop_candidate
                FROM pg.raw.pitches
                WHERE season IN ({season_list})
                  {date_cutoff}
                  -- SIM-457: a throw the first baseman could not handle means
                  -- the batter REACHED, so the row is typed D or E — the old
                  -- `type='X'` filtered out the failures being measured.
                  AND {SQL_IN_PLAY}
                  AND events IS NOT NULL
                  AND fielder_3 IS NOT NULL
            )
            SELECT
                first_baseman_id AS fielder_id,
                '1B' AS position,
                season,
                SUM(CASE WHEN is_scoop_candidate THEN 1 ELSE 0 END) AS scoop_opportunities,
                -- SIM-501a. Question: was the BATTER retired at first base?
                -- force_out / fielders_choice_out mean the throw went to
                -- another bag, so they are not scoop successes.
                SUM(CASE WHEN is_scoop_candidate AND {SQL_BATTER_RETIRED} THEN 1 ELSE 0 END)
                    * 1.0 / NULLIF(SUM(CASE WHEN is_scoop_candidate THEN 1 ELSE 0 END), 0)
                    AS scoop_success_rate
            FROM scoop_plays
            WHERE first_baseman_id IS NOT NULL
            GROUP BY first_baseman_id, season
        """)

        log.info("  1B scooping metrics computed.")

    # ------------------------------------------------------------------
    # The errors
    # ------------------------------------------------------------------

    def _compute_error_decomposition(self, seasons: list[int], asof: date | None = None) -> None:
        """Build each fielder's fielding-error and throwing-error rates into ``_tmp_errors``.

        ``asof`` keeps ``raw.pitches`` to ``game_date <= asof``.
        """
        log.info("Computing error decomposition …")
        season_list = sql_seasons(seasons)
        date_cutoff = f"AND game_date <= DATE '{asof.isoformat()}'" if asof is not None else ""

        self._conn.execute(f"""
            DROP TABLE IF EXISTS _tmp_errors;
            CREATE TABLE _tmp_errors AS

            WITH fielder_errors AS (
                SELECT
                    season,
                    fielded_by AS fielder_id,
                    CASE
                        WHEN fielded_by = fielder_3 THEN '1B'
                        WHEN fielded_by = fielder_4 THEN '2B'
                        WHEN fielded_by = fielder_5 THEN '3B'
                        WHEN fielded_by = fielder_6 THEN 'SS'
                        WHEN fielded_by = fielder_7 THEN 'LF'
                        WHEN fielded_by = fielder_8 THEN 'CF'
                        WHEN fielded_by = fielder_9 THEN 'RF'
                        ELSE 'unknown'
                    END AS position,
                    -- Total plays fielded
                    1 AS play,
                    -- Fielding error: misplay on the ball itself
                    CASE WHEN fielding_error = fielded_by THEN 1 ELSE 0 END AS fielding_err,
                    -- Throwing error: clean field but bad throw
                    CASE WHEN throwing_error_1 = fielded_by
                           OR throwing_error_2 = fielded_by THEN 1 ELSE 0 END AS throwing_err
                FROM pg.raw.pitches
                WHERE season IN ({season_list})
                  {date_cutoff}
                  -- SIM-457: an error means the batter REACHED, so error rows
                  -- are typed D or E and never X — the old filter excluded
                  -- 99.5% of the very events this query counts.
                  AND {SQL_IN_PLAY}
                  AND events IS NOT NULL
                  AND fielded_by IS NOT NULL
            )
            SELECT
                fielder_id,
                position,
                season,
                SUM(play)           AS total_plays_fielded,
                SUM(fielding_err)   AS fielding_error_count,
                SUM(throwing_err)   AS throwing_error_count,
                SUM(fielding_err) * 1.0 / NULLIF(SUM(play), 0) AS fielding_error_rate,
                SUM(throwing_err) * 1.0 / NULLIF(SUM(play), 0) AS throwing_error_rate,
                (SUM(fielding_err) + SUM(throwing_err)) * 1.0 / NULLIF(SUM(play), 0) AS error_rate
            FROM fielder_errors
            WHERE position != 'unknown'
            GROUP BY fielder_id, position, season
        """)

        log.info("  Error decomposition computed.")
