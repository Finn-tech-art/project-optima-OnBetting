-- Project Optima — Intelligence Database Schema
-- SQLite: structured lookups for referee, keeper, manager, corner stats

PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

-- ── Referee Statistics ────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS referee_stats (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    referee_name    TEXT NOT NULL,
    match_id        TEXT UNIQUE NOT NULL,
    match_date      DATE NOT NULL,
    league          TEXT NOT NULL,
    home_team       TEXT NOT NULL,
    away_team       TEXT NOT NULL,
    home_goals      INTEGER DEFAULT 0,
    away_goals      INTEGER DEFAULT 0,
    home_win        INTEGER DEFAULT 0,  -- 1/0
    total_yellows   INTEGER DEFAULT 0,
    total_reds      INTEGER DEFAULT 0,
    total_penalties INTEGER DEFAULT 0,
    created_at      DATETIME DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_ref_name ON referee_stats(referee_name, match_date DESC);
CREATE INDEX IF NOT EXISTS idx_ref_league ON referee_stats(league, match_date DESC);

-- ── Goalkeeper Performance ────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS keeper_stats (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    keeper_name     TEXT NOT NULL,
    team            TEXT NOT NULL,
    match_id        TEXT NOT NULL,
    match_date      DATE NOT NULL,
    league          TEXT,
    psxg_faced      REAL DEFAULT 0.0,  -- Post-shot xG faced
    goals_conceded  INTEGER DEFAULT 0,
    saves           INTEGER DEFAULT 0,
    psxg_pm         REAL DEFAULT 0.0,  -- psxg_faced - goals_conceded (negative = elite)
    created_at      DATETIME DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_keeper_team ON keeper_stats(team, match_date DESC);
CREATE INDEX IF NOT EXISTS idx_keeper_name ON keeper_stats(keeper_name, match_date DESC);

-- ── Manager Rotation Patterns ─────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS manager_patterns (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    manager_name     TEXT NOT NULL,
    team             TEXT NOT NULL,
    match_id         TEXT NOT NULL,
    match_date       DATE NOT NULL,
    competition      TEXT NOT NULL,
    days_since_last  INTEGER,
    players_rotated  INTEGER DEFAULT 0,  -- Changes from previous XI
    formation        TEXT,
    won              INTEGER DEFAULT 0,  -- 1/0
    created_at       DATETIME DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_mgr_team ON manager_patterns(team, match_date DESC);

-- ── Corner Statistics ─────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS corner_stats (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    team                TEXT NOT NULL,
    match_id            TEXT NOT NULL,
    match_date          DATE NOT NULL,
    league              TEXT,
    is_home             INTEGER DEFAULT 1,  -- 1=home, 0=away
    corners_for         INTEGER DEFAULT 0,
    corners_against     INTEGER DEFAULT 0,
    possession          REAL DEFAULT 50.0,
    deep_completions    INTEGER DEFAULT 0,
    shots_for           INTEGER DEFAULT 0,
    xg_for              REAL DEFAULT 0.0,
    ppda                REAL DEFAULT 10.0,  -- Passes per defensive action
    created_at          DATETIME DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_corner_team ON corner_stats(team, is_home, match_date DESC);

-- ── ELO Ratings ───────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS elo_ratings (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    team        TEXT UNIQUE NOT NULL,
    league      TEXT,
    rating      REAL DEFAULT 1500.0,
    games       INTEGER DEFAULT 0,
    updated_at  DATETIME DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_elo_team ON elo_ratings(team);

-- ── Analysis Cache ────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS analysis_cache (
    match_id        TEXT PRIMARY KEY,
    analysis_json   TEXT NOT NULL,
    expires_at      DATETIME NOT NULL,
    created_at      DATETIME DEFAULT CURRENT_TIMESTAMP
);

-- ── Prediction Outcomes ───────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS outcomes (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    prediction_id   TEXT UNIQUE NOT NULL,
    match_id        TEXT NOT NULL,
    market          TEXT NOT NULL,  -- win/dnb/over_1_5/corners
    predicted_prob  REAL NOT NULL,
    actual_result   TEXT,           -- home/draw/away or over/under
    was_correct     INTEGER,        -- 1/0
    brier           REAL,           -- (predicted_prob - actual)^2
    resolved_at     DATETIME,
    created_at      DATETIME DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_outcome_date ON outcomes(created_at DESC);
