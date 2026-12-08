"""Fill the columns a season aggregate cannot fill itself.

The uncaught-third-strike slice of the catcher rows, and the outfield arm block of
the fielder rows. The arm block reads the advancement pool, so it runs after the pools.
"""

from __future__ import annotations

import logging
from datetime import date

from db.introspect import duck_table_exists
from profiles.base import ComputorBase
from profiles.shrink_to_league import shrink_counts_to_league_sql
from profiles.sql import sql_seasons

log = logging.getLogger("player_profile_computor")


class LateColumnsMixin(ComputorBase):
    """Fills the uncaught-third-strike slice and the outfield arm block."""

    #: The weight, in third strikes, that shrinks a catcher's uncaught-third-strike
    #: rate toward the league rate (an empirical-Bayes prior). The event is rare,
    #: about 0.2% of third strikes (about 80 a season, league-wide), so one
    #: catcher-season's raw rate is mostly noise. A catcher needs about 2,000
    #: received third strikes (about three full seasons) to move halfway from
    #: the league rate.
    _UNCAUGHT_K3_EB_PRIOR_N = 2000.0

    def _compute_catcher_uncaught_k3(self, seasons: list[int], asof: date | None = None) -> None:
        """Add the uncaught-third-strike slice to the catcher receiving profile.

        A strikeout whose final-pitch description names a wild pitch or a
        passed ball is an uncaught third strike. The label is exact for this
        data: a get-away pitch earlier in the plate appearance never shows in
        the strikeout's description. The catcher is the final pitch's own
        ``fielder_2``.

        The step updates the rows of ``derived.catcher_season_metrics`` that the
        aggregate just wrote. The raw counts go to the ``sample_`` columns,
        which the similarity score leaves out. The one column the score reads,
        ``uncaught_k3_rate_eb``, is the rate shrunk toward the season's league
        rate by :data:`_UNCAUGHT_K3_EB_PRIOR_N`.

        ``asof`` keeps ``raw.pitches`` to ``game_date <= asof``, the cutoff of
        the rows the step updates, so the third-strike sample and the rest of
        the row hold one point in time. This is the last catcher step, so the
        leakage check of every catcher step runs here.
        """
        log.info("Computing catcher uncaught strike-3 rates (SIM-517) …")
        season_list = sql_seasons(seasons)
        asof_date = asof or date.today()
        date_cutoff = f"AND game_date <= DATE '{asof_date.isoformat()}'" if asof is not None else ""
        self._conn.execute(f"""
            CREATE OR REPLACE TEMP TABLE _tmp_uncaught_k3 AS
            SELECT
                fielder_2 AS catcher_id,
                season,
                COUNT(*) AS k3_received,
                COUNT(*) FILTER (
                    WHERE des ILIKE '%wild pitch%' OR des ILIKE '%passed ball%'
                ) AS uncaught_k3
            FROM pg.raw.pitches
            WHERE season IN ({season_list})
              AND events IN ('strikeout', 'strikeout_double_play')
              AND fielder_2 IS NOT NULL
              {date_cutoff}
            GROUP BY 1, 2
        """)
        # The thin-sample rule in its count form: the catcher's uncaught third
        # strikes, plus the prior's third strikes at the season's league rate.
        shrunk_rate = shrink_counts_to_league_sql(
            own_total="k.uncaught_k3",
            n="k.k3_received",
            league="lg.league_rate",
            prior=float(self._UNCAUGHT_K3_EB_PRIOR_N),
        )
        self._conn.execute(f"""
            UPDATE derived.catcher_season_metrics m SET
                sample_k3_received = k.k3_received,
                sample_uncaught_k3 = k.uncaught_k3,
                uncaught_k3_rate_eb = {shrunk_rate}
            FROM _tmp_uncaught_k3 k
            JOIN (
                SELECT season,
                       SUM(uncaught_k3)::DOUBLE / NULLIF(SUM(k3_received), 0)
                           AS league_rate
                FROM _tmp_uncaught_k3 GROUP BY season
            ) lg ON lg.season = k.season
            WHERE m.player_id = k.catcher_id AND m.season = k.season
        """)
        n = self._conn.execute(
            "SELECT COUNT(*), COALESCE(SUM(sample_uncaught_k3), 0) "
            f"FROM derived.catcher_season_metrics WHERE season IN ({season_list}) "
            "AND sample_k3_received IS NOT NULL"
        ).fetchone()
        self._conn.execute("DROP TABLE IF EXISTS _tmp_uncaught_k3")
        rows, uncaught = (int(n[0]), int(n[1])) if n and len(n) >= 2 else (0, 0)
        log.info("  Uncaught K3: %d catcher-seasons updated, %d uncaught K3s.", rows, uncaught)
        self._assert_catcher_profiles_have_no_leakage(seasons, asof_date)

    def _assert_catcher_profiles_have_no_leakage(self, seasons: list[int], asof: date) -> None:
        """Run the cutoff leakage check on ``raw.pitches``.

        Framing, blocking, throwing and the uncaught-third-strike step read
        ``raw.pitches`` under the same season and cutoff filter, so one check
        covers all four. The two Savant boards carry no date to check; the
        season shift guards them.
        """
        self._check_pitch_sources_leakage(seasons, asof)

    # ------------------------------------------------------------------
    # The outfield arm block, from the advancement pool
    # ------------------------------------------------------------------

    def _fill_outfield_arm_block(self, seasons: list[int], asof: date | None = None) -> None:
        """Fill the outfield arm columns from ``sim.advancement_opportunity_pool``,
        per (fielder, position, season).

        The pool holds one row per real chance to take an extra base, with the
        fielder who fielded the ball and his position. The step counts each
        outfielder's chances, the attempts against him and the runners he threw
        out, then writes the six arm columns on his fielder row.
        ``arm_advancement_prevention`` compares his attempts with the pool's own
        attempt rate in the same season, decision, outs AND position. Runners
        take the extra base less often against a left fielder because of the
        geometry, not his arm, so 0 means average at every position.

        The step first resets the seven arm columns on every fielder row of the
        requested seasons, then writes the block where the pool holds a chance.
        So a row the pool does not support (a stale block from an earlier
        source, or a position the player did not field that season) ends NULL.

        Run the step AFTER the pools are built. A cutoff filters the pool by
        ``game_date``, so the block is exact to the day, with no season shift.
        With no pool (a fresh database) the step logs a warning and leaves the
        block NULL; the next nightly fills it. ``of_arm_runs`` stays NULL: the
        model does not read it.
        """
        if not duck_table_exists(self._conn, "sim", "advancement_opportunity_pool"):
            log.warning("  arm block skipped: sim.advancement_opportunity_pool absent")
            return
        log.info("Filling the outfield arm block from the advancement pool …")
        season_list = sql_seasons(seasons)
        date_cutoff = f"AND game_date <= DATE '{asof.isoformat()}'" if asof is not None else ""
        self._conn.execute(f"""
            CREATE OR REPLACE TEMP TABLE _arm AS
            WITH pool AS (
                SELECT season, scenario, from_base, target_base, outs,
                       fielder_id, fielder_pos, attempted, safe
                FROM sim.advancement_opportunity_pool
                WHERE season IN ({season_list})
                  AND fielder_pos IN (7, 8, 9)
                  AND fielder_id IS NOT NULL
                  {date_cutoff}
            ),
            -- What a generic fielder AT HIS POSITION concedes in the same
            -- cell: season x decision x outs x position. Without the
            -- position the prevention carries a position offset (2024:
            -- LF about +0.045, CF and RF about -0.02), because runners
            -- challenge a left fielder less on the same decision.
            expected AS (
                SELECT season, scenario, from_base, target_base, outs, fielder_pos,
                       AVG(attempted::INT) AS rate
                FROM pool
                GROUP BY 1, 2, 3, 4, 5, 6
            )
            SELECT p.fielder_id AS player_id,
                   CASE p.fielder_pos WHEN 7 THEN 'LF' WHEN 8 THEN 'CF' ELSE 'RF' END AS position,
                   p.season,
                   COUNT(*)                                                    AS chances,
                   SUM(p.attempted::INT)                                       AS attempts,
                   SUM(CASE WHEN p.attempted AND NOT p.safe THEN 1 ELSE 0 END) AS thrown_out,
                   SUM(e.rate)                                                 AS expected_attempts
            FROM pool p
            JOIN expected e USING (season, scenario, from_base, target_base, outs, fielder_pos)
            GROUP BY 1, 2, 3
        """)
        # The join UPDATE below touches only the rows the pool supports. Reset
        # every row of the run's seasons first, so none keeps a stale block.
        # The infield and the catcher never carry one, so the reset covers
        # every position.
        self._conn.execute(f"""
            UPDATE derived.fielder_season_metrics SET
                arm_opportunities          = NULL,
                arm_holds                  = NULL,
                arm_hold_rate              = NULL,
                arm_assists                = NULL,
                arm_thrown_out_rate        = NULL,
                arm_advancement_prevention = NULL,
                of_arm_runs                = NULL
            WHERE season IN ({season_list})
        """)
        self._conn.execute("""
            UPDATE derived.fielder_season_metrics f SET
                arm_opportunities          = a.chances,
                arm_holds                  = a.chances - a.attempts,
                arm_hold_rate              = 1.0 - a.attempts * 1.0 / a.chances,
                arm_assists                = a.thrown_out,
                -- NULL until a runner has challenged him.
                arm_thrown_out_rate        = a.thrown_out * 1.0 / NULLIF(a.attempts, 0),
                arm_advancement_prevention = (a.expected_attempts - a.attempts) / a.chances
            FROM _arm a
            WHERE f.player_id = a.player_id
              AND f.position = a.position
              AND f.season = a.season
        """)
        self._conn.execute("DROP TABLE IF EXISTS _arm")
        self._check_leakage(
            "sim.advancement_opportunity_pool",
            f"SELECT MAX(game_date) FROM sim.advancement_opportunity_pool "
            f"WHERE season IN ({season_list}) {date_cutoff}",
            asof or date.today(),
        )
        log.info("  outfield arm block filled from the advancement pool.")
