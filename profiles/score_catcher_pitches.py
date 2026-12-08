"""Score each catcher pitch: framing, blocking and throwing.

Each step reads ``raw.pitches`` and writes one temp table: ``_tmp_framing``,
``_tmp_blocking`` or ``_tmp_catcher_throwing``. The catcher season aggregate reads them.
"""

from __future__ import annotations

import logging
from datetime import date

import numpy as np

from db.statcast_codes import sql_any_steal_attempt, sql_steal_attempt, sql_steal_success
from profiles.base import ComputorBase
from profiles.field_geometry import (
    GRAVITY_FPS2,
    RUNS_PER_BLOCK_SAVED,
    RUNS_PER_STRIKE_ABOVE_AVG,
    ZONE_HALF_WIDTH,
    _fit_logistic_model,
    _predict_proba,
)
from profiles.sql import sql_seasons

log = logging.getLogger("player_profile_computor")


class CatcherPitchScoresMixin(ComputorBase):
    """Scores each catcher pitch and writes the per-pitch temp tables."""

    # ------------------------------------------------------------------
    # The catcher framing
    # ------------------------------------------------------------------

    def _compute_catcher_framing(self, seasons: list[int], asof: date | None = None) -> None:
        """Fit a called-strike model on the taken pitches and compute each
        catcher's framing runs.

        The model reads the pitch's location, its distance outside the zone
        edges, the count and both hands. Framing skill shows in the shadow
        zone, just off the edge: a pitch deep in the zone is always a strike,
        and a pitch far outside never is.

        Writes ``_tmp_framing``. ``asof`` keeps ``raw.pitches`` to
        ``game_date <= asof``. The source is our own data, so the date filter
        is enough.
        """
        log.info("Computing catcher framing …")
        season_list = sql_seasons(seasons)
        date_cutoff = f"AND game_date <= DATE '{asof.isoformat()}'" if asof is not None else ""

        df = self._conn.execute(f"""
            SELECT
                game_pk,
                at_bat_number,
                pitch_number,
                season,
                fielder_2          AS catcher_id,
                plate_x,
                plate_z,
                sz_top,
                sz_bot,
                p_throws,
                stand,
                balls,
                strikes,
                -- Called strike = 1, called ball = 0
                CASE WHEN type = 'C' THEN 1 ELSE 0 END AS is_strike
            FROM pg.raw.pitches
            WHERE season IN ({season_list})
              AND type IN ('B', 'C')
              AND plate_x IS NOT NULL
              AND plate_z IS NOT NULL
              AND sz_top IS NOT NULL
              AND sz_bot IS NOT NULL
              {date_cutoff}
        """).fetchdf()

        if len(df) < 1000:
            log.warning("  Too few taken pitches (%d) — skipping framing", len(df))
            return

        log.info("  Loaded %d taken pitches for framing model", len(df))

        # The distance outside the zone edges, in feet: the key framing feature.
        df["zone_dist_x"] = (df["plate_x"].abs() - ZONE_HALF_WIDTH).clip(lower=0)
        df["zone_dist_z_top"] = (df["plate_z"] - df["sz_top"]).clip(lower=0)
        df["zone_dist_z_bot"] = (df["sz_bot"] - df["plate_z"]).clip(lower=0)
        df["zone_dist_z"] = df[["zone_dist_z_top", "zone_dist_z_bot"]].max(axis=1)
        df["zone_distance"] = np.sqrt(df["zone_dist_x"] ** 2 + df["zone_dist_z"] ** 2)

        df["in_zone"] = (
            (df["plate_x"].abs() <= ZONE_HALF_WIDTH)
            & (df["plate_z"] >= df["sz_bot"])
            & (df["plate_z"] <= df["sz_top"])
        ).astype(int)
        df["count_state"] = df["balls"] * 3 + df["strikes"]  # 0-11 encoding
        df["p_throws_enc"] = (df["p_throws"] == "R").astype(int)
        df["stand_enc"] = (df["stand"] == "R").astype(int)
        df["pitch_side"] = df["plate_x"] * np.where(df["stand"] == "R", 1, -1)

        # The four regions of the framing breakdown.
        df["zone_low"] = (df["plate_z"] < df["sz_bot"] + 0.25).astype(int)
        df["zone_high"] = (df["plate_z"] > df["sz_top"] - 0.25).astype(int)
        df["zone_inside"] = (df["pitch_side"] > 0.4).astype(int)
        df["zone_outside"] = (df["pitch_side"] < -0.4).astype(int)

        # The heart (in the zone) and the shadow (within 0.6 ft outside the
        # edge) feed the catcher engine's shadow_zone_strike_rate and
        # heart_zone_strike_rate.
        df["zone_heart"] = df["in_zone"]
        df["zone_shadow"] = ((df["in_zone"] == 0) & (df["zone_distance"] <= 0.6)).astype(int)

        feature_cols = [
            "plate_x",
            "plate_z",
            "zone_distance",
            "in_zone",
            "count_state",
            "p_throws_enc",
            "stand_enc",
        ]
        X = df[feature_cols].values
        y = df["is_strike"].values

        model = _fit_logistic_model(X, y)
        if model is None:
            log.error("  Framing model fit failed — skipping")
            return

        df["expected_strike"] = _predict_proba(model, X)

        framing_agg = (
            df.groupby(["catcher_id", "season"])
            .agg(
                called_pitches=("is_strike", "count"),
                called_strikes=("is_strike", "sum"),
                expected_called_strikes=("expected_strike", "sum"),
                strikes_low=("is_strike", lambda x: x[df.loc[x.index, "zone_low"] == 1].sum()),
                expected_low=(
                    "expected_strike",
                    lambda x: x[df.loc[x.index, "zone_low"] == 1].sum(),
                ),
                strikes_high=("is_strike", lambda x: x[df.loc[x.index, "zone_high"] == 1].sum()),
                expected_high=(
                    "expected_strike",
                    lambda x: x[df.loc[x.index, "zone_high"] == 1].sum(),
                ),
                strikes_inside=(
                    "is_strike",
                    lambda x: x[df.loc[x.index, "zone_inside"] == 1].sum(),
                ),
                expected_inside=(
                    "expected_strike",
                    lambda x: x[df.loc[x.index, "zone_inside"] == 1].sum(),
                ),
                strikes_outside=(
                    "is_strike",
                    lambda x: x[df.loc[x.index, "zone_outside"] == 1].sum(),
                ),
                expected_outside=(
                    "expected_strike",
                    lambda x: x[df.loc[x.index, "zone_outside"] == 1].sum(),
                ),
                strikes_heart=("is_strike", lambda x: x[df.loc[x.index, "zone_heart"] == 1].sum()),
                pitches_heart=(
                    "is_strike",
                    lambda x: int((df.loc[x.index, "zone_heart"] == 1).sum()),
                ),
                strikes_shadow=(
                    "is_strike",
                    lambda x: x[df.loc[x.index, "zone_shadow"] == 1].sum(),
                ),
                pitches_shadow=(
                    "is_strike",
                    lambda x: int((df.loc[x.index, "zone_shadow"] == 1).sum()),
                ),
            )
            .reset_index()
        )

        framing_agg["strikes_above_average"] = (
            framing_agg["called_strikes"] - framing_agg["expected_called_strikes"]
        )
        framing_agg["framing_runs"] = (
            framing_agg["strikes_above_average"] * RUNS_PER_STRIKE_ABOVE_AVG
        )
        framing_agg["framing_low"] = framing_agg["strikes_low"] - framing_agg["expected_low"]
        framing_agg["framing_high"] = framing_agg["strikes_high"] - framing_agg["expected_high"]
        framing_agg["framing_inside"] = (
            framing_agg["strikes_inside"] - framing_agg["expected_inside"]
        )
        framing_agg["framing_outside"] = (
            framing_agg["strikes_outside"] - framing_agg["expected_outside"]
        )
        # NaN for an empty bucket: the engine reads the NULL as 0 or falls back
        # to the league average.
        framing_agg["heart_zone_strike_rate"] = framing_agg["strikes_heart"] / framing_agg[
            "pitches_heart"
        ].replace(0, np.nan)
        framing_agg["shadow_zone_strike_rate"] = framing_agg["strikes_shadow"] / framing_agg[
            "pitches_shadow"
        ].replace(0, np.nan)

        self._conn.register("framing_agg", framing_agg)
        self._conn.execute("""
            DROP TABLE IF EXISTS _tmp_framing;
            CREATE TABLE _tmp_framing AS SELECT * FROM framing_agg;
        """)
        self._conn.unregister("framing_agg")

        log.info("  Framing computed for %d catcher-seasons", len(framing_agg))

    # ------------------------------------------------------------------
    # The catcher blocking
    # ------------------------------------------------------------------

    def _compute_catcher_blocking(self, seasons: list[int], asof: date | None = None) -> None:
        """Fit a wild-pitch and passed-ball model and compute each catcher's
        blocks above average.

        The model follows Tango. It reads the pitch's estimated height at the
        catcher (the main input), whether it bounced, its distance from the
        zone centre, its lateral distance, its end speed and its break. Blocks
        above average are the expected wild pitches and passed balls minus the
        actual ones.

        Writes ``_tmp_blocking``. ``asof`` keeps ``raw.pitches`` to
        ``game_date <= asof``.
        """
        log.info("Computing catcher blocking …")
        season_list = sql_seasons(seasons)
        date_cutoff = f"AND game_date <= DATE '{asof.isoformat()}'" if asof is not None else ""

        df = self._conn.execute(f"""
            SELECT
                game_pk,
                at_bat_number,
                pitch_number,
                season,
                fielder_2           AS catcher_id,
                plate_x,
                plate_z,
                release_speed,
                end_speed,
                vx0, vy0, vz0,
                ax, ay, az,
                pfx_x,
                break_vertical,
                break_horizontal,
                p_throws,
                stand,
                passed_ball_wild_pitch,
                on_1b, on_2b, on_3b
            FROM pg.raw.pitches
            WHERE season IN ({season_list})
              AND plate_x IS NOT NULL
              AND plate_z IS NOT NULL
              AND end_speed IS NOT NULL
              {date_cutoff}
        """).fetchdf()

        if len(df) < 1000:
            log.warning("  Too few pitches for blocking model (%d)", len(df))
            return

        log.info("  Loaded %d pitches for blocking model", len(df))

        # The height at the catcher, about 3.9 ft behind the front of the plate:
        # a simple drop over the extra flight time (mph × 1.467 = ft/s).
        extra_time = 3.9 / (df["end_speed"].clip(lower=50) * 1.467)
        gravity_drop = 0.5 * GRAVITY_FPS2 * extra_time**2
        # A downward velocity (vz0 at the 50 ft plane, often negative) adds drop.
        pitch_drop = df["vz0"].clip(upper=0).abs() * extra_time * 0.3  # partial effect
        df["height_at_catcher"] = df["plate_z"] - gravity_drop - pitch_drop

        df["bounced"] = (df["height_at_catcher"] <= 0.3).astype(int)

        # The distance from the zone centre, taken as 2.0 ft high.
        df["dist_from_center"] = np.sqrt(df["plate_x"] ** 2 + (df["plate_z"] - 2.0) ** 2)

        df["lateral_dist"] = df["plate_x"].abs()

        df["pbwp"] = df["passed_ball_wild_pitch"].astype(int)

        feature_cols = [
            "height_at_catcher",
            "bounced",
            "dist_from_center",
            "lateral_dist",
            "end_speed",
            "break_horizontal",
            "break_vertical",
        ]
        df_model = df.dropna(subset=feature_cols + ["pbwp"])
        X = df_model[feature_cols].fillna(0).values
        y = df_model["pbwp"].values

        model = _fit_logistic_model(X, y)
        if model is None:
            log.error("  Blocking model fit failed — skipping")
            return

        df_model["expected_pbwp"] = _predict_proba(model, X)

        blocking_agg = (
            df_model.groupby(["catcher_id", "season"])
            .agg(
                pitches_received=("pbwp", "count"),
                expected_pbwp=("expected_pbwp", "sum"),
                actual_pbwp=("pbwp", "sum"),
            )
            .reset_index()
        )

        blocking_agg["blocks_above_average"] = (
            blocking_agg["expected_pbwp"] - blocking_agg["actual_pbwp"]
        )
        blocking_agg["blocking_runs"] = blocking_agg["blocks_above_average"] * RUNS_PER_BLOCK_SAVED

        # The breakdown: bounced, high (over 4 ft) and wide (over 1.5 ft from the centre).
        for cat_name in ("bounced", "high", "lateral"):
            if cat_name == "bounced":
                mask = df_model["bounced"] == 1
            elif cat_name == "high":
                mask = df_model["height_at_catcher"] > 4.0
            else:
                mask = df_model["lateral_dist"] > 1.5

            cat_agg = (
                df_model[mask]
                .groupby(["catcher_id", "season"])
                .agg(
                    cat_expected=("expected_pbwp", "sum"),
                    cat_actual=("pbwp", "sum"),
                )
                .reset_index()
            )
            cat_agg[f"blocks_aa_{cat_name}"] = cat_agg["cat_expected"] - cat_agg["cat_actual"]
            blocking_agg = blocking_agg.merge(
                cat_agg[["catcher_id", "season", f"blocks_aa_{cat_name}"]],
                on=["catcher_id", "season"],
                how="left",
            )

        self._conn.register("blocking_agg", blocking_agg)
        self._conn.execute("""
            DROP TABLE IF EXISTS _tmp_blocking;
            CREATE TABLE _tmp_blocking AS SELECT * FROM blocking_agg;
        """)
        self._conn.unregister("blocking_agg")

        log.info("  Blocking computed for %d catcher-seasons", len(blocking_agg))

    # ------------------------------------------------------------------
    # The catcher throwing, by base
    # ------------------------------------------------------------------

    def _compute_catcher_throwing(self, seasons: list[int], asof: date | None = None) -> None:
        """Compute each catcher's stolen-base prevention, by the base attempted.

        The step also computes ``steal_attempt_rate_against``, the catcher
        engine's deterrence sub-score: the steal attempts of second and third
        base per steal chance. The chances count each distinct (plate
        appearance, base state) with a runner on first and second base empty,
        or a runner on second and third base empty. The rate is NULL below 100
        chances.

        Writes ``_tmp_catcher_throwing``. ``asof`` keeps both ``raw.pitches``
        reads to ``game_date <= asof``.
        """
        log.info("Computing catcher throwing metrics …")
        season_list = sql_seasons(seasons)
        date_cutoff = f"AND game_date <= DATE '{asof.isoformat()}'" if asof is not None else ""

        self._conn.execute(f"""
            DROP TABLE IF EXISTS _tmp_catcher_throwing;
            CREATE TABLE _tmp_catcher_throwing AS

            WITH sb_events AS (
                -- SIM-506: attempt labels = columns OR events (a PA-ending
                -- caught stealing lives only in `events`; the columns alone
                -- hid 43% of 2B caught stealings and READ every catcher's
                -- cs_rate low).
                SELECT
                    fielder_2 AS catcher_id,
                    season,
                    {sql_steal_attempt("2b")}   AS att_2b,
                    {sql_steal_success("2b")}   AS suc_2b,
                    {sql_steal_attempt("3b")}   AS att_3b,
                    {sql_steal_success("3b")}   AS suc_3b,
                    {sql_steal_attempt("home")} AS att_home,
                    {sql_steal_success("home")} AS suc_home
                FROM pg.raw.pitches
                WHERE season IN ({season_list})
                  {date_cutoff}
                  AND {sql_any_steal_attempt()}
            ),
            sb_aggregated AS (
                SELECT
                    catcher_id,
                    season,
                    COUNT(*) AS sb_attempts_faced,

                    -- Overall CS
                    SUM(CASE WHEN (att_2b AND NOT suc_2b)
                               OR (att_3b AND NOT suc_3b)
                               OR (att_home AND NOT suc_home)
                             THEN 1 ELSE 0 END) AS cs_total,

                    -- 2B attempts
                    SUM(CASE WHEN att_2b THEN 1 ELSE 0 END) AS sb_attempts_2b,
                    SUM(CASE WHEN att_2b AND NOT suc_2b THEN 1 ELSE 0 END)
                        * 1.0 / NULLIF(SUM(CASE WHEN att_2b THEN 1 ELSE 0 END), 0)
                        AS cs_rate_2b,

                    -- 3B attempts
                    SUM(CASE WHEN att_3b THEN 1 ELSE 0 END) AS sb_attempts_3b,
                    SUM(CASE WHEN att_3b AND NOT suc_3b THEN 1 ELSE 0 END)
                        * 1.0 / NULLIF(SUM(CASE WHEN att_3b THEN 1 ELSE 0 END), 0)
                        AS cs_rate_3b,

                    -- Overall rates
                    SUM(CASE WHEN (att_2b AND NOT suc_2b)
                               OR (att_3b AND NOT suc_3b)
                               OR (att_home AND NOT suc_home)
                             THEN 1 ELSE 0 END) * 1.0 / NULLIF(COUNT(*), 0) AS cs_rate,

                    1.0 - (SUM(CASE WHEN (att_2b AND NOT suc_2b)
                                      OR (att_3b AND NOT suc_3b)
                                      OR (att_home AND NOT suc_home)
                                    THEN 1 ELSE 0 END) * 1.0 / NULLIF(COUNT(*), 0))
                        AS sb_allowed_rate,

                    -- SIM-073 numerator: total steal *attempts* against this catcher
                    -- across 2B + 3B (home steal attempts excluded — they're a
                    -- different baseball action, not a catcher-arm decision).
                    SUM(CASE WHEN att_2b OR att_3b THEN 1 ELSE 0 END)
                        AS steal_attempts_2b_or_3b
                FROM sb_events
                GROUP BY catcher_id, season
            ),
            -- SIM-073: PA-level opportunity counter.  One row per
            -- (catcher, game, at-bat) regardless of pitch count, so a
            -- 7-pitch PA contributes exactly 1 opportunity.
            catcher_pa_state AS (
                SELECT DISTINCT
                    fielder_2 AS catcher_id,
                    season,
                    game_pk,
                    at_bat_number,
                    on_1b,
                    on_2b,
                    on_3b
                FROM pg.raw.pitches
                WHERE season IN ({season_list})
                  {date_cutoff}
                  AND fielder_2 IS NOT NULL
            ),
            catcher_opportunities AS (
                SELECT
                    catcher_id,
                    season,
                    -- 1B opportunity: runner on 1B with 2B empty.  Excludes
                    -- forced-advance scenarios (2B occupied) where the runner
                    -- has no stealing lane.
                    SUM(CASE WHEN on_1b IS NOT NULL AND on_2b IS NULL
                             THEN 1 ELSE 0 END) AS opp_1b_pa,
                    -- 2B opportunity: runner on 2B with 3B empty.
                    SUM(CASE WHEN on_2b IS NOT NULL AND on_3b IS NULL
                             THEN 1 ELSE 0 END) AS opp_2b_pa
                FROM catcher_pa_state
                GROUP BY catcher_id, season
            )
            SELECT
                COALESCE(sa.catcher_id, co.catcher_id) AS catcher_id,
                COALESCE(sa.season, co.season)         AS season,
                COALESCE(sa.sb_attempts_faced, 0)      AS sb_attempts_faced,
                COALESCE(sa.cs_total, 0)               AS cs_total,
                sa.sb_attempts_2b,
                sa.cs_rate_2b,
                sa.sb_attempts_3b,
                sa.cs_rate_3b,
                sa.cs_rate,
                sa.sb_allowed_rate,

                -- SIM-073 deterrence rate
                COALESCE(co.opp_1b_pa, 0) + COALESCE(co.opp_2b_pa, 0)
                    AS sb_opportunities_pa,
                CASE WHEN COALESCE(co.opp_1b_pa, 0) + COALESCE(co.opp_2b_pa, 0) >= 100
                     THEN COALESCE(sa.steal_attempts_2b_or_3b, 0) * 1.0
                          / NULLIF(COALESCE(co.opp_1b_pa, 0) + COALESCE(co.opp_2b_pa, 0), 0)
                     ELSE NULL
                END AS steal_attempt_rate_against
            FROM sb_aggregated sa
            FULL OUTER JOIN catcher_opportunities co
                ON sa.catcher_id = co.catcher_id
               AND sa.season     = co.season
        """)

        log.info("  Catcher throwing metrics computed.")
