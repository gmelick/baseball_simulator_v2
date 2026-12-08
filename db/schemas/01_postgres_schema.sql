-- =============================================================================
-- BASEBALL SIMULATION SYSTEM — PostgreSQL Schema
-- Engine: PostgreSQL 16+
-- Schemas: raw (ingested data), sim (session/operational state)
--
-- Snapshot authoritative only through migration 0013; Alembic
-- (db/migrations/versions/) is the source of truth.
--
-- Tables:
--   raw.venues          raw.teams           raw.players
--   raw.managers        raw.games           raw.game_lineups
--   raw.pitches
--   sim.lineup_state
--
-- Run order matters — FK dependencies are respected top to bottom.
-- =============================================================================

CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
CREATE EXTENSION IF NOT EXISTS "pg_trgm";
CREATE EXTENSION IF NOT EXISTS "btree_gin";

CREATE SCHEMA IF NOT EXISTS raw;
CREATE SCHEMA IF NOT EXISTS sim;

-- =============================================================================
-- RAW.VENUES
-- =============================================================================

CREATE TABLE raw.venues (
    venue_id            INTEGER         NOT NULL,
    season              INTEGER         NOT NULL,
    venue_name          VARCHAR(100)    NOT NULL,
    city                VARCHAR(100)    NOT NULL,
    state               VARCHAR(50),
    surface             VARCHAR(20)     NOT NULL CHECK (surface IN ('Turf','Grass')),
    roof_type           VARCHAR(20)     NOT NULL CHECK (roof_type IN ('Open','Retractable','Dome')),
    elevation_ft        FLOAT         NOT NULL DEFAULT 0,
    lf_dist             FLOAT,
    lf_gap_dist         FLOAT,
    cf_dist             FLOAT,
    rf_gap_dist         FLOAT,
    rf_dist             FLOAT,
    lf_wall_ht          FLOAT,
    lf_gap_wall_ht      FLOAT,
    cf_wall_ht          FLOAT,
    rf_gap_wall_ht      FLOAT,
    rf_wall_ht          FLOAT,
    foul_territory      VARCHAR(10)     CHECK (foul_territory IN ('Small','Medium','Large')),
    capacity            INTEGER,
    coordinates_lat     FLOAT,
    coordinates_lon     FLOAT,
    created_at          TIMESTAMPTZ     NOT NULL DEFAULT NOW(),
    updated_at          TIMESTAMPTZ     NOT NULL DEFAULT NOW(),

    PRIMARY KEY (venue_id, season)
);

COMMENT ON TABLE  raw.venues IS 'All MLB venues including international sites. Must be seeded before any game data.';
COMMENT ON COLUMN raw.venues.elevation_ft IS 'Feet above sea level. Drives pitch movement and batted ball carry adjustments.';
COMMENT ON COLUMN raw.venues.foul_territory IS 'Qualitative size — affects popup out conversion rates in simulation.';

-- =============================================================================
-- RAW.TEAMS
-- =============================================================================

CREATE TABLE raw.teams (
    team_id             INTEGER         NOT NULL,
    season              INTEGER         NOT NULL,
    team_name           VARCHAR(100)    NOT NULL,
    team_abbrev         VARCHAR(5)      NOT NULL,
    league              CHAR(2)         NOT NULL CHECK (league IN ('AL','NL')),
    division            VARCHAR(10)     NOT NULL
                            CHECK (division IN ('AL East','AL Central','AL West',
                                                'NL East','NL Central','NL West')),
    venue_id            INTEGER         NOT NULL,
    created_at          TIMESTAMPTZ     NOT NULL DEFAULT NOW(),
    updated_at          TIMESTAMPTZ     NOT NULL DEFAULT NOW(),

    PRIMARY KEY (team_id, season),
    FOREIGN KEY (venue_id, season) REFERENCES raw.venues (venue_id, season)
);

CREATE INDEX idx_teams_venue     ON raw.teams(venue_id);
CREATE INDEX idx_teams_league    ON raw.teams(league);
CREATE INDEX idx_teams_division  ON raw.teams(division);

-- =============================================================================
-- RAW.PLAYERS
-- =============================================================================

CREATE TABLE raw.players (
    player_id           INTEGER         PRIMARY KEY,
    full_name           VARCHAR(100)    NOT NULL,
    first_name          VARCHAR(50)     NOT NULL,
    last_name           VARCHAR(50)     NOT NULL,
    birth_date          DATE,
    bats                CHAR(1)         NOT NULL CHECK (bats IN ('L','R','S')),
    throws              CHAR(1)         NOT NULL CHECK (throws IN ('L','R','S')),
    primary_position    VARCHAR(5)      NOT NULL,
    height_inches       INTEGER,
    weight_lbs          INTEGER,
    mlb_debut_date      DATE,
    -- SIM-441: `active` was dropped (migration 0017). It was NOT NULL DEFAULT TRUE
    -- with a partial index, never written and never updated — so it read TRUE for
    -- every player ever ingested, the "partial" index covered 100% of rows, and a
    -- SQL-console user filtering `WHERE active = TRUE` silently got retired players.
    created_at          TIMESTAMPTZ     NOT NULL DEFAULT NOW(),
    updated_at          TIMESTAMPTZ     NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_players_last_name      ON raw.players(last_name);
CREATE INDEX idx_players_full_name_trgm ON raw.players USING GIN (full_name gin_trgm_ops);
CREATE INDEX idx_players_position       ON raw.players(primary_position);

COMMENT ON COLUMN raw.players.primary_position IS 'Default position. Actual game position tracked per-game in raw.game_lineups.';

-- =============================================================================
-- RAW.MANAGERS
-- =============================================================================

CREATE TABLE raw.managers (
    manager_id          INTEGER         NOT NULL,
    season              INTEGER         NOT NULL,
    full_name           VARCHAR(100)    NOT NULL,
    team_id             INTEGER         NOT NULL,
    season_start        DATE,
    season_end          DATE,
    created_at          TIMESTAMPTZ     NOT NULL DEFAULT NOW(),
    updated_at          TIMESTAMPTZ     NOT NULL DEFAULT NOW(),
    PRIMARY KEY (manager_id, season),
    FOREIGN KEY (team_id, season) REFERENCES raw.teams(team_id, season)
);

CREATE INDEX idx_managers_team   ON raw.managers(team_id);
CREATE INDEX idx_managers_active ON raw.managers(team_id) WHERE season_end IS NULL;

COMMENT ON COLUMN raw.managers.season_end IS 'NULL = currently active with this team.';

-- =============================================================================
-- RAW.GAMES
-- =============================================================================

CREATE TABLE raw.games (
    game_pk                 INTEGER         PRIMARY KEY,
    season                  INTEGER         NOT NULL,
    game_date               DATE            NOT NULL,
    game_type               VARCHAR(2)      NOT NULL
                                CHECK (game_type IN ('R','P','S','A','D','F','L','W')),
    status                  VARCHAR(20)     NOT NULL
                                CHECK (status IN ('Preview','Warmup','Pre-Game','Live',
                                                  'Final','Postponed','Suspended','Cancelled')),
    -- SIM-086: Nullable.  The live pipeline upserts game rows from the schedule API
    -- before venue assignment is published (international/spring-training games).
    -- Pre-SIM-086 the live pipeline silently dropped these games because venue_id=0
    -- raised an FK violation.  ingest/parks/fill_missing_venues.py fills NULL rows
    -- once the MLB API publishes the venue.
    venue_id                INTEGER,
    home_team_id            INTEGER         NOT NULL,
    away_team_id            INTEGER         NOT NULL,
    home_manager_id         INTEGER,
    away_manager_id         INTEGER,
    home_score_final        INTEGER,
    away_score_final        INTEGER,
    innings_played          INTEGER,
    home_hits               INTEGER,
    away_hits               INTEGER,
    home_errors             INTEGER,
    away_errors             INTEGER,
    inning_scores           JSONB,
    winning_pitcher_id      INTEGER         REFERENCES raw.players(player_id),
    losing_pitcher_id       INTEGER         REFERENCES raw.players(player_id),
    save_pitcher_id         INTEGER         REFERENCES raw.players(player_id),
    attendance              INTEGER,
    weather_temp            INTEGER,
    weather_condition       VARCHAR(50),
    wind_speed              INTEGER,
    wind_direction          VARCHAR(20),
    game_duration_minutes   INTEGER,
    created_at              TIMESTAMPTZ     NOT NULL DEFAULT NOW(),
    updated_at              TIMESTAMPTZ     NOT NULL DEFAULT NOW(),

    FOREIGN KEY (venue_id, season)       REFERENCES raw.venues(venue_id, season),
    FOREIGN KEY (home_team_id, season)   REFERENCES raw.teams(team_id, season),
    FOREIGN KEY (away_team_id, season)   REFERENCES raw.teams(team_id, season)
);

CREATE INDEX idx_games_date         ON raw.games(game_date);
CREATE INDEX idx_games_home_team    ON raw.games(home_team_id);
CREATE INDEX idx_games_away_team    ON raw.games(away_team_id);
CREATE INDEX idx_games_status       ON raw.games(status);
CREATE INDEX idx_games_venue        ON raw.games(venue_id);
CREATE INDEX idx_games_date_status  ON raw.games(game_date, status);
CREATE INDEX idx_games_type         ON raw.games(game_type);

COMMENT ON COLUMN raw.games.inning_scores IS 'JSONB linescore. Keys "home"/"away", each a 0-indexed array (index 0 = inning 1). Extra innings appended.';
COMMENT ON COLUMN raw.games.wind_direction IS '"In"=blowing in from outfield. "Out"=blowing out toward fences.';

-- =============================================================================
-- RAW.GAME_LINEUPS
-- =============================================================================

CREATE TABLE raw.game_lineups (
    id                  BIGSERIAL       PRIMARY KEY,
    game_pk             INTEGER         NOT NULL REFERENCES raw.games(game_pk),
    season              INTEGER         NOT NULL,
    team_id             INTEGER         NOT NULL,
    player_id           INTEGER         NOT NULL REFERENCES raw.players(player_id),
    batting_order       INTEGER         CHECK (batting_order BETWEEN 1 AND 9),
    position_code       VARCHAR(5)      NOT NULL,
    is_starter          BOOLEAN         NOT NULL DEFAULT TRUE,
    sequence            INTEGER         NOT NULL DEFAULT 1,
    entered_inning      INTEGER,
    entered_at_bat      INTEGER,
    pinch_role          VARCHAR(5)      CHECK (pinch_role IN ('PH','PR','DEF')),
    created_at          TIMESTAMPTZ     NOT NULL DEFAULT NOW(),
    updated_at          TIMESTAMPTZ     NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_game_lineup_slot UNIQUE (game_pk, team_id, player_id, sequence),
    FOREIGN KEY (team_id, season) REFERENCES raw.teams(team_id, season)
);

CREATE INDEX idx_game_lineups_game_team ON raw.game_lineups(game_pk, team_id);
CREATE INDEX idx_game_lineups_player    ON raw.game_lineups(player_id);
CREATE INDEX idx_game_lineups_game      ON raw.game_lineups(game_pk);
CREATE INDEX idx_game_lineups_starters  ON raw.game_lineups(game_pk, team_id) WHERE is_starter = TRUE;
CREATE INDEX idx_game_lineups_pinch     ON raw.game_lineups(game_pk) WHERE pinch_role IS NOT NULL;

COMMENT ON COLUMN raw.game_lineups.sequence   IS '1=original entry. Increments each time a slot changes occupant.';
COMMENT ON COLUMN raw.game_lineups.pinch_role IS 'PH=Pinch Hitter, PR=Pinch Runner, DEF=Defensive replacement.';

-- =============================================================================
-- RAW.SPRINT_SPEED
-- =============================================================================

CREATE TABLE raw.sprint_speed (
    player_id           INTEGER     NOT NULL REFERENCES raw.players(player_id),
    season              INTEGER     NOT NULL,
    sprint_speed        FLOAT       NOT NULL,     -- ft/s, Savant's 2-best-run avg
    competitive_runs    INTEGER     NOT NULL,     -- Savant's sample count
    bolts               INTEGER,                  -- runs ≥ 30 ft/s (optional)
    hp_to_1b            FLOAT,                    -- home-to-first avg (optional)
    scraped_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (player_id, season)
);

CREATE INDEX idx_sprint_speed_season ON raw.sprint_speed(season);

-- =============================================================================
-- RAW.SAVANT_* — SIM-528
-- The Baseball Savant leaderboard landing tables. One table per CSV endpoint,
-- loaded by ingest/savant/load_leaderboards.py from the registry in
-- ingest/savant/board_registry.py. Season-level summaries per player: they can
-- only sharpen an actor's similarity score, never add a per-pitch pool column.
--
-- Two tables carry a third key column because one player-season has more than
-- one row. savant_batting_stance.bat_side is Savant's own (it publishes a row
-- per batting side). savant_bat_tracking.split and savant_swing_path.split hold
-- all / vs_l / vs_r — the PITCHER's hand the swings were taken against, which
-- is how a switch hitter's two batting sides are kept apart (owner ruling
-- 2026-09-10).
-- =============================================================================

