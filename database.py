import sqlite3
from pathlib import Path
from config import DB_PATH

SCHEMA = """
PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS fixtures (
    fixture_id INTEGER PRIMARY KEY,
    league_id INTEGER NOT NULL,
    league_name TEXT NOT NULL,
    country TEXT,
    season INTEGER NOT NULL,
    home_team TEXT NOT NULL,
    away_team TEXT NOT NULL,
    kickoff_utc TEXT NOT NULL,
    status_short TEXT NOT NULL DEFAULT 'NS',
    status_long TEXT,
    home_goals INTEGER,
    away_goals INTEGER,
    result_1x2 TEXT,
    result_btts TEXT,
    result_verified_at TEXT,
    result_source_provider TEXT,
    result_source_updated_at TEXT,
    result_crosscheck_provider TEXT,
    result_crosscheck_updated_at TEXT,
    result_crosscheck_status TEXT,
    result_crosscheck_home_goals INTEGER,
    result_crosscheck_away_goals INTEGER,
    betclic_match_id INTEGER,
    last_seen_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_fixtures_league_kickoff
    ON fixtures(league_id, kickoff_utc);
CREATE INDEX IF NOT EXISTS idx_fixtures_status
    ON fixtures(status_short, kickoff_utc);

CREATE TABLE IF NOT EXISTS odds_snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    fixture_id INTEGER NOT NULL REFERENCES fixtures(fixture_id),
    bookmaker_id INTEGER,
    bookmaker_name TEXT NOT NULL,
    market_key TEXT NOT NULL,
    selection TEXT NOT NULL,
    odd REAL NOT NULL CHECK(odd > 1.0),
    captured_at TEXT NOT NULL,
    phase TEXT NOT NULL DEFAULT 'OTHER',
    source_updated_at TEXT,
    raw_market_name TEXT,
    bookmaker_key TEXT,
    source_provider TEXT,
    source_timestamp_kind TEXT,
    UNIQUE(fixture_id, bookmaker_name, market_key, selection, odd, captured_at)
);
CREATE INDEX IF NOT EXISTS idx_odds_fixture ON odds_snapshots(fixture_id);
CREATE INDEX IF NOT EXISTS idx_odds_market ON odds_snapshots(market_key, selection);

CREATE TABLE IF NOT EXISTS api_usage (
    usage_date TEXT PRIMARY KEY,
    request_count INTEGER NOT NULL DEFAULT 0,
    last_remaining INTEGER,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sync_state (
    state_key TEXT PRIMARY KEY,
    state_value TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS collection_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    mode TEXT NOT NULL,
    requests_used INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL,
    details TEXT
);
CREATE TABLE IF NOT EXISTS league_coverage (
    league_id INTEGER NOT NULL,
    season INTEGER NOT NULL,
    odds_coverage INTEGER NOT NULL DEFAULT 0,
    market_1x2 INTEGER NOT NULL DEFAULT 0,
    market_btts INTEGER NOT NULL DEFAULT 0,
    last_checked_at TEXT NOT NULL,
    details TEXT,
    PRIMARY KEY(league_id, season)
);
"""

