"""Write step: the rows a game's pitches point at.

The venue, the teams, the players, the managers and the game row, then the
starting lineups and the official box score. The order follows the foreign keys.
"""

from __future__ import annotations

import logging
from datetime import date, datetime
from typing import Any

import psycopg2
import psycopg2.extras

from betting.load_current_odds import (
    PipelineBase,
)
from db.introspect import pg_column_exists_async
from ingest.games import fetch_game
from ingest.games.connection import Connections, exists_once, get_conn
from ingest.games.parse_box_score import parse_boxscore, parse_bullpen_listing
from ingest.games.parse_game_details import (
    MissingVenueError,
    _first_nonblank,
    _map_game_status,
    _parse_wind,
    _resolve_venue_id,
    build_starting_lineup_rows,
    parse_height,
)
from ingest.games.write_box_score import persist_bullpen_sync, persist_sync

log = logging.getLogger(__name__)


# ------------------------------------------------------------------
# The foreign-key parents, written before every raw.pitches insert
# ------------------------------------------------------------------


def ensure_prerequisites(db: Connections, game_pk: int, game_dict: dict) -> None:
    """Make sure every foreign-key parent of ``raw.pitches`` exists before the insert.

    The order follows the foreign keys:

        raw.venues  →  raw.teams  →  raw.players
                                  →  raw.managers
                                  →  raw.games

    Then it writes the starting lineups and the box score. A step checks the
    database first and calls the MLB Stats API only for a missing id, so after
    the first games of a backfill most games make no extra call.
    """
    gd = game_dict["gameData"]
    managers = game_dict["_managers"]
    game_date = gd["datetime"]["officialDate"]
    season = int(game_date[:4])

    venue_id = _resolve_venue_id(game_pk, gd)
    home_team_id = gd["teams"]["home"]["id"]
    away_team_id = gd["teams"]["away"]["id"]

    ensure_venue(db, venue_id, season)
    ensure_teams(db, home_team_id, away_team_id, season, gd)
    ensure_players(db, game_dict)
    ensure_managers(db, managers, home_team_id, away_team_id, season, game_date)
    # The FULL game_dict: the linescore and the decisions are under liveData.
    ensure_game(db, game_pk, season, game_dict, managers)
    ensure_game_lineups(db, game_pk, season, game_dict)
    # The official box score, the truth the props are graded on, from the
    # same payload. A failure here logs a warning and never fails the game.
    ensure_game_player_stats(db, game_pk, season, game_date, game_dict, home_team_id, away_team_id)


# --- Venues -------------------------------------------------------------


