"""Real-PostgreSQL test harness: a throwaway PGlite server (tools/pglite).

PGlite serves one connection at a time, so the app, worker and test share one
connection. `DbTestCase` rebuilds the schema from db/schema.sql + migrations for
every test and patches every `connect()` in the app to return that connection.
Needs Node.js and `npm ci` in tools/pglite. Tests skip if either is missing.
"""
import atexit
import os
import shutil
import socket
import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch

import psycopg2
import psycopg2.extras

ROOT = Path(__file__).resolve().parent.parent
SERVER = ROOT / "tools" / "pglite" / "server.mjs"
_server = None
_port = None
_conn = None
_skip_reason = None

psycopg2.extras.register_uuid()


def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _start():
    global _server, _port, _skip_reason
    if _server or _skip_reason:
        return
    if not shutil.which("node"):
        _skip_reason = "Node.js not installed"
        return
    if not (ROOT / "tools" / "pglite" / "node_modules").is_dir():
        _skip_reason = "run `npm ci` in tools/pglite"
        return
    _port = _free_port()
    env = dict(os.environ, PGLITE_PORT=str(_port))
    _server = subprocess.Popen(["node", str(SERVER)], stdin=subprocess.PIPE,
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                               env=env, text=True)
    line = _server.stdout.readline()
    if "PGLITE_READY" not in line:
        _skip_reason = "PGlite did not start"
        _server = None
    atexit.register(_stop)


def _stop():
    global _server, _conn
    if _conn is not None and not _conn.closed:
        _conn.close()
    if _server is not None:
        try:
            _server.stdin.close()
            _server.wait(timeout=10)
        except Exception:
            _server.kill()
        _server = None


class SharedConnection:
    """Wraps the single connection; close() is ignored so app code can 'close' it."""

    def __init__(self, conn):
        self._conn = conn

    def __getattr__(self, name):
        return getattr(self._conn, name)

    def close(self):
        if self._conn.status != psycopg2.extensions.STATUS_READY:
            self._conn.rollback()

    @property
    def closed(self):
        return False


def raw_connection():
    global _conn
    _start()
    if _skip_reason:
        raise unittest.SkipTest(_skip_reason)
    if _conn is None or _conn.closed:
        _conn = psycopg2.connect(host="127.0.0.1", port=_port, user="postgres",
                                 dbname="postgres", sslmode="disable")
    return _conn


def reset_schema(conn):
    """Drop everything and build a fresh database the way a new deployment would."""
    cur = conn.cursor()
    cur.execute("drop schema if exists public cascade; create schema public;")
    cur.execute("drop extension if exists vector")
    cur.execute("drop type if exists order_status, risk_level cascade")
    cur.execute((ROOT / "db" / "schema.sql").read_text(encoding="utf-8"))
    cur.execute("create table schema_migrations (filename text primary key, "
                "applied_at timestamptz not null default now())")
    for path in sorted((ROOT / "migrations").glob("*.sql")):
        cur.execute(path.read_text(encoding="utf-8"))
        cur.execute("insert into schema_migrations (filename) values (%s)", (path.name,))
    conn.commit()
    cur.close()


# Modules that imported `connect` by name and must use the test connection.
CONNECT_TARGETS = ("db.connect", "web_gateway.connect", "worker.connect")


class DbTestCase(unittest.TestCase):
    """Each test gets an empty, fully migrated database."""

    def setUp(self):
        raw = raw_connection()
        reset_schema(raw)
        self.conn = SharedConnection(raw)
        self._patches = []
        for target in CONNECT_TARGETS:
            module = target.rsplit(".", 1)[0]
            try:
                __import__(module)
            except Exception:
                continue
            p = patch(target, lambda: self.conn)
            p.start()
            self._patches.append(p)

    def tearDown(self):
        for p in self._patches:
            p.stop()
        if self.conn._conn.status != psycopg2.extensions.STATUS_READY:
            self.conn._conn.rollback()

    # Run one SQL statement on the shared connection and return all rows.
    def q(self, sql, params=None):
        cur = self.conn.cursor()
        try:
            cur.execute(sql, params)
            rows = cur.fetchall() if cur.description else []
            self.conn.commit()
            return rows
        finally:
            cur.close()

    def q1(self, sql, params=None):
        rows = self.q(sql, params)
        return rows[0] if rows else None

    # Process every queued event, like worker.py would, until the queue is empty.
    def drain(self, limit=500):
        import worker
        for _ in range(limit):
            if not worker.process_one(self.conn):
                errors = self.q("select type,last_error from events where last_error is not null")
                if errors:
                    raise AssertionError(f"handlers failed: {errors}")
                return
        raise AssertionError("event queue did not drain")
