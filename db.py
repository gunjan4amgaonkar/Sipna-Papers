"""Tiny database layer: the SAME SQL runs on Postgres (Neon) and on SQLite (local testing).

Rules that keep it bug-free:
  * every query uses `?` placeholders (never string formatting),
  * every request opens its own short-lived connection and closes it,
  * uniqueness is enforced by the database itself (UNIQUE constraints), so even two students
    uploading the same paper at the same instant can never create a duplicate.
"""
from __future__ import annotations

import re
import sqlite3
import threading
import time
from contextlib import contextmanager

from rules import ALL_SECTIONS

try:  # psycopg is only needed when DATABASE_URL is set
    import psycopg
    from psycopg.rows import dict_row
except Exception:  # pragma: no cover
    psycopg = None
    dict_row = None


class IntegrityViolation(Exception):
    """A UNIQUE / CHECK / FOREIGN KEY rule of the database was broken."""


# Bumped whenever a statement changes the papers table, so cached pages know they are out of date.
DATA_VERSION = [0]
_WRITES_PAPERS = re.compile(r"^\s*(INSERT|UPDATE|DELETE)\b[^;]*\bpapers\b", re.I)


class Conn:
    def __init__(self, raw, is_pg: bool, pool=None):
        self.raw = raw
        self.is_pg = is_pg
        self.pool = pool       # Postgres connections go back here instead of being closed

    def _sql(self, sql: str) -> str:
        # psycopg reads every % in a query as a placeholder, so a literal % (LIKE 'BT%') must be written %%
        return sql.replace("%", "%%").replace("?", "%s") if self.is_pg else sql

    def run(self, sql: str, params=()) -> list[dict]:
        """Run a statement; returns rows (as dicts) when it produces any, else []."""
        if _WRITES_PAPERS.match(sql):
            DATA_VERSION[0] += 1
        try:
            if self.is_pg:
                cur = self.raw.execute(self._sql(sql), tuple(params))
                rows = cur.fetchall() if cur.description else []
                return [dict(r) for r in rows]
            cur = self.raw.execute(sql, tuple(params))
            rows = cur.fetchall() if cur.description else []
            return [dict(r) for r in rows]
        except sqlite3.IntegrityError as exc:
            raise IntegrityViolation(str(exc)) from exc
        except Exception as exc:
            if psycopg is not None and isinstance(exc, psycopg.errors.IntegrityError):
                raise IntegrityViolation(str(exc)) from exc
            raise

    def one(self, sql: str, params=()) -> dict | None:
        rows = self.run(sql, params)
        return rows[0] if rows else None

    def commit(self):
        self.raw.commit()

    def rollback(self):
        try:
            self.raw.rollback()
        except Exception:
            pass

    def close(self):
        if self.pool is not None and self.pool.give_back(self):
            return
        try:
            self.raw.close()
        except Exception:
            pass


class _Pool:
    """Keeps a few finished Postgres connections for reuse. Opening a new connection to a hosted database
    costs a second or more, and one upload used to open several. A connection that was idle for a while
    (the host may have dropped it) is tested before it is handed out again."""
    MAX_IDLE, STALE_AFTER = 3, 240

    def __init__(self):
        self.idle: list[tuple[object, float]] = []
        self.lock = threading.Lock()

    def take(self):
        while True:
            with self.lock:
                item = self.idle.pop() if self.idle else None
            if item is None:
                return None
            raw, since = item
            try:
                if time.time() - since > 20:
                    raw.execute("SELECT 1")
                    raw.rollback()
                return raw
            except Exception:
                try:
                    raw.close()
                except Exception:
                    pass

    def give_back(self, conn) -> bool:
        try:
            conn.raw.rollback()
        except Exception:
            return False
        with self.lock:
            now = time.time()
            self.idle = [(r, t) for r, t in self.idle if now - t < self.STALE_AFTER]
            if len(self.idle) >= self.MAX_IDLE:
                return False
            self.idle.append((conn.raw, now))
        return True


