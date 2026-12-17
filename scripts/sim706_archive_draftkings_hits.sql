-- SIM-706: move DraftKings' hits rows of 2024-08-23 to 2024-09-05 into the archive, in one
-- transaction.
--
-- BettingPros filed DraftKings' hits + runs + RBIs prices under the hits market (287) on
-- those official dates. On the last two days it mixed them with real hits prices, sometimes
-- inside one player's entry, so the whole window goes: 3,372 closing and 2,426 opening rows,
-- 5,798 in all, measured 2026-12-16. The loader refuses the same rows from now on
-- (PROP_EXCLUDED_WINDOWS in betting/bettingpros/fetch_odds.py).
--
-- The file stops and changes nothing if it finds more rows than that. A second run moves 0.
--
-- To undo it, move the rows back with the same WHERE clause and the two tables swapped.
-- Run from the repo root, in cmd.exe or Git Bash (PowerShell has no "<"):
--   docker compose exec -T db psql -U baseball_user -d baseball_sim -v ON_ERROR_STOP=1 < scripts/sim706_archive_draftkings_hits.sql

BEGIN;

DO $$
DECLARE
    moved integer;
BEGIN
    WITH gone AS (
        DELETE FROM raw.prop_odds o
        USING raw.games g
        WHERE g.game_pk = o.game_pk
          AND g.game_date BETWEEN DATE '2024-08-23' AND DATE '2024-09-05'
          AND o.book = 'bp:12'
          AND o.prop_stat = 'hits'
        RETURNING o.*
    )
    INSERT INTO raw.prop_odds_archive SELECT * FROM gone;
    GET DIAGNOSTICS moved = ROW_COUNT;
    IF moved > 5798 THEN
        RAISE EXCEPTION 'moved % rows, expected at most 5798: nothing is changed', moved;
    END IF;
    RAISE NOTICE 'moved % rows to raw.prop_odds_archive', moved;
END $$;

COMMIT;