CREATE TABLE raw.savant_bat_tracking (
    player_id           INTEGER     NOT NULL REFERENCES raw.players(player_id),
    season              INTEGER     NOT NULL,
    split               VARCHAR(8)  NOT NULL,   -- all | vs_l | vs_r (pitcher hand)
    avg_bat_speed       FLOAT,                  -- mph
    swing_length        FLOAT,                  -- feet of bat head travel
    competitive_swings  INTEGER,
    scraped_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (player_id, season, split)
);

CREATE TABLE raw.savant_swing_path (
    player_id               INTEGER     NOT NULL REFERENCES raw.players(player_id),
    season                  INTEGER     NOT NULL,
    split                   VARCHAR(8)  NOT NULL,
    bat_side                VARCHAR(1),
    swing_tilt              FLOAT,               -- degrees; swing-plane incline
    attack_angle            FLOAT,               -- degrees; up/down at contact
    attack_direction        FLOAT,               -- degrees; pull/oppo at contact
    ideal_attack_angle_rate FLOAT,
    intercept_y_vs_plate    FLOAT,               -- inches in front of the plate
    intercept_y_vs_batter   FLOAT,
    competitive_swings      INTEGER,
    scraped_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (player_id, season, split)
);

CREATE TABLE raw.savant_batting_stance (
    player_id               INTEGER     NOT NULL REFERENCES raw.players(player_id),
    season                  INTEGER     NOT NULL,
    bat_side                VARCHAR(1)  NOT NULL,  -- L or R; a switch hitter has both
    foot_sep                FLOAT,                 -- inches between the feet
    stance_angle            FLOAT,                 -- degrees; open (+) or closed (-)
    batter_y_position       FLOAT,                 -- depth in the box
    batter_x_position       FLOAT,                 -- distance off the plate
    intercept_y_vs_plate    FLOAT,
    intercept_y_vs_batter   FLOAT,
    scraped_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (player_id, season, bat_side)
);

CREATE TABLE raw.savant_arm_strength (
    player_id           INTEGER     NOT NULL REFERENCES raw.players(player_id),
    season              INTEGER     NOT NULL,
    total_throws        INTEGER,
    max_arm_strength    FLOAT,      -- mph, best throw
    arm_overall         FLOAT,      -- mph, all positions
    arm_inf             FLOAT,
    arm_of              FLOAT,
    arm_1b              FLOAT,
    arm_2b              FLOAT,
    arm_3b              FLOAT,
    arm_ss              FLOAT,
    arm_lf              FLOAT,
    arm_cf              FLOAT,
    arm_rf              FLOAT,
    scraped_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (player_id, season)
);

CREATE TABLE raw.savant_baserunning (
    player_id                       INTEGER     NOT NULL REFERENCES raw.players(player_id),
    season                          INTEGER     NOT NULL,
    fielder_runs                    FLOAT,      -- total arm run value
    fielder_runs_advances           FLOAT,
    fielder_runs_thrown_out         FLOAT,
    fielder_runs_hold               FLOAT,
    runner_runs                     FLOAT,
    n_opp_xb                        INTEGER,    -- chances to take an extra base
    n_att_xb                        INTEGER,    -- attempts
    rate_att_xb                     FLOAT,      -- attempts / chances
    est_rate_att_generic_fielder    FLOAT,      -- the baseline our data lacks
    est_rate_att_generic_runner     FLOAT,
    n_out                           INTEGER,
    n_safe                          INTEGER,
    scraped_at                      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (player_id, season)
);

CREATE TABLE raw.savant_poptime (
    player_id           INTEGER     NOT NULL REFERENCES raw.players(player_id),
    season              INTEGER     NOT NULL,
    arm_strength        FLOAT,      -- mph on steal attempts
    exchange_time       FLOAT,      -- seconds, glove to release
    pop_time_2b         FLOAT,      -- seconds, release to the bag
    pop_time_2b_count   INTEGER,
    pop_time_3b         FLOAT,
    scraped_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (player_id, season)
);

CREATE TABLE raw.savant_catcher_throwing (
    player_id           INTEGER     NOT NULL REFERENCES raw.players(player_id),
    season              INTEGER     NOT NULL,
    arm_strength        FLOAT,
    pop_time            FLOAT,
    exchange_time       FLOAT,
    est_cs_pct          FLOAT,
    cs_aa_per_throw     FLOAT,
    sb_attempts         INTEGER,
    n_cs                INTEGER,
    scraped_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (player_id, season)
);

CREATE TABLE raw.savant_first_base_receiving (
    player_id           INTEGER     NOT NULL REFERENCES raw.players(player_id),
    season              INTEGER     NOT NULL,
    height_in_inches    INTEGER,
    n_plays             INTEGER,
    n_outs              INTEGER,
    total_oaa           FLOAT,
    n_scoop             INTEGER,
    outs_scoop          INTEGER,
    oaa_scoop           FLOAT,
    scraped_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (player_id, season)
);