def connect():
    Path(DB_PATH).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.executescript(SCHEMA)
    columns = {row[1] for row in conn.execute("PRAGMA table_info(odds_snapshots)")}
    if "bookmaker_key" not in columns:
        conn.execute("ALTER TABLE odds_snapshots ADD COLUMN bookmaker_key TEXT")
    if "source_provider" not in columns:
        conn.execute("ALTER TABLE odds_snapshots ADD COLUMN source_provider TEXT")
    if "source_timestamp_kind" not in columns:
        conn.execute("ALTER TABLE odds_snapshots ADD COLUMN source_timestamp_kind TEXT")
    fixture_columns = {row[1] for row in conn.execute("PRAGMA table_info(fixtures)")}
    if "result_source_provider" not in fixture_columns:
        conn.execute("ALTER TABLE fixtures ADD COLUMN result_source_provider TEXT")
    if "result_source_updated_at" not in fixture_columns:
        conn.execute("ALTER TABLE fixtures ADD COLUMN result_source_updated_at TEXT")
    for column, sql_type in (
        ("result_crosscheck_provider", "TEXT"),
        ("result_crosscheck_updated_at", "TEXT"),
        ("result_crosscheck_status", "TEXT"),
        ("result_crosscheck_home_goals", "INTEGER"),
        ("result_crosscheck_away_goals", "INTEGER"),
        ("betclic_match_id", "INTEGER"),
    ):
        if column not in fixture_columns:
            conn.execute(f"ALTER TABLE fixtures ADD COLUMN {column} {sql_type}")
    # Backfill timestamp semantics only where provider provenance is already explicit.
    # This does not infer or alter bookmaker identity and preserves all historical rows.
    conn.execute("""
        UPDATE odds_snapshots
        SET source_timestamp_kind = CASE source_provider
            WHEN 'the_odds_api' THEN 'provider_updated_at'
            WHEN 'betclic_public_api' THEN 'observed_at'
        END
        WHERE source_timestamp_kind IS NULL
          AND source_provider IN ('the_odds_api', 'betclic_public_api')
    """)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_odds_bookmaker_scope ON odds_snapshots(bookmaker_key, source_provider, phase, market_key)")
    conn.commit()
    return conn

def upsert_fixture(conn, f):
    conn.execute("""
    INSERT INTO fixtures(
      fixture_id, league_id, league_name, country, season, home_team, away_team,
      kickoff_utc, status_short, status_long, home_goals, away_goals,
      result_1x2, result_btts, result_verified_at, last_seen_at
    ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
    ON CONFLICT(fixture_id) DO UPDATE SET
      league_id=excluded.league_id, league_name=excluded.league_name,
      country=excluded.country, season=excluded.season,
      home_team=excluded.home_team, away_team=excluded.away_team,
      kickoff_utc=excluded.kickoff_utc, status_short=CASE
        WHEN fixtures.status_short IN ('FT','AET','PEN') AND excluded.status_short='NS'
          THEN fixtures.status_short ELSE excluded.status_short END,
      status_long=CASE
        WHEN fixtures.status_short IN ('FT','AET','PEN') AND excluded.status_short='NS'
          THEN fixtures.status_long ELSE excluded.status_long END,
      home_goals=COALESCE(excluded.home_goals, fixtures.home_goals),
      away_goals=COALESCE(excluded.away_goals, fixtures.away_goals),
      result_1x2=COALESCE(excluded.result_1x2, fixtures.result_1x2),
      result_btts=COALESCE(excluded.result_btts, fixtures.result_btts),
      result_verified_at=COALESCE(excluded.result_verified_at, fixtures.result_verified_at),
      last_seen_at=excluded.last_seen_at
    """, (
      f["fixture_id"], f["league_id"], f["league_name"], f.get("country"),
      f["season"], f["home_team"], f["away_team"], f["kickoff_utc"],
      f.get("status_short", "NS"), f.get("status_long"),
      f.get("home_goals"), f.get("away_goals"), f.get("result_1x2"),
      f.get("result_btts"), f.get("result_verified_at"), f["last_seen_at"]
    ))

def insert_odds(conn, rows):
    """Persist legacy rows without guessing their bookmaker identity."""
    normalized = []
    for row in rows:
        if len(row) == 10:
            normalized.append(tuple(row) + (None, None, None))
        elif len(row) == 12:
            kind = "provider_updated_at" if row[11] == "the_odds_api" else "observed_at"
            normalized.append(tuple(row) + (kind,))
        elif len(row) == 13:
            normalized.append(tuple(row))
        else:
            raise ValueError("Invalid odds row width: " + str(len(row)))
    before = conn.total_changes
    conn.executemany("""
      INSERT OR IGNORE INTO odds_snapshots(
        fixture_id, bookmaker_id, bookmaker_name, market_key, selection,
        odd, captured_at, phase, source_updated_at, raw_market_name,
        bookmaker_key, source_provider, source_timestamp_kind
      ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)
    """, normalized)
    return conn.total_changes - before