def ensure_venue(db: Connections, venue_id: int, season: int, *, force: bool = False) -> None:
    """Upsert the ``raw.venues`` row of a venue and season when it is missing.

    The dimensions come from Baseball Savant's park-factor page, with the
    venue page as the fallback. The surface, the roof and the location come
    from the MLB venues endpoint.

    ``force=True`` skips the existence check and re-fetches. On a conflict the
    insert updates the name, the surface, the roof, the elevation and the five
    fence distances; it leaves the wall heights, the city, the state, the
    capacity and the coordinates. ``repair_games.py --refresh-venues`` uses it:
    a venue row cannot be deleted and reloaded, because ``raw.pitches``
    references it.
    """
    if not force:
        with get_conn(db) as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT 1 FROM raw.venues WHERE venue_id = %s AND season = %s",
                (venue_id, season),
            )
            if cur.fetchone() is not None:
                return  # already exists

    log.info("  Fetching missing venue %s, season %s", venue_id, season)

    dimensions, v = fetch_game.fetch_venue(venue_id, season)

    field = v.get("fieldInfo", {})
    location = v.get("location", {})

    # The feed's turf type reads "Artificial Turf" or a kind of "Grass".
    surface_raw = field.get("turfType", "Grass")
    surface = (
        "Turf" if "turf" in surface_raw.lower() or "artificial" in surface_raw.lower() else "Grass"
    )

    # The feed's roof type → the raw.venues value.
    roof_raw = field.get("roofType", "Open")
    roof_map = {"Open": "Open", "Retractable": "Retractable", "Indoor": "Dome", "Dome": "Dome"}
    roof_type = roof_map.get(roof_raw, "Open")

    coords = location.get("defaultCoordinates", {})
    elevation = location.get("elevation", 0) or 0

    with get_conn(db) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO raw.venues (
                    venue_id, season, venue_name, city, state,
                    surface, roof_type, elevation_ft,
                    lf_dist, lf_gap_dist, cf_dist, rf_gap_dist, rf_dist,
                    lf_wall_ht, lf_gap_wall_ht, cf_wall_ht, rf_gap_wall_ht, rf_wall_ht,
                    capacity,
                    coordinates_lat, coordinates_lon
                ) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                ON CONFLICT (venue_id, season) DO UPDATE SET
                    venue_name      = EXCLUDED.venue_name,
                    surface         = EXCLUDED.surface,
                    roof_type       = EXCLUDED.roof_type,
                    elevation_ft    = EXCLUDED.elevation_ft,
                    lf_dist         = EXCLUDED.lf_dist,
                    lf_gap_dist     = EXCLUDED.lf_gap_dist,
                    cf_dist         = EXCLUDED.cf_dist,
                    rf_gap_dist     = EXCLUDED.rf_gap_dist,
                    rf_dist         = EXCLUDED.rf_dist,
                    updated_at      = NOW()
                """,
                (
                    venue_id,
                    season,
                    # The two Savant payloads name the venue under different
                    # keys: `venue_name_short` (park factors) and `name` (the
                    # venue page). The MLB record is the last resort.
                    _first_nonblank(
                        dimensions.get("venue_name_short"),
                        dimensions.get("name"),
                        v.get("name"),
                    ),
                    location.get("city", ""),
                    location.get("stateAbbrev", ""),
                    surface,
                    roof_type,
                    int(elevation),
                    dimensions.get("distance_lf_line", dimensions.get("left_line", None)),
                    dimensions.get("distance_lf_gap", dimensions.get("left_center", None)),
                    dimensions.get("distance_cf", dimensions.get("center", None)),
                    dimensions.get("distance_rf_gap", dimensions.get("right_center", None)),
                    dimensions.get("distance_rf_line", dimensions.get("right_line", None)),
                    dimensions.get("height_lf_line", None),
                    dimensions.get("height_lf_gap", None),
                    dimensions.get("height_cf", None),
                    dimensions.get("height_rf_gap", None),
                    dimensions.get("height_rf_line", None),
                    v.get("capacity"),
                    coords.get("latitude"),
                    coords.get("longitude"),
                ),
            )
        conn.commit()


# --- Players ------------------------------------------------------------


def ensure_players(db: Connections, game_dict: dict) -> None:
    """Upsert ``raw.players`` for every player in the game's box score.

    The person record comes from the feed's ``gameData.players.ID<pid>`` (no
    extra HTTP call), then the box-score entry, then ``/people/{pid}``. A
    player whose batting or throwing hand stays unknown is skipped, never
    guessed: ``simulation/lineup_resolver`` feeds ``bats`` and ``throws`` into
    the sampler's hard filter, and nothing else corrects a wrong hand.
    ``raw.players`` has no season column, so the next reload corrects a wrong
    row.
    """
    boxscore = game_dict.get("liveData", {}).get("boxscore", {}).get("teams", {})
    # The feed's own person records, already fetched.
    game_people = game_dict.get("gameData", {}).get("players", {}) or {}

    players_raw: dict[int, dict] = {}
    for side in ("home", "away"):
        for _key, pdata in boxscore.get(side, {}).get("players", {}).items():
            pid = pdata["person"]["id"]
            players_raw[pid] = pdata

    if not players_raw:
        return

    rows: list[tuple] = []
    skipped: list[int] = []
    for pid, pdata in players_raw.items():
        # Merge, the fullest record first: gameData.players, then the box score.
        person: dict[str, Any] = {}
        person.update(game_people.get(f"ID{pid}", {}) or {})
        for k, v in (pdata.get("person") or {}).items():
            person.setdefault(k, v)

        bats = (person.get("batSide") or {}).get("code")
        throws = (person.get("pitchHand") or {}).get("code")

        if not bats or not throws:
            # The last resort: the person endpoint. On a failure the player is
            # skipped, so a later reload can add him with real data.
            try:
                people = fetch_game.fetch_person(pid)
                if not people:
                    raise ValueError("people[] was empty")
                person = {**people[0], **{k: v for k, v in person.items() if v}}
                bats = (person.get("batSide") or {}).get("code")
                throws = (person.get("pitchHand") or {}).get("code")
            except Exception as exc:  # noqa: BLE001 — skip, never fabricate
                log.warning("People API failed for player %s: %s", pid, exc)

        if not bats or not throws:
            skipped.append(pid)
            continue

        name = person.get("fullName") or ""
        first = person.get("firstName") or ""
        last = person.get("lastName") or ""
        # The box score's `position` is the LAST position the player held in
        # this game (see `starting_position` in ingest/mlb/game_feed.py), so
        # `raw.players.primary_position` holds the last position of the last
        # game loaded. The default is 'UT' (utility): a default of 'P' asserts
        # a fact about anyone whose position is absent.
        position = (pdata.get("position") or {}).get("abbreviation") or "UT"

        rows.append(
            (
                pid,
                name,
                first or name,
                last or name,
                person.get("birthDate"),
                bats,
                throws,
                position,
                parse_height(person.get("height")),
                person.get("weight"),
                person.get("mlbDebutDate"),
            )
        )

    if skipped:
        log.warning(
            "  %d player(s) skipped — handedness could not be established, and "
            "guessing it would silently mis-draw every PA they take in /simulate: %s",
            len(skipped),
            skipped,
        )
    if not rows:
        return

    with get_conn(db) as conn:
        try:
            with conn.cursor() as cur:
                psycopg2.extras.execute_batch(
                    cur,
                    """
                    INSERT INTO raw.players (
                        player_id, full_name, first_name, last_name,
                        birth_date, bats, throws, primary_position,
                        height_inches, weight_lbs, mlb_debut_date
                    ) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                    ON CONFLICT (player_id) DO UPDATE SET
                        full_name        = EXCLUDED.full_name,
                        first_name       = EXCLUDED.first_name,
                        last_name        = EXCLUDED.last_name,
                        bats             = EXCLUDED.bats,
                        throws           = EXCLUDED.throws,
                        primary_position = EXCLUDED.primary_position,
                        birth_date       = COALESCE(EXCLUDED.birth_date,     raw.players.birth_date),
                        height_inches    = COALESCE(EXCLUDED.height_inches,  raw.players.height_inches),
                        weight_lbs       = COALESCE(EXCLUDED.weight_lbs,     raw.players.weight_lbs),
                        mlb_debut_date   = COALESCE(EXCLUDED.mlb_debut_date, raw.players.mlb_debut_date),
                        updated_at       = NOW()
                    """,
                    rows,
                )
            conn.commit()
        except Exception:
            conn.rollback()
            raise


def ensure_teams(
    db: Connections, home_team_id: int, away_team_id: int, season: int, gd: dict
) -> None:
    """Upsert ``raw.teams`` for each of the game's two teams that is missing.

    The feed carries every team value. ``ensure_venue`` first makes sure the
    team's home park exists.
    """
    needed = {home_team_id, away_team_id}
    with get_conn(db) as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT team_id FROM raw.teams WHERE season = %s AND team_id = ANY(%s)",
            (
                season,
                list(needed),
            ),
        )
        existing = {r[0] for r in cur.fetchall()}

    missing = needed - existing
    if not missing:
        return

    # The feed's division name → the raw.teams value.
    div_map = {
        "American League East": "AL East",
        "American League Central": "AL Central",
        "American League West": "AL West",
        "National League East": "NL East",
        "National League Central": "NL Central",
        "National League West": "NL West",
    }

    rows = []
    for side in ("home", "away"):
        t = gd["teams"][side]
        tid = t["id"]
        if tid not in missing:
            continue

        league_name = t.get("league", {}).get("name", "")
        league_code = "AL" if "American" in league_name else "NL"
        division = div_map.get(t.get("division", {}).get("name", ""), "AL East")
        # The team's OWN venue is its home park, the right value for
        # raw.teams. The game's venue is only a fallback, and a neutral-site
        # game may have none, so the lookup is guarded.
        venue_id = t.get("venue", {}).get("id") or (gd.get("venue") or {}).get("id")
        if venue_id is None:
            raise MissingVenueError(
                f"team {tid} is missing from raw.teams and neither it nor the game "
                f"feed carries a venue, so its home park cannot be established. "
                f"Backfill the team first, or register the game in _VENUE_OVERRIDES."
            )
        ensure_venue(db, venue_id, season)

        rows.append((tid, season, t["name"], t["abbreviation"], league_code, division, venue_id))

    if not rows:
        return

    log.info("  Inserting missing teams: %s", [r[0] for r in rows])
    with get_conn(db) as conn:
        with conn.cursor() as cur:
            for row in rows:
                cur.execute(
                    """
                    INSERT INTO raw.teams
                        (team_id, season, team_name, team_abbrev, league, division, venue_id)
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (team_id, season) DO UPDATE SET
                        team_name   = EXCLUDED.team_name,
                        team_abbrev = EXCLUDED.team_abbrev,
                        updated_at  = NOW()
                    """,
                    row,
                )
        conn.commit()


def ensure_managers(
    db: Connections,
    managers: dict,
    home_team_id: int,
    away_team_id: int,
    season: int,
    game_date: str,
) -> None:
    """Upsert ``raw.managers`` for the game's home and away managers.

    The key is ``(manager_id, season)``. A NULL ``season_end`` means "manages
    the team now" (``idx_managers_active`` indexes it). The function inserts
    only a manager who has no row for the season. A manager who has a row is
    left as he is, so a stint that the function closed stays closed when he
    returns. No code reads ``season_end`` today.

    A new manager closes the active stint of the team's incumbent on the
    game's date.
    """
    candidates = [
        (managers["home_manager_id"], managers["home_manager_name"], home_team_id),
        (managers["away_manager_id"], managers["away_manager_name"], away_team_id),
    ]
    # The feed may name no manager (an empty id).
    candidates = [(mid, name, tid) for mid, name, tid in candidates if mid]

    if not candidates:
        return
    check_managers = [mid for mid, _, _ in candidates]
    with get_conn(db) as conn, conn.cursor() as cur:
        cur.execute(
            """
                SELECT manager_id, season
                FROM raw.managers
                WHERE season = %s AND manager_id = ANY(%s)
                """,
            (season, check_managers),
        )
        existing = {(r[0], r[1]) for r in cur.fetchall()}

    missing = [(mid, name, tid) for mid, name, tid in candidates if (mid, season) not in existing]
    if not missing:
        return

    log.info("  Inserting missing managers: %s", [(m[0], m[2]) for m in missing])
    with get_conn(db) as conn:
        with conn.cursor() as cur:
            for mid, name, tid in missing:
                # The ACTIVE incumbent to hand over from. Only a row with a
                # NULL season_end is active, and the newest stint is the one
                # replaced: with three managers in a season, any other
                # choice closes the wrong stint.
                cur.execute(
                    """
                    SELECT manager_id
                    FROM   raw.managers
                    WHERE  manager_id <> %s
                      AND  season     = %s
                      AND  team_id    = %s
                      AND  season_end IS NULL
                    ORDER BY season_start DESC NULLS LAST
                    LIMIT 1
                    """,
                    (mid, season, tid),
                )
                m = cur.fetchone()
                if m is not None:
                    cur.execute(
                        """
                        UPDATE raw.managers
                           SET season_end = %s,
                               updated_at = NOW()
                         WHERE manager_id = %s
                           AND season     = %s
                           AND team_id    = %s
                        """,
                        (date.fromisoformat(game_date), m[0], season, tid),
                    )
                    cur.execute(
                        """
                        INSERT INTO raw.managers
                            (manager_id, season, full_name, team_id, season_start)
                        VALUES (%s, %s, %s, %s, %s)
                        ON CONFLICT (manager_id, season) DO UPDATE SET
                            full_name    = EXCLUDED.full_name,
                            team_id      = EXCLUDED.team_id,
                            season_start = COALESCE(raw.managers.season_start,
                                                    EXCLUDED.season_start),
                            season_end   = NULL,
                            updated_at   = NOW()
                        """,
                        (mid, season, name, tid, date.fromisoformat(game_date)),
                    )
                else:
                    cur.execute(
                        """
                        INSERT INTO raw.managers
                            (manager_id, season, full_name, team_id)
                        VALUES (%s, %s, %s, %s)
                        ON CONFLICT (manager_id, season) DO UPDATE SET
                            full_name  = EXCLUDED.full_name,
                            team_id    = EXCLUDED.team_id,
                            season_end = NULL,
                            updated_at = NOW()
                        """,
                        (mid, season, name, tid),
                    )
        conn.commit()


def ensure_game(
    db: Connections, game_pk: int, season: int, game_dict: dict, managers: dict
) -> None:
    """Upsert the ``raw.games`` row, after its venue, teams and managers exist.

    A completed game also gets its final score, its inning scores and the
    winning, losing and save pitchers. They come from ``liveData``: the
    linescore and the decisions live there, not in ``gameData``. The upsert
    always runs, so a re-fetch of a loaded game fills in its final score.
    """
    gd = game_dict["gameData"]
    live = game_dict.get("liveData", {})

    game_date = gd["datetime"]["officialDate"]
    venue_id = _resolve_venue_id(game_pk, gd)
    home_team_id = gd["teams"]["home"]["id"]
    away_team_id = gd["teams"]["away"]["id"]
    game_type = gd.get("game", {}).get("type", "R")
    status = _map_game_status(gd)

    # The final score, present once the game is complete.
    linescore = live.get("linescore", {})
    home_score = linescore.get("teams", {}).get("home", {}).get("runs")
    away_score = linescore.get("teams", {}).get("away", {}).get("runs")
    home_hits = linescore.get("teams", {}).get("home", {}).get("hits")
    away_hits = linescore.get("teams", {}).get("away", {}).get("hits")
    home_errors = linescore.get("teams", {}).get("home", {}).get("errors")
    away_errors = linescore.get("teams", {}).get("away", {}).get("errors")
    innings = linescore.get("currentInning")

    # The inning-by-inning scores, stored as JSONB.
    innings_data = linescore.get("innings", [])
    inning_scores = (
        {
            "home": [i.get("home", {}).get("runs") for i in innings_data],
            "away": [i.get("away", {}).get("runs") for i in innings_data],
        }
        if innings_data
        else None
    )

    # The winning, losing and save pitchers (under liveData.decisions).
    decisions = live.get("decisions", {})
    winning_pid = decisions.get("winner", {}).get("id")
    losing_pid = decisions.get("loser", {}).get("id")
    save_pid = decisions.get("save", {}).get("id")

    # The weather (this one IS under gameData).
    weather = gd.get("weather", {})
    wind_speed, wind_direction = _parse_wind(weather.get("wind"))

    log.info("  Upserting game record %s", game_pk)
    with get_conn(db) as conn:
        with conn.cursor() as cur:
            import json as _json

            cur.execute(
                """
                INSERT INTO raw.games (
                    game_pk, season, game_date, game_type, status,
                    venue_id, home_team_id, away_team_id,
                    home_manager_id, away_manager_id,
                    home_score_final, away_score_final,
                    innings_played,
                    home_hits, away_hits, home_errors, away_errors,
                    inning_scores,
                    winning_pitcher_id, losing_pitcher_id, save_pitcher_id,
                    weather_temp, weather_condition,
                    wind_speed, wind_direction
                ) VALUES (
                    %s,%s,%s,%s,%s,%s,%s,%s,%s,%s,
                    %s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,
                    %s,%s,%s,%s
                )
                -- SIM-440: refresh ALL 24 non-key columns on conflict.
                --
                -- This clause used to cover 6 of 25. Everything else was
                -- computed correctly above, bound into the INSERT, and then
                -- silently discarded on every re-fetch — so a game loaded
                -- once could never have its innings, hits, errors, inning
                -- scores, weather, venue or manager ids corrected, on any
                -- code path in the repo.
                --
                -- Two update policies, deliberately different:
                --
                --   EXCLUDED.x            (unconditional overwrite) for the
                --     identity/classification columns this loader is the
                --     AUTHORITY for. It reads gameData.datetime.officialDate;
                --     the live pipeline writes the UTC `gameDate` instead, so
                --     a CT/MT/PT night game it created is stamped with the
                --     NEXT calendar day. COALESCE would preserve that wrong
                --     value forever, because it is wrong but not NULL.
                --
                --   COALESCE(EXCLUDED.x, raw.games.x)  for enrichment that
                --     only exists once a game is Final. A scheduled or
                --     in-progress payload carries NULLs there, and must never
                --     blank out a good stored value.
                ON CONFLICT (game_pk) DO UPDATE SET
                    season             = EXCLUDED.season,
                    game_date          = EXCLUDED.game_date,
                    game_type          = EXCLUDED.game_type,
                    status             = EXCLUDED.status,
                    venue_id           = COALESCE(EXCLUDED.venue_id,           raw.games.venue_id),
                    home_team_id       = COALESCE(EXCLUDED.home_team_id,       raw.games.home_team_id),
                    away_team_id       = COALESCE(EXCLUDED.away_team_id,       raw.games.away_team_id),
                    home_manager_id    = COALESCE(EXCLUDED.home_manager_id,    raw.games.home_manager_id),
                    away_manager_id    = COALESCE(EXCLUDED.away_manager_id,    raw.games.away_manager_id),
                    home_score_final   = COALESCE(EXCLUDED.home_score_final,   raw.games.home_score_final),
                    away_score_final   = COALESCE(EXCLUDED.away_score_final,   raw.games.away_score_final),
                    innings_played     = COALESCE(EXCLUDED.innings_played,     raw.games.innings_played),
                    home_hits          = COALESCE(EXCLUDED.home_hits,          raw.games.home_hits),
                    away_hits          = COALESCE(EXCLUDED.away_hits,          raw.games.away_hits),
                    home_errors        = COALESCE(EXCLUDED.home_errors,        raw.games.home_errors),
                    away_errors        = COALESCE(EXCLUDED.away_errors,        raw.games.away_errors),
                    inning_scores      = COALESCE(EXCLUDED.inning_scores,      raw.games.inning_scores),
                    winning_pitcher_id = COALESCE(EXCLUDED.winning_pitcher_id, raw.games.winning_pitcher_id),
                    losing_pitcher_id  = COALESCE(EXCLUDED.losing_pitcher_id,  raw.games.losing_pitcher_id),
                    save_pitcher_id    = COALESCE(EXCLUDED.save_pitcher_id,    raw.games.save_pitcher_id),
                    weather_temp       = COALESCE(EXCLUDED.weather_temp,       raw.games.weather_temp),
                    weather_condition  = COALESCE(EXCLUDED.weather_condition,  raw.games.weather_condition),
                    wind_speed         = COALESCE(EXCLUDED.wind_speed,         raw.games.wind_speed),
                    wind_direction     = COALESCE(EXCLUDED.wind_direction,     raw.games.wind_direction),
                    updated_at         = NOW()
                """,
                (
                    game_pk,
                    season,
                    date.fromisoformat(game_date),
                    game_type,
                    status,
                    venue_id,
                    home_team_id,
                    away_team_id,
                    managers["home_manager_id"] or None,
                    managers["away_manager_id"] or None,
                    home_score,
                    away_score,
                    innings,
                    home_hits,
                    away_hits,
                    home_errors,
                    away_errors,
                    _json.dumps(inning_scores) if inning_scores else None,
                    winning_pid,
                    losing_pid,
                    save_pid,
                    weather.get("temp"),
                    weather.get("condition"),
                    wind_speed,
                    wind_direction,
                ),
            )
        conn.commit()


def ensure_game_lineups(db: Connections, game_pk: int, season: int, game_dict: dict) -> None:
    """Insert the starting-lineup rows into ``raw.game_lineups``.

    ``ON CONFLICT DO NOTHING`` on the natural key keeps a re-fetch from
    duplicating rows. :mod:`simulation.lineup_resolver` reads these rows to
    build the opening ``GameState`` of ``/simulate``.
    """
    rows = build_starting_lineup_rows(game_pk, season, game_dict)
    if not rows:
        return
    with get_conn(db) as conn, conn.cursor() as cur:
        # The live service writes a game's published (or projected) lineup
        # before the first pitch. The final box score is the authority, so
        # this transaction deletes those rows first. Otherwise a pre-game row
        # keeps the unique slot, and a player scratched after the last
        # pre-game poll stays in the lineup.
        if exists_once(db, cur, "raw.game_lineups", column="source"):
            cur.execute(
                "DELETE FROM raw.game_lineups WHERE game_pk = %s AND source <> 'box'",
                (game_pk,),
            )
        cur.executemany(
            """
            INSERT INTO raw.game_lineups
                (game_pk, season, team_id, player_id, batting_order,
                 position_code, is_starter, sequence)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
            ON CONFLICT (game_pk, team_id, player_id, sequence) DO NOTHING
            """,
            rows,
        )
        conn.commit()
    log.info("  Inserted %d starting-lineup rows for game %s", len(rows), game_pk)


def ensure_game_player_stats(
    db: Connections,
    game_pk: int,
    season: int,
    game_date: str,
    game_dict: dict,
    home_team_id: int,
    away_team_id: int,
) -> None:
    """Upsert the official per-player box score into ``raw.game_player_stats``.

    The live feed carries the box score under ``liveData.boxscore.teams``, so
    the loader writes it from the payload it holds, with no extra HTTP call.
    :func:`ingest.games.parse_box_score.parse_boxscore` emits one row per player who
    appeared; the upsert refreshes the game's rows on a reload. The same
    transaction writes the bullpen listing into ``raw.game_bullpen``.

    A failure here is never fatal: the pitch rows are the load's product. A
    box-score failure (an absent table, a malformed block, a transient
    database error) logs a warning and returns. A game with no box score
    writes nothing.
    """
    try:
        teams = game_dict.get("liveData", {}).get("boxscore", {}).get("teams", {})
        rows = parse_boxscore(
            teams or {},
            game_pk=game_pk,
            season=season,
            game_date=date.fromisoformat(str(game_date)[:10]),
            home_team_id=home_team_id,
            away_team_id=away_team_id,
        )
        if not rows:
            return
        with get_conn(db) as conn:
            try:
                with conn.cursor() as cur:
                    if not exists_once(
                        db,
                        cur,
                        "raw.game_player_stats",
                        absent_message=(
                            "raw.game_player_stats is absent (Alembic 0023 not "
                            "applied) — the official box score is not stored."
                        ),
                    ):
                        conn.rollback()
                        return
                    written = persist_sync(cur, rows)
                    # The pitchers the box score lists for each side: the
                    # simulator's bullpen for the game.
                    pen_written = 0
                    if exists_once(
                        db,
                        cur,
                        "raw.game_bullpen",
                        absent_message=(
                            "raw.game_bullpen is absent (Alembic 0025 not applied) "
                            "— the per-game bullpen listing is not stored."
                        ),
                    ):
                        # A savepoint: a bad listing must never cost the box
                        # rows their commit.
                        try:
                            cur.execute("SAVEPOINT sim427_bullpen")
                            pen_written = persist_bullpen_sync(
                                cur,
                                parse_bullpen_listing(
                                    teams or {},
                                    game_pk=game_pk,
                                    home_team_id=home_team_id,
                                    away_team_id=away_team_id,
                                ),
                            )
                            cur.execute("RELEASE SAVEPOINT sim427_bullpen")
                        except Exception as pen_exc:  # noqa: BLE001
                            cur.execute("ROLLBACK TO SAVEPOINT sim427_bullpen")
                            log.warning(
                                "SIM-427: bullpen listing not written for game %s: %s",
                                game_pk,
                                pen_exc,
                            )
                conn.commit()
            except Exception:
                conn.rollback()
                raise
        log.info(
            "  Upserted %d box-score rows + %d bullpen rows for game %s",
            written,
            pen_written,
            game_pk,
        )
    except Exception as exc:  # noqa: BLE001 — never fail the game load on the box
        log.warning("SIM-545: box-score rows not written for game %s: %s", game_pk, exc)


# The live service's game row (part 6, Step A)


class LiveGameRowMixin(PipelineBase):
    """Writes a game's row from its schedule entry (the live service's method group)."""

    async def on_game_live(self, game_pk: int, first_pitch_at: datetime) -> None:
        """The Preview-to-Live hook, once per game.

        Records ``raw.games.first_pitch_at`` (Alembic 0029; the first write
        wins, so a restart mid-game keeps the true instant). The closing-row
        promotion runs just before it in the poll.
        """
        if getattr(self, "_db", None) is None:
            return
        try:
            await self._db.execute(
                "UPDATE raw.games SET first_pitch_at = COALESCE(first_pitch_at, $2) WHERE game_pk = $1",
                int(game_pk),
                first_pitch_at,
            )
        except Exception as exc:  # noqa: BLE001 -- before 0029 the column is absent
            log.debug("first_pitch_at not recorded for game %s: %s", game_pk, exc)

    async def _upsert_game_record(self, game: dict) -> None:
        """
        Upserts a row in raw.games for the given game dict from the schedule API.
        Handles Preview → Live → Final transitions.
        """
        gd = game
        status_map = {
            "Preview": "Preview",
            "Live": "Live",
            "Final": "Final",
            "Postponed": "Postponed",
            "Cancelled": "Cancelled",
            "Suspended": "Suspended",
        }
        status = status_map.get(gd.get("status", {}).get("abstractGameState", "Preview"), "Preview")

        # The slate keys games on the league's official date (the local
        # calendar day). gameDate is the UTC start: a West Coast night game's
        # gameDate falls on the next UTC day.
        game_date = date.fromisoformat((gd.get("officialDate") or gd["gameDate"])[:10])

        # Supply season.  raw.games.season is INTEGER NOT NULL and is
        # half of all three composite FKs — (venue_id, season) -> raw.venues and
        # (home/away_team_id, season) -> raw.teams — but it was never included in
        # the INSERT, so EVERY game this pipeline had not seen before failed with
        # NotNullViolationError.  The failure was silent because the call site is
        # fire-and-forget (asyncio.create_task), and the ON CONFLICT DO UPDATE
        # path kept working for games the ETL had already loaded — so status
        # transitions looked healthy while no new game was ever created.
        #
        # The schedule API returns season as a STRING ("2024"), hence the int().
        # Fall back to the game-date year when the key is absent/unparseable so a
        # thin payload can never re-break the insert on a NOT NULL column.
        try:
            season = int(gd["season"])
        except (KeyError, TypeError, ValueError):
            season = game_date.year

        await self._db.execute(
            """
            INSERT INTO raw.games (
                game_pk, season, game_date, game_type, status,
                venue_id, home_team_id, away_team_id
            ) VALUES ($1, $2, $3, $4, $5, $6, $7, $8)
            ON CONFLICT (game_pk) DO UPDATE SET
                status     = EXCLUDED.status,
                updated_at = NOW()
            """,
            gd["gamePk"],
            season,
            game_date,
            gd.get("gameType", "R"),
            status,
            # Fall back to None (not 0) when the schedule API omits the
            # venue.  raw.games.venue_id is now nullable; ingest/parks/fill_missing_venues.py
            # fills these once the MLB API publishes the venue assignment.
            gd.get("venue", {}).get("id") or None,
            gd.get("teams", {}).get("home", {}).get("team", {}).get("id", 0),
            gd.get("teams", {}).get("away", {}).get("team", {}).get("id", 0),
        )
        await self._upsert_schedule_fields(gd)

    async def _upsert_schedule_fields(self, entry: dict) -> None:
        """The schedule's fields on the game row (Alembic 0029).

        Start time, doubleheader code and number, the detailed state and both
        probable pitchers. Best effort and separate from the INSERT, so a
        database without the 0029 columns keeps every game row it gets today.
        """
        exists = getattr(self, "_schedule_columns_exist", None)
        try:
            if exists is None:
                exists = await pg_column_exists_async(self._db, "raw", "games", "schedule_seen_at")
                self._schedule_columns_exist = exists
            if not exists:
                return
            from ingest.mlb.schedule import parse_game

            g = parse_game(entry)
            await self._db.execute(
                """
                UPDATE raw.games SET
                    start_utc                = $2,
                    start_time_tbd           = $3,
                    double_header            = $4,
                    game_number              = $5,
                    detailed_state           = $6,
                    home_probable_pitcher_id = $7,
                    away_probable_pitcher_id = $8,
                    schedule_seen_at         = NOW()
                 WHERE game_pk = $1
                """,
                g.game_pk,
                g.start_utc,
                g.start_time_tbd,
                g.double_header[:1] or None,
                g.game_number,
                (g.detailed_state or None) and g.detailed_state[:40],
                g.home.probable_pitcher.player_id if g.home.probable_pitcher else None,
                g.away.probable_pitcher.player_id if g.away.probable_pitcher else None,
            )
        except Exception as exc:  # noqa: BLE001 -- never cost the game row its upsert
            log.debug("schedule fields not written for game %s: %s", entry.get("gamePk"), exc)