def ssl_options(url: str) -> dict:
    """A hosted database (Neon) is always reached over an encrypted connection: when the connection string does not
    say sslmode itself, ask for sslmode=require. A database on this computer (localhost or a socket) is left as it is."""
    try:
        from psycopg.conninfo import conninfo_to_dict
        info = conninfo_to_dict(url)
    except Exception:
        return {}
    host = str(info.get("host") or "")
    if "sslmode" in info or not host or host.startswith("/") or host in ("localhost", "127.0.0.1", "::1"):
        return {}
    return {"sslmode": "require"}


class Database:
    def __init__(self, url: str = "", sqlite_path: str = "local.db"):
        self.pool = _Pool() if url else None
        self.url = url
        self.sqlite_path = sqlite_path
        self.is_pg = bool(url)
        if self.is_pg and psycopg is None:
            raise RuntimeError("DATABASE_URL is set but the 'psycopg' package is not installed.")

    def _connect_raw(self):
        if self.is_pg:
            # prepare_threshold=None: works with Neon's pooled connections too.
            return psycopg.connect(self.url, row_factory=dict_row, prepare_threshold=None,
                                   connect_timeout=20, autocommit=False, **ssl_options(self.url))
        raw = sqlite3.connect(self.sqlite_path, timeout=30, check_same_thread=False)
        raw.row_factory = sqlite3.Row
        raw.execute("PRAGMA foreign_keys = ON")
        return raw

    def connect(self) -> Conn:
        last = None
        if self.pool is not None:
            raw = self.pool.take()
            if raw is not None:
                return Conn(raw, True, self.pool)
        for attempt in range(3):  # Neon may need a moment to wake up from sleep
            try:
                return Conn(self._connect_raw(), self.is_pg, self.pool)
            except Exception as exc:  # pragma: no cover - only hit when the network is flaky
                last = exc
                time.sleep(0.6 * (attempt + 1))
        raise last

    @contextmanager
    def session(self):
        """with db.session() as c:  ... commits at the end, rolls back if anything fails."""
        c = self.connect()
        try:
            yield c
            c.commit()
        except BaseException:
            c.rollback()
            raise
        finally:
            c.close()

    # ------------------------------------------------------------------ schema
    def _ddl(self) -> list[str]:
        pk = "INTEGER GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY" if self.is_pg \
            else "INTEGER PRIMARY KEY AUTOINCREMENT"
        blob = "BYTEA" if self.is_pg else "BLOB"
        return [
            """CREATE TABLE IF NOT EXISTS branches (
                code TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                sort_order INTEGER NOT NULL
            )""",
            f"""CREATE TABLE IF NOT EXISTS papers (
                id {pk},
                branch TEXT NOT NULL REFERENCES branches(code),
                semester INTEGER NOT NULL CHECK (semester BETWEEN 1 AND 8),
                subject_code TEXT NOT NULL,
                subject_name TEXT NOT NULL,
                exam_type TEXT NOT NULL CHECK (exam_type IN ('MSE1','MSE2','ESE')),
                season TEXT NOT NULL CHECK (season IN ('WINTER','SUMMER')),
                exam_year INTEGER NOT NULL CHECK (exam_year BETWEEN 2000 AND 2100),
                pages INTEGER NOT NULL,
                file_hash TEXT NOT NULL UNIQUE,
                created_at BIGINT NOT NULL,
                UNIQUE (subject_code, exam_type, season, exam_year)
            )""",
            f"""CREATE TABLE IF NOT EXISTS paper_files (
                paper_id INTEGER PRIMARY KEY REFERENCES papers(id) ON DELETE CASCADE,
                data {blob} NOT NULL
            )""",
            """CREATE TABLE IF NOT EXISTS paper_text (
                paper_id INTEGER PRIMARY KEY REFERENCES papers(id) ON DELETE CASCADE,
                body TEXT NOT NULL
            )""",
            """CREATE TABLE IF NOT EXISTS paper_confirms (
                paper_id INTEGER NOT NULL REFERENCES papers(id) ON DELETE CASCADE,
                who TEXT NOT NULL,
                created_at BIGINT NOT NULL,
                PRIMARY KEY (paper_id, who)
            )""",
            f"""CREATE TABLE IF NOT EXISTS paper_versions (
                id {pk},
                paper_id INTEGER NOT NULL REFERENCES papers(id) ON DELETE CASCADE,
                who TEXT NOT NULL,
                sha TEXT NOT NULL UNIQUE,
                pages INTEGER NOT NULL,
                data {blob} NOT NULL,
                body TEXT,
                state TEXT NOT NULL DEFAULT 'queued',
                tries INTEGER NOT NULL DEFAULT 0,
                created_at BIGINT NOT NULL,
                UNIQUE (paper_id, who)
            )""",
            """CREATE TABLE IF NOT EXISTS paper_reports (
                paper_id INTEGER NOT NULL REFERENCES papers(id) ON DELETE CASCADE,
                who TEXT NOT NULL,
                created_at BIGINT NOT NULL,
                PRIMARY KEY (paper_id, who)
            )""",
            f"""CREATE TABLE IF NOT EXISTS upload_log (
                id {pk},
                ip_hash TEXT NOT NULL,
                kind TEXT NOT NULL,
                ts BIGINT NOT NULL
            )""",
            f"""CREATE TABLE IF NOT EXISTS upload_holds (
                token TEXT PRIMARY KEY,
                data {blob} NOT NULL,
                sha TEXT NOT NULL,
                pages INTEGER NOT NULL,
                created_at BIGINT NOT NULL
            )""",
            """CREATE TABLE IF NOT EXISTS app_state (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )""",
            """CREATE TABLE IF NOT EXISTS timetable_entries (
                code TEXT PRIMARY KEY,
                data TEXT NOT NULL,
                updated_at BIGINT NOT NULL
            )""",
            """CREATE TABLE IF NOT EXISTS timetable_pending (
                code TEXT NOT NULL,
                ip_hash TEXT NOT NULL,
                data TEXT NOT NULL,
                ts BIGINT NOT NULL,
                PRIMARY KEY (code, ip_hash)
            )""",
            f"""CREATE TABLE IF NOT EXISTS timetable_uploads (
                id {pk},
                ts BIGINT NOT NULL,
                ip_hash TEXT NOT NULL,
                subjects INTEGER NOT NULL,
                added INTEGER NOT NULL,
                changed INTEGER NOT NULL,
                waiting INTEGER NOT NULL,
                corrected INTEGER NOT NULL
            )""",
            # running totals shown on the home page (for now only "downloads": papers opened or saved, nothing about who)
            """CREATE TABLE IF NOT EXISTS counters (
                name TEXT PRIMARY KEY,
                n BIGINT NOT NULL
            )""",
            "CREATE INDEX IF NOT EXISTS idx_papers_branch ON papers (branch, semester)",
            "CREATE INDEX IF NOT EXISTS idx_papers_subject ON papers (subject_code)",
            "CREATE INDEX IF NOT EXISTS idx_log_ts ON upload_log (kind, ts)",
        ]

    def init_schema(self):
        for attempt in range(2):
            try:
                with self.session() as c:
                    for stmt in self._ddl():
                        c.run(stmt)
                    for i, (code, name) in enumerate(ALL_SECTIONS):
                        c.run("INSERT INTO branches (code, name, sort_order) VALUES (?, ?, ?) "
                              "ON CONFLICT (code) DO UPDATE SET name = excluded.name, sort_order = excluded.sort_order",
                              (code, name, i))
                return
            except Exception:
                if attempt:
                    raise
                time.sleep(1.0)  # two workers creating tables at once: just try again
