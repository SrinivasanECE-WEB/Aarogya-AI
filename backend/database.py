"""
Database adapter for Aarogya AI.
Supports PostgreSQL (Neon) via DATABASE_URL in production,
with SQLite fallback ONLY for local development when DATABASE_URL is not set.
"""

import os
import sqlite3
import logging
from typing import Any, Optional
from urllib.parse import urlparse, parse_qs, urlencode, urlunparse

logger = logging.getLogger("aarogya.db")


def is_production_mode() -> bool:
    """Detect production mode via ENVIRONMENT=production or Render's RENDER=true flag."""
    env = os.getenv("ENVIRONMENT", "development").strip().lower()
    render_flag = os.getenv("RENDER", "").strip().lower() == "true"
    return env == "production" or render_flag


def _normalize_database_url(url: Optional[str]) -> Optional[str]:
    if not url:
        return None
    cleaned = url.strip()
    if not cleaned:
        return None
    if cleaned.startswith("postgres://"):
        cleaned = "postgresql://" + cleaned[len("postgres://"):]

    parsed = urlparse(cleaned)
    if parsed.scheme == "postgresql":
        hostname = (parsed.hostname or "").lower()
        query_params = parse_qs(parsed.query, keep_blank_values=True)
        # Enforce SSL for remote PostgreSQL hosts (e.g. Neon) if sslmode is omitted
        if hostname not in {"localhost", "127.0.0.1", ""} and "sslmode" not in query_params:
            query_params["sslmode"] = ["require"]
            new_query = urlencode(query_params, doseq=True)
            cleaned = urlunparse(parsed._replace(query=new_query))
    return cleaned


def get_database_url() -> Optional[str]:
    return _normalize_database_url(os.getenv("DATABASE_URL"))


def is_postgres() -> bool:
    url = get_database_url()
    return bool(url and url.startswith("postgresql://"))


def assert_production_database_configured() -> None:
    """Fail fast if running in production without a valid PostgreSQL DATABASE_URL."""
    if is_production_mode() and not is_postgres():
        raise RuntimeError(
            "Production mode requires a valid PostgreSQL DATABASE_URL (e.g. Neon). "
            "SQLite fallback is strictly disabled in production."
        )


class DBConnection:
    """Unified lightweight DB wrapper supporting PostgreSQL (psycopg2) and local-only SQLite."""

    def __init__(self, sqlite_path: str):
        assert_production_database_configured()
        self.db_url = get_database_url()
        self.postgres = bool(self.db_url and self.db_url.startswith("postgresql://"))
        if self.postgres:
            import psycopg2
            from psycopg2.extras import RealDictCursor
            self._conn = psycopg2.connect(
                self.db_url,
                cursor_factory=RealDictCursor,
                connect_timeout=10,
            )
        else:
            self._conn = sqlite3.connect(sqlite_path)
            self._conn.row_factory = sqlite3.Row

    def _adapt_query(self, query: str) -> str:
        if self.postgres:
            return query.replace("?", "%s")
        return query

    def execute(self, query: str, params: tuple = ()) -> Any:
        adapted = self._adapt_query(query)
        cur = self._conn.cursor()
        cur.execute(adapted, params)
        return cur

    def fetchone(self, query: str, params: tuple = ()) -> Optional[dict]:
        cur = self.execute(query, params)
        row = cur.fetchone()
        cur.close()
        return dict(row) if row is not None else None

    def fetchall(self, query: str, params: tuple = ()) -> list[dict]:
        cur = self.execute(query, params)
        rows = cur.fetchall()
        cur.close()
        return [dict(r) for r in rows]

    def insert_returning_id(self, query: str, params: tuple = ()) -> int:
        if self.postgres:
            pg_query = self._adapt_query(query.rstrip().rstrip(";")) + " RETURNING id"
            cur = self._conn.cursor()
            cur.execute(pg_query, params)
            row = cur.fetchone()
            cur.close()
            return int(row["id"])
        cur = self._conn.cursor()
        cur.execute(query, params)
        last_id = cur.lastrowid
        cur.close()
        return int(last_id)

    def commit(self) -> None:
        self._conn.commit()

    def rollback(self) -> None:
        self._conn.rollback()

    def close(self) -> None:
        self._conn.close()


def init_db(sqlite_path: str) -> None:
    """Create users and reports tables idempotently on PostgreSQL or local SQLite."""
    assert_production_database_configured()
    conn = DBConnection(sqlite_path)
    try:
        if conn.postgres:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS users (
                    id SERIAL PRIMARY KEY,
                    full_name TEXT NOT NULL,
                    email TEXT UNIQUE NOT NULL,
                    password_hash TEXT NOT NULL,
                    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS reports (
                    id SERIAL PRIMARY KEY,
                    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    filename TEXT NOT NULL,
                    original_text TEXT,
                    analysis_json TEXT,
                    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
                )
            """)
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_reports_user_created ON reports (user_id, created_at DESC)"
            )
            logger.info("Initialized PostgreSQL database schema.")
        else:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    full_name TEXT NOT NULL,
                    email TEXT UNIQUE NOT NULL,
                    password_hash TEXT NOT NULL,
                    created_at TEXT DEFAULT (datetime('now'))
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS reports (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    filename TEXT NOT NULL,
                    original_text TEXT,
                    analysis_json TEXT,
                    created_at TEXT DEFAULT (datetime('now')),
                    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
                )
            """)
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_reports_user_created ON reports (user_id, created_at DESC)"
            )
            logger.info("Initialized SQLite database schema (local development only).")
        conn.commit()
    finally:
        conn.close()