-- SIM-531 (Alembic 0026): the two running-game boards, pulled at n=1 (every
-- player with one chance; owner ruling 2026-09-16). One shape, two sides: the
-- runner's lead off the bag and his jump on the delivery (raw.savant_basestealing
-- -> derived.baserunner_steal_metrics), and the lead and the jump the pitcher
-- allows (raw.savant_pitcher_running_game -> derived.pitcher_steal_metrics).
-- n_init is the number of pitches on which a steal was possible — the count the
-- lead was measured over. The *_sbx leads (attempted pitches only) are stored,
-- not read: they repeat year to year at 0.29-0.32.
CREATE TABLE raw.savant_basestealing (
    player_id                   INTEGER     NOT NULL REFERENCES raw.players(player_id),
    season                      INTEGER     NOT NULL,
    n_init                      INTEGER,    -- pitches on which the runner could have gone
    rate_sbx                    FLOAT,      -- (n_sb + n_cs) / n_init
    n_sb                        INTEGER,
    n_cs                        INTEGER,
    n_pk                        INTEGER,    -- picked off
    n_bk                        INTEGER,    -- balks drawn
    runs_stolen_on_running_act  FLOAT,      -- the runner's run value
    r_primary_lead              FLOAT,      -- feet, before the pitch
    r_secondary_lead            FLOAT,      -- feet, after the pitcher's first move
    r_sec_minus_prim_lead       FLOAT,      -- feet, the jump
    r_primary_lead_sbx          FLOAT,
    r_secondary_lead_sbx        FLOAT,
    r_sec_minus_prim_lead_sbx   FLOAT,
    scraped_at                  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (player_id, season)
);

CREATE TABLE raw.savant_pitcher_running_game (
    player_id                       INTEGER     NOT NULL REFERENCES raw.players(player_id),
    season                          INTEGER     NOT NULL,
    n_init                          INTEGER,    -- pitches with a runner who could go
    rate_sbx                        FLOAT,
    n_sb                            INTEGER,
    n_cs                            INTEGER,
    n_pk                            INTEGER,
    n_bk                            INTEGER,
    runs_prevented_on_running_attr  FLOAT,      -- the pitcher's run value
    n_pitcher_cs_aa                 FLOAT,      -- caught stealings above average
    r_primary_lead                  FLOAT,      -- feet, the lead he allows
    r_secondary_lead                FLOAT,
    r_sec_minus_prim_lead           FLOAT,      -- feet, the jump he gives up
    r_primary_lead_sbx              FLOAT,
    r_secondary_lead_sbx            FLOAT,
    r_sec_minus_prim_lead_sbx       FLOAT,
    scraped_at                      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (player_id, season)
);

-- SIM-532 (Alembic 0027): two fielding boards, pulled at min=0 (every fielder
-- with one chance). Outs Above Average is pulled once per position (pos=3..9):
-- the figure is the fielder's AT that position, so the key carries the position
-- PULLED, written from the query; primary_position is the board's own label.
-- Every measurement is a whole number of outs. oaa_vs_rhh / oaa_vs_lhh are the
-- split by the batter's hand — stored for the record, read by nothing: the gap
-- repeats year to year at 0.04-0.14 for outfielders and, within a position,
-- only at shortstop. Feeds derived.fielder_season_metrics.savant_oaa (per 100
-- of our chances in both range groups of the fielder model).
CREATE TABLE raw.savant_outs_above_average (
    player_id                  INTEGER     NOT NULL REFERENCES raw.players(player_id),
    season                     INTEGER     NOT NULL,
    position                   VARCHAR(2)  NOT NULL,   -- the position PULLED (1B..RF)
    primary_position           VARCHAR(2),             -- the board's own label for the player
    fielding_runs_prevented    INTEGER,
    outs_above_average         INTEGER,                -- at this position
    oaa_in_front               INTEGER,
    oaa_toward_3b_line         INTEGER,
    oaa_toward_1b_line         INTEGER,
    oaa_behind                 INTEGER,
    oaa_vs_rhh                 INTEGER,                -- the hand split: stored, read by nothing
    oaa_vs_lhh                 INTEGER,
    scraped_at                 TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (player_id, season, position)
);

