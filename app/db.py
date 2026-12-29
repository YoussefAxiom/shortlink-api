"""SQLite storage. One file, WAL mode, no ORM."""

from __future__ import annotations

import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS links (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    code        TEXT NOT NULL UNIQUE,
    target      TEXT NOT NULL,
    created_at  TEXT NOT NULL,
    expires_at  TEXT,
    owner_note  TEXT
);

CREATE TABLE IF NOT EXISTS clicks (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    link_id    INTEGER NOT NULL REFERENCES links(id) ON DELETE CASCADE,
    clicked_at TEXT NOT NULL,
    referrer   TEXT,
    user_agent TEXT
);

CREATE INDEX IF NOT EXISTS idx_clicks_link ON clicks(link_id, clicked_at);
"""


# Bump this when SCHEMA changes and add a step to MIGRATIONS.
SCHEMA_VERSION = 1

MIGRATIONS: dict[int, str] = {}


def _migrate(conn: sqlite3.Connection) -> None:
    conn.execute("CREATE TABLE IF NOT EXISTS schema_version (version INTEGER NOT NULL)")
    row = conn.execute("SELECT version FROM schema_version").fetchone()
    current = row["version"] if row else 0
    if not row:
        conn.execute("INSERT INTO schema_version (version) VALUES (0)")
    for version in range(current + 1, SCHEMA_VERSION + 1):
        step = MIGRATIONS.get(version)
        if step:
            conn.executescript(step)
        conn.execute("UPDATE schema_version SET version = ?", (version,))


def connect(path: str) -> sqlite3.Connection:
    """Open a connection with sane defaults.

    `:memory:` is allowed for tests; everything else is a file on disk.
    """
    if path != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    if path != ":memory:":
        conn.execute("PRAGMA journal_mode = WAL")
    conn.executescript(SCHEMA)
    _migrate(conn)
    return conn