-- Outfield Jump is per player (an outfielder's jump is the same at any outfield
-- spot). The four *_ft columns are feet against the league average in the first
-- three seconds after contact. Feeds the jump_* columns of
-- derived.fielder_season_metrics (outfield rows only); n_plays is the jump
-- features' own confidence basis.
CREATE TABLE raw.savant_outfield_jump (
    player_id                  INTEGER     NOT NULL REFERENCES raw.players(player_id),
    season                     INTEGER     NOT NULL,
    n_plays                    INTEGER,                -- the plays Savant scored
    n_outs                     INTEGER,
    outs_above_average         INTEGER,                -- on those plays
    reaction_ft                FLOAT,                  -- the first 1.5 s
    burst_ft                   FLOAT,                  -- the next 1.5 s
    route_ft                   FLOAT,                  -- the direction taken
    jump_ft                    FLOAT,                  -- the total (Savant's "jump")
    feet_covered               FLOAT,                  -- feet in the first 3 s, unadjusted
    scraped_at                 TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (player_id, season)
);

CREATE INDEX idx_savant_bat_tracking_season         ON raw.savant_bat_tracking(season);
CREATE INDEX idx_savant_swing_path_season           ON raw.savant_swing_path(season);
CREATE INDEX idx_savant_batting_stance_season       ON raw.savant_batting_stance(season);
CREATE INDEX idx_savant_arm_strength_season         ON raw.savant_arm_strength(season);
CREATE INDEX idx_savant_baserunning_season          ON raw.savant_baserunning(season);
CREATE INDEX idx_savant_poptime_season              ON raw.savant_poptime(season);
CREATE INDEX idx_savant_catcher_throwing_season     ON raw.savant_catcher_throwing(season);
CREATE INDEX idx_savant_first_base_receiving_season ON raw.savant_first_base_receiving(season);
CREATE INDEX idx_savant_basestealing_season         ON raw.savant_basestealing(season);
CREATE INDEX idx_savant_pitcher_running_game_season ON raw.savant_pitcher_running_game(season);
CREATE INDEX idx_savant_outs_above_average_season   ON raw.savant_outs_above_average(season);
CREATE INDEX idx_savant_outfield_jump_season        ON raw.savant_outfield_jump(season);

-- =============================================================================
-- RAW.PITCHES
-- Direct 1:1 ingestion target for Statcast data. Never modified after write.
-- ~700K rows/season. pitch_type stored for reference only — similarity engine
-- uses GMM components in derived schema.
-- =============================================================================

CREATE TABLE raw.pitches (

    -- Natural key
    game_pk                     INTEGER     NOT NULL REFERENCES raw.games(game_pk),
    at_bat_number               INTEGER     NOT NULL,
    pitch_number                INTEGER     NOT NULL,

    -- Game context (denormalized for query convenience)
    game_date                   DATE        NOT NULL,
    season                      INTEGER     NOT NULL,
    venue_id                    INTEGER     NOT NULL,
    venue                       VARCHAR(100),
    home_id                     INTEGER     NOT NULL,
    home_team                   VARCHAR(10),
    away_id                     INTEGER     NOT NULL,
    away_team                   VARCHAR(10),
    -- SIM-441: nullable (migration 0017), matching raw.games. The loader no
    -- longer fabricates a manager when a coaches roster carries no
    -- NTRM/MNGR/COAB job code; NOT NULL here turned "we could not identify the
    -- manager" into a NotNullViolation that rolled back the whole game's pitch
    -- insert. Losing a full game of pitch-by-pitch data over two denormalised
    -- convenience columns is the worse outcome. The composite FKs below are
    -- unaffected — Postgres does not enforce an FK when part of the key is NULL.
    home_manager_id             INTEGER,
    home_manager_name           VARCHAR(100),
    away_manager_id             INTEGER,
    away_manager_name           VARCHAR(100),

    -- Inning state
    inning                      SMALLINT    NOT NULL CHECK (inning BETWEEN 1 AND 30),
    inning_topbot               VARCHAR(6)  NOT NULL CHECK (inning_topbot IN ('Top','Bot')),

    -- Pitcher
    pitcher                     INTEGER     NOT NULL REFERENCES raw.players(player_id),
    p_throws                    CHAR(1)     NOT NULL CHECK (p_throws IN ('L','R')),

    -- Batter
    --
    -- SIM-440 — CANONICAL DEFINITION of the two handedness columns. Read this
    -- before using either. Several places in this repo documented them the
    -- WRONG WAY ROUND for years; the statement below is measured, not assumed
    -- (docs/data_quality/2026-05-20-bat-side-coverage.md, live DB, 2017-2025).
    --
    --   stand    = the side the batter ACTUALLY BATTED FROM in this plate
    --              appearance. Parsed from the feed/live in-game context
    --              (playEvents[].offense.batter.batSide.code), which MLB has
    --              already resolved against the pitcher for switch hitters.
    --              MEASURED: 'S' on 0 rows in every season. Use THIS whenever
    --              you need "which side did he swing from" — spray-angle sign,
    --              platoon splits, pool pre-filter keys, tile keys.
    --
    --   bat_hand = the batter's ROSTER-DECLARED side, from /api/v1/people/{id}
    --              batSide.code. Constant for a player across his whole career,
    --              and 'S' for every switch hitter. MEASURED: 'S' on 10.4-13.3%
    --              of rows in EVERY season. It is NOT per-PA and NOT resolved.
    --
    -- The CHECK below still allows 'S' on `stand` only because the constraint
    -- predates the measurement; nothing has ever written it.
    batter                      INTEGER     NOT NULL REFERENCES raw.players(player_id),
    stand                       CHAR(1)     NOT NULL CHECK (stand    IN ('L','R','S')),
    bat_hand                    CHAR(1)     NOT NULL CHECK (bat_hand IN ('L','R','S')),

    -- Score state (pre-pitch)
    home_score                  SMALLINT    NOT NULL DEFAULT 0,
    away_score                  SMALLINT    NOT NULL DEFAULT 0,
    bat_score                   SMALLINT    NOT NULL DEFAULT 0,
    fld_score                   SMALLINT    NOT NULL DEFAULT 0,

    -- Count (pre-pitch)
    balls                       SMALLINT    NOT NULL CHECK (balls   BETWEEN 0 AND 3),
    strikes                     SMALLINT    NOT NULL CHECK (strikes BETWEEN 0 AND 2),
    outs                        SMALLINT    NOT NULL CHECK (outs    BETWEEN 0 AND 2),

    -- Pitch result
    type                        CHAR(2),
    description                 VARCHAR(100),
    pitch_type                  VARCHAR(5),
    pitch_name                  VARCHAR(50),
    events                      VARCHAR(50),

    -- Strike zone
    sz_top                      FLOAT,
    sz_bot                      FLOAT,

    -- Physics
    release_speed               FLOAT,
    end_speed                   FLOAT,
    release_pos_x               FLOAT,
    release_pos_y               FLOAT,
    release_pos_z               FLOAT,
    vx0                         FLOAT,
    vy0                         FLOAT,
    vz0                         FLOAT,
    ax                          FLOAT,
    ay                          FLOAT,
    az                          FLOAT,

    -- Movement
    pfx_x                       FLOAT,
    pfx_z                       FLOAT,
    plate_x                     FLOAT,
    plate_z                     FLOAT,
    x                           FLOAT,
    y                           FLOAT,
    release_spin_rate           INTEGER,
    spin_axis                   INTEGER     CHECK (spin_axis IS NULL OR spin_axis BETWEEN 0 AND 360),
    break_angle                 FLOAT,
    break_length                FLOAT,
    break_y                     FLOAT,
    break_vertical              FLOAT,
    break_vertical_induced      FLOAT,
    break_horizontal            FLOAT,
    zone                        SMALLINT    CHECK (zone IS NULL OR zone BETWEEN 1 AND 14),
    release_extension           FLOAT,

    -- Batted ball
    launch_speed                FLOAT       CHECK (launch_speed IS NULL OR launch_speed BETWEEN 0 AND 130),
    launch_angle                FLOAT       CHECK (launch_angle IS NULL OR launch_angle BETWEEN -90 AND 90),
    hit_distance_sc             FLOAT,
    hc_x                        FLOAT,
    hc_y                        FLOAT,
    spray_angle                 FLOAT,
    bb_type                     VARCHAR(20),
    hit_location                FLOAT,
    des                         TEXT,

    -- Baserunners pre-pitch
    on_1b                       INTEGER,
    on_2b                       INTEGER,
    on_3b                       INTEGER,

    -- Baserunners post-pitch
    post_on_1b                  INTEGER,
    post_on_2b                  INTEGER,
    post_on_3b                  INTEGER,

    -- Fielders
    fielder_2                   INTEGER     NOT NULL REFERENCES raw.players(player_id),
    fielder_3                   INTEGER     NOT NULL REFERENCES raw.players(player_id),
    fielder_4                   INTEGER     NOT NULL REFERENCES raw.players(player_id),
    fielder_5                   INTEGER     NOT NULL REFERENCES raw.players(player_id),
    fielder_6                   INTEGER     NOT NULL REFERENCES raw.players(player_id),
    fielder_7                   INTEGER     NOT NULL REFERENCES raw.players(player_id),
    fielder_8                   INTEGER     NOT NULL REFERENCES raw.players(player_id),
    fielder_9                   INTEGER     NOT NULL REFERENCES raw.players(player_id),

    -- Outcome counts
    runs_on_pitch               SMALLINT    NOT NULL DEFAULT 0,
    outs_on_pitch               SMALLINT    NOT NULL DEFAULT 0,
    rbis_on_pitch               SMALLINT    NOT NULL DEFAULT 0,
    earned_runs_on_pitch        SMALLINT    NOT NULL DEFAULT 0,

    -- Runner scoring flags
    runner_1b_scored            BOOLEAN     NOT NULL DEFAULT FALSE,
    runner_2b_scored            BOOLEAN     NOT NULL DEFAULT FALSE,
    runner_3b_scored            BOOLEAN     NOT NULL DEFAULT FALSE,

    -- Runner out advancing (thrown out attempting extra base, NOT stolen bases)
    -- Parsed from play description during ETL.  Required to split
    -- baserunner attempt rate vs success rate in derived metrics.
    runner_1b_out_advancing     BOOLEAN     NOT NULL DEFAULT FALSE,
    runner_2b_out_advancing     BOOLEAN     NOT NULL DEFAULT FALSE,
    runner_3b_out_advancing     BOOLEAN     NOT NULL DEFAULT FALSE,

    -- Stolen base
    sb_attempt_2b               BOOLEAN     NOT NULL DEFAULT FALSE,
    sb_attempt_3b               BOOLEAN     NOT NULL DEFAULT FALSE,
    sb_attempt_home             BOOLEAN     NOT NULL DEFAULT FALSE,
    sb_success_2b               BOOLEAN     NOT NULL DEFAULT FALSE,
    sb_success_3b               BOOLEAN     NOT NULL DEFAULT FALSE,
    sb_success_home             BOOLEAN     NOT NULL DEFAULT FALSE,

    -- Substitution flags
    passed_ball_wild_pitch      BOOLEAN     NOT NULL DEFAULT FALSE,
    pinch_hitter                BOOLEAN     NOT NULL DEFAULT FALSE,
    pinch_runner                BOOLEAN     NOT NULL DEFAULT FALSE,
    pitcher_sub                 BOOLEAN     NOT NULL DEFAULT FALSE,
    defensive_sub               BOOLEAN     NOT NULL DEFAULT FALSE,

    -- Fielding detail
    fielded_by                  INTEGER,
    fielding_error              INTEGER,
    dropped_ball                INTEGER,
    of_assist                   INTEGER,
    field_assist_1              INTEGER,
    field_assist_2              INTEGER,
    field_assist_3              INTEGER,
    field_assist_4              INTEGER,
    field_assist_5              INTEGER,
    field_putout_1              INTEGER,
    field_putout_2              INTEGER,
    field_putout_3              INTEGER,
    throwing_error_1            INTEGER,
    throwing_error_2            INTEGER,
    -- SIM-441: TRUE when a pitch recorded MORE fielding credits than the slots
    -- above can hold, so at least one was dropped. Practically only reachable on
    -- a multi-runner rundown. Modelling the 6th+ assist is not worth a column
    -- each, but the overflow must be visible rather than silent so a consumer can
    -- exclude or measure those plays instead of under-counting assists.
    field_assist_6_plus         BOOLEAN     NOT NULL DEFAULT FALSE,

    -- Quality flag (auto-set by trigger)
    data_quality_flag           BOOLEAN     NOT NULL DEFAULT FALSE,
    created_at                  TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    PRIMARY KEY (game_pk, at_bat_number, pitch_number),

    FOREIGN KEY (venue_id, season)          REFERENCES raw.venues(venue_id, season),
    FOREIGN KEY (home_id, season)           REFERENCES raw.teams(team_id, season),
    FOREIGN KEY (away_id, season)           REFERENCES raw.teams(team_id, season),
    FOREIGN KEY (home_manager_id, season)   REFERENCES raw.managers(manager_id, season),
    FOREIGN KEY (away_manager_id, season)   REFERENCES raw.managers(manager_id, season),

    CONSTRAINT chk_pitches_sb_logic CHECK (
        (NOT sb_success_2b   OR sb_attempt_2b)   AND
        (NOT sb_success_3b   OR sb_attempt_3b)   AND
        (NOT sb_success_home OR sb_attempt_home)
    )
);

CREATE INDEX idx_pitches_pitcher        ON raw.pitches(pitcher);
CREATE INDEX idx_pitches_batter         ON raw.pitches(batter);
CREATE INDEX idx_pitches_game_date      ON raw.pitches(game_date);
CREATE INDEX idx_pitches_venue          ON raw.pitches(venue_id);
-- SIM-088: idx_pitches_pitch_type intentionally absent.
-- pitch_type is stored for reference/audit only — the similarity engine uses
-- GMM components in derived.pitcher_season_metrics, not the Statcast string.
-- No hot path filters by pitch_type, so a single-column index added ~15 MB of
-- write overhead per season for zero query benefit.  Re-add CONCURRENTLY for
-- ad-hoc debugging if ever needed; (pitcher, pitch_type) compound stays.
CREATE INDEX idx_pitches_events         ON raw.pitches(events) WHERE events IS NOT NULL;
CREATE INDEX idx_pitches_pitcher_season ON raw.pitches(pitcher, game_date);
-- SIM-089: Composite partial index for the player-profile computor's hot path
-- (one query per pitcher/season filtered by data_quality_flag).  Without this,
-- the planner picks idx_pitches_pitcher_season above and applies the
-- data_quality_flag filter post-scan, which scans every pitch for the pitcher
-- across all seasons.  With this index a 3,000-pitch pitcher's season fetch is
-- < 50 ms.
CREATE INDEX idx_pitches_pitcher_season_clean
    ON raw.pitches(pitcher, season)
    WHERE data_quality_flag = FALSE;
CREATE INDEX idx_pitches_batter_season  ON raw.pitches(batter, game_date);
CREATE INDEX idx_pitches_pitcher_type   ON raw.pitches(pitcher, pitch_type);
CREATE INDEX idx_pitches_sb_attempts    ON raw.pitches(pitcher, fielder_2)
                                            WHERE sb_attempt_2b OR sb_attempt_3b OR sb_attempt_home;
CREATE INDEX idx_pitches_subs           ON raw.pitches(game_pk)
                                            WHERE pitcher_sub OR pinch_hitter OR pinch_runner OR defensive_sub;
CREATE INDEX idx_pitches_batted_balls   ON raw.pitches(batter, pitcher, game_date) WHERE type = 'X';
CREATE INDEX idx_pitches_quality_clean  ON raw.pitches(game_date) WHERE data_quality_flag = FALSE;
CREATE INDEX idx_pitches_count_state    ON raw.pitches(balls, strikes, outs);
-- SIM-085: Composite situation index for the situation-to-situation engine (SIM-070).
-- Partial — flagged rows are excluded from the simulation pool anyway.
-- Without this index, situation similarity queries fall back to a sequential scan
-- over ~700K rows per season.
CREATE INDEX idx_pitches_situation
    ON raw.pitches(inning, outs, balls, strikes, on_1b, on_2b, on_3b)
    WHERE data_quality_flag = FALSE;

COMMENT ON TABLE  raw.pitches IS 'Direct Statcast ingestion target. Never modified after write. ~700K rows/season.';
COMMENT ON COLUMN raw.pitches.pitch_type IS 'Statcast classification stored for reference/audit only. Similarity engine uses GMM components in derived.pitcher_season_metrics.';
COMMENT ON COLUMN raw.pitches.data_quality_flag IS 'Auto-set by insert trigger. Flagged rows excluded from sim pool but retained for audit.';



-- =============================================================================
-- SIM.LINEUP_STATE
-- =============================================================================

CREATE TABLE sim.lineup_state (
    session_id              UUID        PRIMARY KEY DEFAULT uuid_generate_v4(),
    game_pk                 INTEGER,
    is_live_game            BOOLEAN     NOT NULL DEFAULT FALSE,

    -- Required JSON keys: inning, half, outs, balls, strikes,
    --   home_score, away_score, batting_team_id, fielding_team_id,
    --   on_1b, on_2b, on_3b, current_batter_id, current_pitcher_id,
    --   home_lineup, away_lineup, home_bullpen, away_bullpen,
    --   home_bench, away_bench, play_history
    game_state              JSONB       NOT NULL,

    selected_at_bat         INTEGER,
    selected_pitch          INTEGER,

    -- Keys: type (PH|PR|SP|DEF), out_player_id, in_player_id, position, rationale
    pending_substitution    JSONB,

    -- Keys: home_avg_score, away_avg_score, home_win_pct, away_win_pct,
    --   per_player_stats, per_pitcher_stats
    simulation_results      JSONB,
    iterations_run          INTEGER     NOT NULL DEFAULT 0,

    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    expires_at              TIMESTAMPTZ NOT NULL DEFAULT (NOW() + INTERVAL '24 hours')
);

CREATE INDEX idx_lineup_state_game_pk        ON sim.lineup_state(game_pk) WHERE game_pk IS NOT NULL;
CREATE INDEX idx_lineup_state_live           ON sim.lineup_state(is_live_game, updated_at) WHERE is_live_game = TRUE;
CREATE INDEX idx_lineup_state_expires        ON sim.lineup_state(expires_at);
CREATE INDEX idx_lineup_state_game_state_gin ON sim.lineup_state USING GIN(game_state);

-- SIM-082: Unique partial index required for ON CONFLICT (game_pk) WHERE is_live_game=TRUE
-- in _upsert_lineup_state().  Without this index PostgreSQL raises a constraint error and
-- live game state is never persisted.
CREATE UNIQUE INDEX idx_lineup_state_live_game
    ON sim.lineup_state(game_pk)
    WHERE is_live_game = TRUE;

COMMENT ON TABLE  sim.lineup_state IS 'Ephemeral simulation sessions. Expire after 24h unless is_live_game=TRUE.';
COMMENT ON COLUMN sim.lineup_state.selected_at_bat IS 'Set when user clicks historical play. NULL = current/live state.';
COMMENT ON COLUMN sim.lineup_state.pending_substitution IS 'Managerial move staged for what-if simulation. Not committed to game_state until confirmed.';

-- =============================================================================
-- RAW.ETL_DATA_FRESHNESS
-- SIM-083: Moved from FRESHNESS_TABLE_DDL string constant in etl_historical_loader.py.
-- Tracks the last loaded game per pitcher/batter so stale player profiles can
-- be detected without scanning all of raw.pitches.
-- =============================================================================

CREATE TABLE IF NOT EXISTS raw.etl_data_freshness (
    entity_type  VARCHAR(10)  NOT NULL,   -- 'pitcher' or 'batter'
    entity_id    INTEGER      NOT NULL,
    last_game_pk INTEGER      NOT NULL,
    last_date    DATE         NOT NULL,
    updated_at   TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    PRIMARY KEY  (entity_type, entity_id)
);

COMMENT ON TABLE raw.etl_data_freshness IS
    'Tracks last loaded game per pitcher/batter. Used to detect stale profiles.';

-- =============================================================================
-- RAW.GAME_ODDS
-- SIM-083: Moved from GAME_ODDS_DDL string constant in live_ingestion_pipeline.py.
-- Odds snapshots per game.  See SIM-133 for the CLV-enabling column extensions
-- (book, line_type, market_type, is_sharp_book) applied as migration 0003.
-- =============================================================================

CREATE TABLE IF NOT EXISTS raw.game_odds (
    id              BIGSERIAL       PRIMARY KEY,
    game_pk         INTEGER         NOT NULL REFERENCES raw.games(game_pk),
    fetched_at      TIMESTAMPTZ     NOT NULL DEFAULT NOW(),
    source          VARCHAR(50)     NOT NULL DEFAULT 'consensus',
    is_mock         BOOLEAN         NOT NULL DEFAULT TRUE,

    -- Moneyline (American odds: negative = favourite)
    home_ml         INTEGER,        -- e.g. -150
    away_ml         INTEGER,        -- e.g. +130
    -- SIM-421 (migration 0024): the tie price of a three-way segment
    -- moneyline (f1_moneyline, f5_moneyline). NULL on every two-way market.
    draw_ml         INTEGER,

    -- Run line / spread
    home_spread     FLOAT,          -- e.g. -1.5
    home_spread_ml  INTEGER,        -- e.g. -110
    away_spread     FLOAT,          -- e.g. +1.5
    away_spread_ml  INTEGER,        -- e.g. -110

    -- Total (over/under)
    total_line      FLOAT,          -- e.g.  8.5
    over_ml         INTEGER,        -- e.g. -110
    under_ml        INTEGER,        -- e.g. -110

    -- SIM-133: CLV columns (added via migration 0003)
    book            VARCHAR(50)     NOT NULL DEFAULT 'consensus',
    line_type       VARCHAR(20)     NOT NULL DEFAULT 'current'
                        CHECK (line_type IN ('opening','current','closing','bet_placement')),
    -- SIM-421 (migration 0024, owner ruling 2026-09-12): every market the
    -- book posts on a game, in one row layout. The vocabulary's one source is
    -- pipeline/odds_provider.py GAME_MARKET_TYPES; a unit test keeps this
    -- list in step. A team total names the side whose runs the line counts;
    -- first_inning_run stores Yes / No as over / under at 0.5.
    market_type     VARCHAR(20)     NOT NULL DEFAULT 'moneyline'
                        CHECK (market_type IN (
                            'moneyline', 'runline', 'total',
                            'f1_moneyline', 'f5_moneyline',
                            'f1_total', 'f5_total',
                            'f1_runline', 'f5_runline',
                            'team_total_home', 'team_total_away',
                            'f5_team_total_home', 'f5_team_total_away',
                            'first_to_score', 'first_inning_run'
                        )),
    is_sharp_book   BOOLEAN         NOT NULL DEFAULT FALSE,
    -- SIM-092: SHA-256 of the concatenated odds payload.  Application code
    -- (_persist_odds) computes this and uses
    --   ON CONFLICT (game_pk, source, odds_hash) DO NOTHING
    -- so identical successive snapshots are no-ops.  SIM-157 (migration 0012)
    -- backfilled the pre-SIM-092 NULL hashes and made the column NOT NULL
    -- (no default: every writer must send the hash). SIM-555: this file showed
    -- the column nullable until 2026-09-28; the live table has been NOT NULL
    -- since 0012.
    odds_hash       VARCHAR(64)     NOT NULL,
    -- SIM-555 (migration 0028): the vendor's stamp on the row's line (the
    -- opener's 'created' on an opening row, the newest 'updated' of the row's
    -- sides otherwise). Not in odds_hash. NULL on the pre-SIM-555 rows.
    book_line_at    TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS idx_game_odds_game_pk
    ON raw.game_odds(game_pk, fetched_at DESC);

CREATE INDEX IF NOT EXISTS idx_game_odds_line_type
    ON raw.game_odds(game_pk, line_type);

-- SIM-092: Partial unique index on hashed payload — only enforced on rows
-- with a non-NULL hash so legacy NULL-hash rows do not violate it.
CREATE UNIQUE INDEX IF NOT EXISTS idx_game_odds_dedup
    ON raw.game_odds(game_pk, source, odds_hash)
    WHERE odds_hash IS NOT NULL;

-- SIM-157 (migration 0012): the full unique index on the same columns, added
-- when the column became NOT NULL. The live table carries both indexes.
CREATE UNIQUE INDEX IF NOT EXISTS idx_game_odds_dedup_full
    ON raw.game_odds(game_pk, source, odds_hash);

-- SIM-555 (migration 0028): one row per book; the graded-row and best-price reads.
CREATE INDEX IF NOT EXISTS idx_game_odds_market_book
    ON raw.game_odds(game_pk, market_type, line_type, book);

COMMENT ON TABLE raw.game_odds IS
    'Odds snapshots per game. source=mock until Phase 7 real provider integration.';
COMMENT ON COLUMN raw.game_odds.line_type IS
    'opening=first line posted; current=live snapshot; closing=final line before first_pitch; bet_placement=line at time a bet was placed.';
COMMENT ON COLUMN raw.game_odds.is_sharp_book IS
    'TRUE for sharp/respected books (Pinnacle, Circa) whose closing lines are used as CLV reference.';

-- =============================================================================
-- RAW.PROP_ODDS
-- Player prop odds snapshots.  Parallel to raw.game_odds.
-- line_type='opening' captured by nightly job (SIM-138) when starter announced.
--
-- SIM-134: prop_type renamed to prop_stat with CHECK constraint.
--          Betting Analyst (Agent 8) confirmed 7-value scope — see CHANGES.md.
--          Migration 0004 applies these changes to live databases.
-- SIM-421: migration 0022 widens the CHECK to 15 markets (see the column).
-- =============================================================================

CREATE TABLE IF NOT EXISTS raw.prop_odds (
    id              BIGSERIAL       PRIMARY KEY,
    game_pk         INTEGER         NOT NULL REFERENCES raw.games(game_pk),
    player_id       INTEGER         NOT NULL REFERENCES raw.players(player_id),
    fetched_at      TIMESTAMPTZ     NOT NULL DEFAULT NOW(),
    source          VARCHAR(50)     NOT NULL DEFAULT 'consensus',
    is_mock         BOOLEAN         NOT NULL DEFAULT TRUE,
    -- SIM-134: renamed from prop_type; CHECK constraint enforces known markets.
    -- 7 values confirmed by Betting Analyst (Agent 8); SIM-421 (migration 0022)
    -- adds the eight markets BettingPros already posts: singles, doubles,
    -- triples, runs, stolen bases, hits+runs+RBI (batter), outs recorded and
    -- hits allowed (pitcher). The vocabulary's one source is
    -- pipeline/odds_provider.py PROP_STATS; a unit test keeps this list in step.
    prop_stat       VARCHAR(30)     NOT NULL
                        CHECK (prop_stat IN (
                            'strikeouts',
                            'hits',
                            'home_runs',
                            'earned_runs',
                            'walks',
                            'total_bases',
                            'rbis',
                            'singles',
                            'doubles',
                            'triples',
                            'runs',
                            'stolen_bases',
                            'hits_runs_rbis',
                            'outs_recorded',
                            'hits_allowed'
                        )),
    line            FLOAT           NOT NULL,
    over_ml         INTEGER,
    under_ml        INTEGER,
    book            VARCHAR(50)     NOT NULL DEFAULT 'consensus',
    line_type       VARCHAR(20)     NOT NULL DEFAULT 'current'
                        CHECK (line_type IN ('opening','current','closing','bet_placement')),
    is_sharp_book   BOOLEAN         NOT NULL DEFAULT FALSE,
    -- SIM-340: SHA-256 fingerprint of the prop payload for write-time dedup.
    -- Applied via Alembic migration 0013. Unlike raw.game_odds.odds_hash, the
    -- live column stays NULLABLE (no migration made it NOT NULL); the writers
    -- always send it.
    odds_hash       VARCHAR(64),
    -- SIM-555 (migration 0028): the vendor's stamp on the row's line. Not in odds_hash.
    book_line_at    TIMESTAMPTZ
);

-- SIM-134: compound index supports per-player-per-prop time-series queries
-- and efficient CLV lookups (opening vs. closing for same game/player/stat).
-- Replaces the weaker (game_pk, player_id)-only index from migration 0003.
CREATE INDEX IF NOT EXISTS idx_prop_odds_game_player
    ON raw.prop_odds(game_pk, player_id, prop_stat, fetched_at DESC);
CREATE INDEX IF NOT EXISTS idx_prop_odds_line_type
    ON raw.prop_odds(game_pk, line_type);
-- SIM-340: write-time dedup index (partial; legacy NULL-hash rows tolerated).
-- Applied via Alembic migration 0013. Mirrors idx_game_odds_dedup (SIM-092).
CREATE UNIQUE INDEX IF NOT EXISTS idx_prop_odds_dedup
    ON raw.prop_odds(game_pk, player_id, source, odds_hash)
    WHERE odds_hash IS NOT NULL;
-- SIM-555 (migration 0028): one row per book; the graded-row and best-price reads.
CREATE INDEX IF NOT EXISTS idx_prop_odds_market_book
    ON raw.prop_odds(game_pk, player_id, prop_stat, line_type, book);

COMMENT ON TABLE raw.prop_odds IS
    'Player prop odds snapshots. Opening lines captured nightly when starter is announced (SIM-138). prop_stat CHECK constraint enforces the 15 known markets (SIM-134 + SIM-421).';

-- =============================================================================
-- RAW.GAME_ODDS_ARCHIVE / RAW.PROP_ODDS_ARCHIVE
-- SIM-555 (migration 0028): the retired 'consensus' odds rows. Copies of the
-- two odds tables' columns and defaults; the id default is dropped so an
-- archive never draws from the live table's sequence. Filled season by season
-- by scripts/probes/retire_consensus_odds.py once the census passes.
-- =============================================================================

CREATE TABLE IF NOT EXISTS raw.game_odds_archive (LIKE raw.game_odds INCLUDING DEFAULTS);
ALTER TABLE raw.game_odds_archive ALTER COLUMN id DROP DEFAULT;
CREATE TABLE IF NOT EXISTS raw.prop_odds_archive (LIKE raw.prop_odds INCLUDING DEFAULTS);
ALTER TABLE raw.prop_odds_archive ALTER COLUMN id DROP DEFAULT;

-- =============================================================================
-- RAW.GAME_PLAYER_STATS
-- The official per-player box score (SIM-545): one row per (game_pk, player_id)
-- for every player who APPEARED, copied from the MLB Stats API box score
-- (/api/v1/game/{game_pk}/boxscore; the live feed's liveData.boxscore has the
-- same shape). This is the ground truth that grades a player prop the way a
-- sportsbook does. A player who did not play has no row (the book voids his
-- bet). player_id carries NO foreign key to raw.players on purpose: a box score
-- can list a player the pitch sweep never wrote, and a missing ground-truth row
-- must never come from a foreign-key failure. Migration 0023 applies this.
-- =============================================================================

CREATE TABLE IF NOT EXISTS raw.game_player_stats (
    game_pk          INTEGER     NOT NULL REFERENCES raw.games(game_pk),
    player_id        INTEGER     NOT NULL,
    team_id          INTEGER     NOT NULL,
    side             VARCHAR(4)  NOT NULL CHECK (side IN ('home', 'away')),
    season           SMALLINT    NOT NULL,
    game_date        DATE        NOT NULL,
    batting_order    SMALLINT,
    position_code    VARCHAR(5),
    played_bat       BOOLEAN     NOT NULL DEFAULT FALSE,
    played_pitch     BOOLEAN     NOT NULL DEFAULT FALSE,
    -- batting line (the box score's batting block)
    pa               SMALLINT    NOT NULL DEFAULT 0,
    ab               SMALLINT    NOT NULL DEFAULT 0,
    r                SMALLINT    NOT NULL DEFAULT 0,
    h                SMALLINT    NOT NULL DEFAULT 0,
    b2               SMALLINT    NOT NULL DEFAULT 0,
    b3               SMALLINT    NOT NULL DEFAULT 0,
    hr               SMALLINT    NOT NULL DEFAULT 0,
    rbi              SMALLINT    NOT NULL DEFAULT 0,
    sb               SMALLINT    NOT NULL DEFAULT 0,
    cs               SMALLINT    NOT NULL DEFAULT 0,
    bb               SMALLINT    NOT NULL DEFAULT 0,
    k                SMALLINT    NOT NULL DEFAULT 0,
    hbp              SMALLINT    NOT NULL DEFAULT 0,
    sf               SMALLINT    NOT NULL DEFAULT 0,
    tb               SMALLINT    NOT NULL DEFAULT 0,
    -- pitching line (the box score's pitching block)
    p_outs           SMALLINT    NOT NULL DEFAULT 0,
    p_h              SMALLINT    NOT NULL DEFAULT 0,
    p_r              SMALLINT    NOT NULL DEFAULT 0,
    p_er             SMALLINT    NOT NULL DEFAULT 0,
    p_bb             SMALLINT    NOT NULL DEFAULT 0,
    p_k              SMALLINT    NOT NULL DEFAULT 0,
    p_hr             SMALLINT    NOT NULL DEFAULT 0,
    p_pitches        SMALLINT    NOT NULL DEFAULT 0,
    p_batters_faced  SMALLINT    NOT NULL DEFAULT 0,
    p_started        BOOLEAN     NOT NULL DEFAULT FALSE,
    fetched_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (game_pk, player_id)
);

CREATE INDEX IF NOT EXISTS idx_gps_player ON raw.game_player_stats(player_id);
CREATE INDEX IF NOT EXISTS idx_gps_season ON raw.game_player_stats(season);

COMMENT ON TABLE raw.game_player_stats IS
    'SIM-545: the official per-player box score, one row per (game_pk, player_id) for every player who appeared. The ground truth that grades a player prop the way a sportsbook does. A player who did not play has no row. player_id carries no foreign key to raw.players on purpose.';

-- =============================================================================
-- RAW.ETL_ERRORS
-- SIM-093: Audit trail for the ETL hard-error path.  Originally referenced
-- by an etl_historical_loader.py docstring as the destination for skipped
-- rows, but the table did not exist before SIM-093.
--
-- Loose-coupled by design: NO FK to raw.games so an error row survives
-- when the game itself never landed (eg. FK prereq missing).
--
-- error_type='HARD'  → row was skipped entirely (validator rejected it)
-- error_type='WARN'  → row inserted with data_quality_flag=TRUE, but the
--                       reason set is captured here for full provenance.
--                       Reserved for future use; current loader writes HARD only.
-- =============================================================================

-- =============================================================================
-- RAW.PLAY_EVENTS  (SIM-502, Alembic 0018)
-- Non-pitch play events: pickoff, stepoff, balk, intentional walk.
--
-- raw.pitches holds one row per PITCH, so a play with NO pitch has no row.
-- Measured over 150 real 2024 games (11,247 plays): 24 plays had zero pitch
-- events -- 21 intentional walks and 3 pickoff caught-stealings. An intentional
-- walk is signalled rather than thrown; confirmed against the live database,
-- raw.pitches holds ZERO rows with events='intent_walk' against 14,683 walks.
--
-- Synthetic rows in raw.pitches were rejected: eight profile metrics divide by
-- COUNT(*) treating one row as one pitch, so a pitch-less row silently inflates
-- every one of those denominators.
-- =============================================================================

CREATE TABLE IF NOT EXISTS raw.play_events (
    id              BIGSERIAL       PRIMARY KEY,
    game_pk         INTEGER         NOT NULL,
    at_bat_number   INTEGER         NOT NULL,
    play_index      SMALLINT        NOT NULL,   -- -1 = intentional walk (no event)
    game_date       DATE            NOT NULL,
    season          SMALLINT        NOT NULL,
    event_type      VARCHAR(32)     NOT NULL
                        CHECK (event_type IN (
                            'pickoff','pickoff_error','stepoff','balk','intent_walk')),
    inning          SMALLINT        NOT NULL,
    inning_topbot   VARCHAR(3)      NOT NULL CHECK (inning_topbot IN ('Top','Bot')),
    outs_before     SMALLINT        NOT NULL CHECK (outs_before BETWEEN 0 AND 2),
    runners_state   SMALLINT        NOT NULL CHECK (runners_state BETWEEN 0 AND 7),
    bat_score       SMALLINT        NOT NULL,
    fld_score       SMALLINT        NOT NULL,
    pitcher_id      INTEGER,
    batter_id       INTEGER,
    runner_id       INTEGER,
    base            SMALLINT        CHECK (base BETWEEN 1 AND 4),
    is_out          BOOLEAN         NOT NULL DEFAULT FALSE,
    out_number      SMALLINT        CHECK (out_number BETWEEN 1 AND 3),
    fielder_putout  INTEGER,
    fielder_assist  INTEGER,
    created_at      TIMESTAMPTZ     NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_play_events_natural
        UNIQUE (game_pk, at_bat_number, play_index, event_type)
);

CREATE INDEX IF NOT EXISTS idx_play_events_game        ON raw.play_events(game_pk);
CREATE INDEX IF NOT EXISTS idx_play_events_season_type ON raw.play_events(season, event_type);
CREATE INDEX IF NOT EXISTS idx_play_events_runner      ON raw.play_events(runner_id)
    WHERE runner_id IS NOT NULL;


CREATE TABLE IF NOT EXISTS raw.etl_errors (
    id              BIGSERIAL       PRIMARY KEY,
    game_pk         INTEGER,
    at_bat_number   INTEGER,
    pitch_number    INTEGER,
    error_type      VARCHAR(10)     NOT NULL
                        CHECK (error_type IN ('HARD','WARN')),
    error_messages  TEXT[]          NOT NULL,
    created_at      TIMESTAMPTZ     NOT NULL DEFAULT NOW()
);

-- SIM-441: the ledger insert had no conflict clause and the table only a
-- surrogate key, so a game whose rows ALL hard-error (and therefore writes no
-- pitch rows, so `_game_already_loaded` stays False) was re-processed every
-- night, appending a full duplicate error set each time.
CREATE UNIQUE INDEX IF NOT EXISTS uq_etl_errors_natural_key
    ON raw.etl_errors (game_pk, at_bat_number, pitch_number, error_type);

-- SIM-441: terminal per-game ETL outcome. `_game_already_loaded` keys on pitch
-- rows existing, which cannot tell "never loaded" from "loaded and legitimately
-- produced zero pitches" — so a pitch-less or totally-failing game was re-fetched
-- forever. outcome='empty' stops that. reload_game() / reload=True ignore this
-- table by design: that is the escape hatch after a parser fix.
CREATE TABLE IF NOT EXISTS raw.etl_game_ingest (
    game_pk         INTEGER         PRIMARY KEY,
    season          SMALLINT        NOT NULL,
    outcome         VARCHAR(16)     NOT NULL
                        CHECK (outcome IN ('loaded','empty','failed')),
    pitch_rows      INTEGER         NOT NULL DEFAULT 0,
    skipped_rows    INTEGER         NOT NULL DEFAULT 0,
    attempts        INTEGER         NOT NULL DEFAULT 1,
    last_error      TEXT,
    first_seen_at   TIMESTAMPTZ     NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ     NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_etl_errors_game_pk
    ON raw.etl_errors(game_pk, created_at);

CREATE INDEX IF NOT EXISTS idx_etl_errors_recent
    ON raw.etl_errors(created_at DESC);

COMMENT ON TABLE raw.etl_errors IS
    'One row per pitch skipped by the ETL hard-error path. Audit trail for HistoricalDataLoader.reprocess_errored_games(). Loose-coupled (no FK to raw.games) so an error row survives even if the game itself never landed.';

-- =============================================================================
-- RAW.PIPELINE_RUN_LOG
-- ETL/pipeline job run log referenced by SIM-138 for opening_line_games_captured.
-- =============================================================================

CREATE TABLE IF NOT EXISTS raw.pipeline_run_log (
    id                          BIGSERIAL       PRIMARY KEY,
    job_name                    VARCHAR(100)    NOT NULL,
    started_at                  TIMESTAMPTZ     NOT NULL DEFAULT NOW(),
    finished_at                 TIMESTAMPTZ,
    status                      VARCHAR(20)     NOT NULL DEFAULT 'running'
                                    CHECK (status IN ('running','success','partial','error')),
    games_processed             INTEGER         NOT NULL DEFAULT 0,
    pitches_inserted            INTEGER         NOT NULL DEFAULT 0,
    pitches_skipped             INTEGER         NOT NULL DEFAULT 0,
    opening_line_games_captured INTEGER         NOT NULL DEFAULT 0,
    opening_prop_lines_captured INTEGER         NOT NULL DEFAULT 0,
    error_message               TEXT,
    metadata                    JSONB
);

CREATE INDEX IF NOT EXISTS idx_pipeline_run_log_job ON raw.pipeline_run_log(job_name, started_at DESC);

COMMENT ON TABLE raw.pipeline_run_log IS
    'One row per ETL/pipeline job run. opening_line_games_captured logged by nightly opening line job (SIM-138).';

-- =============================================================================
-- TRIGGERS
-- =============================================================================

CREATE OR REPLACE FUNCTION update_updated_at_column()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
BEGIN NEW.updated_at = NOW(); RETURN NEW; END;
$$;

CREATE TRIGGER trg_venues_updated_at        BEFORE UPDATE ON raw.venues        FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();
CREATE TRIGGER trg_teams_updated_at         BEFORE UPDATE ON raw.teams         FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();
CREATE TRIGGER trg_players_updated_at       BEFORE UPDATE ON raw.players       FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();
CREATE TRIGGER trg_managers_updated_at      BEFORE UPDATE ON raw.managers      FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();
CREATE TRIGGER trg_games_updated_at         BEFORE UPDATE ON raw.games         FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();
CREATE TRIGGER trg_game_lineups_updated_at  BEFORE UPDATE ON raw.game_lineups  FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();
CREATE TRIGGER trg_lineup_state_updated_at  BEFORE UPDATE ON sim.lineup_state  FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

-- SIM-087 / SIM-440: plausibility band is release_speed [50, 110] and
-- launch_speed <= 125.  This MUST match etl_historical_loader._validate_row
-- exactly: that validator force-sets data_quality_flag=TRUE on its own warnings
-- and this trigger only ever SETS the flag (never clears it), so whichever of
-- the two layers is stricter is silently authoritative.  A narrower Python band
-- is how SIM-087's widened 50 mph floor stayed unreachable for five years.
-- 102 was never a physical ceiling — Statcast logs 102-105 mph pitches every
-- season, and flagging them stripped the whole high-velocity tail out of
-- sim.pitch_pool and the arsenal GMMs.  Migrations 0007 + 0017 apply this to
-- live DBs.
CREATE OR REPLACE FUNCTION raw.flag_pitch_quality()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
BEGIN
    IF (
        (NEW.release_speed IS NOT NULL AND (NEW.release_speed > 110 OR NEW.release_speed < 50)) OR
        (NEW.launch_speed  IS NOT NULL AND NEW.launch_speed > 125) OR
        (NEW.break_vertical_induced IS NOT NULL AND
            (NEW.break_vertical_induced < -25 OR NEW.break_vertical_induced > 25))
    ) THEN
        NEW.data_quality_flag = TRUE;
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER trg_pitches_quality_flag
    BEFORE INSERT ON raw.pitches
    FOR EACH ROW EXECUTE FUNCTION raw.flag_pitch_quality();

-- =============================================================================
-- UTILITY FUNCTIONS
-- =============================================================================

CREATE OR REPLACE FUNCTION sim.purge_expired_sessions()
RETURNS INTEGER LANGUAGE plpgsql AS $$
DECLARE deleted_count INTEGER;
BEGIN
    DELETE FROM sim.lineup_state WHERE expires_at < NOW() AND is_live_game = FALSE;
    GET DIAGNOSTICS deleted_count = ROW_COUNT;
    RETURN deleted_count;
END;
$$;

COMMENT ON FUNCTION sim.purge_expired_sessions IS 'Deletes expired non-live sessions. Schedule nightly.';

-- =============================================================================
-- OPERATIONAL VIEW
-- =============================================================================

CREATE OR REPLACE VIEW sim.live_games AS
SELECT
    g.game_pk, g.game_date, g.status,
    g.home_team_id, g.away_team_id,
    g.home_score_final, g.away_score_final,
    g.venue_id,
    ls.session_id,
    ls.updated_at   AS last_sim_update,
    ls.iterations_run
FROM  raw.games g
LEFT  JOIN sim.lineup_state ls ON ls.game_pk = g.game_pk AND ls.is_live_game = TRUE
WHERE g.status = 'Live' AND g.game_date = CURRENT_DATE;

COMMENT ON VIEW sim.live_games IS 'Currently live games with their active simulation session. Consumed by 30-second polling loop.';

-- =============================================================================
-- SIM.SIM_RUNS
-- SIM-356 (Alembic migration 0014): durable per-run GameSimSummary history.
-- The Postgres half of the sim-result + pitch-snapshot persistence pair (the
-- pitch-level play-stream is the DuckDB half).  One row per Monte-Carlo run;
-- run_id is the stable handle a DuckDB sim.play_stream and the API key their
-- lookups on.  Purely additive — sim.lineup_state (the ephemeral live blob) is
-- left untouched.
-- =============================================================================

CREATE TABLE IF NOT EXISTS sim.sim_runs (
    run_id          BIGSERIAL   PRIMARY KEY,
    game_pk         INTEGER     NOT NULL,
    n_iterations    INTEGER     NOT NULL,
    base_seed       BIGINT,
    summary         JSONB       NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Dominant read path: "latest / last-N runs for this matchup". DESC so the
-- planner can satisfy ORDER BY created_at DESC LIMIT n with an index scan.
CREATE INDEX IF NOT EXISTS idx_sim_runs_game_created
    ON sim.sim_runs(game_pk, created_at DESC);

COMMENT ON TABLE sim.sim_runs IS
    'SIM-356: durable per-run GameSimSummary history (to_jsonable(GameSimSummary) in summary). Backs /simulate result lookup + sim history; run_id is the handle the DuckDB sim.play_stream keys on.';

-- =============================================================================
-- RAW.GAME_BULLPEN_AVAILABILITY
-- SIM-433 (Alembic migration 0015): per-game bullpen availability + IL signal.
-- raw.game_lineups records who PLAYED, not who was AVAILABLE.  This table is the
-- available-but-unused signal that makes the SIM-427/SIM-434 manager USAGE
-- sub-score meaningful — one row per (game_pk, team_id, pitcher_id).  The rest /
-- recent-workload fields (days_rest, pitches_last_3d, back_to_back) are derived
-- from raw.pitches by the profile computor; available/reason come from the MLB
-- Stats API active roster + IL.  Purely additive.
-- =============================================================================

CREATE TABLE IF NOT EXISTS raw.game_bullpen_availability (
    game_pk         INTEGER     NOT NULL REFERENCES raw.games(game_pk),
    team_id         INTEGER     NOT NULL,
    pitcher_id      INTEGER     NOT NULL REFERENCES raw.players(player_id),
    available       BOOLEAN     NOT NULL,
    reason          VARCHAR(16)
                        CHECK (reason IN ('active','IL','rest','recent_use')),
    days_rest       INTEGER,
    pitches_last_3d INTEGER     NOT NULL DEFAULT 0,
    back_to_back    BOOLEAN     NOT NULL DEFAULT FALSE,
    is_starter      BOOLEAN     NOT NULL DEFAULT FALSE,
    source          VARCHAR(16) NOT NULL DEFAULT 'mlb_api',
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (game_pk, team_id, pitcher_id)
);

-- Per-game availability read path ("which arms could this team use tonight").
CREATE INDEX IF NOT EXISTS idx_gba_game_team
    ON raw.game_bullpen_availability(game_pk, team_id);
-- Per-pitcher availability history.
CREATE INDEX IF NOT EXISTS idx_gba_pitcher
    ON raw.game_bullpen_availability(pitcher_id);

COMMENT ON TABLE raw.game_bullpen_availability IS
    'SIM-433: per-game bullpen availability (who was AVAILABLE, not just who played). reason in active/IL/rest/recent_use; rest fields (days_rest/pitches_last_3d/back_to_back) derived from raw.pitches by the profile computor, available/reason from the MLB Stats API active roster + IL. The available-but-unused signal that makes SIM-427/434 manager USAGE profiles meaningful.';
