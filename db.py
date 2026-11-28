"""Database helpers. Everything talks to PostgreSQL (Supabase in production) through here."""
import os
import threading

import psycopg2
import psycopg2.extensions
import psycopg2.extras
from dotenv import load_dotenv

load_dotenv()
psycopg2.extras.register_uuid()  # lets us pass UUID objects directly

# DB_SINGLE_CONNECTION=1 (local demo on PGlite, which serves one connection):
# every caller borrows the same connection in turn; close() hands it back.
_single = None
_single_lock = threading.Lock()


class _Lease:
    def __init__(self, conn):
        self._conn = conn
        self._open = True

    def __getattr__(self, name):
        return getattr(self._conn, name)

    @property
    def closed(self):
        return not self._open

    def close(self):
        if not self._open:
            return
        self._open = False
        try:
            if self._conn.status != psycopg2.extensions.STATUS_READY:
                self._conn.rollback()
        finally:
            _single_lock.release()


# Web requests reuse a few open connections instead of dialing the database each
# time (a new connection to Supabase costs several round trips). DB_POOL_MAX=0 turns it off.
_pool = None
_pool_lock = threading.Lock()
_slots = None  # waits for a free connection instead of failing when all are busy


class _Pooled(_Lease):
    def __init__(self, conn, pool):
        self._conn = conn
        self._open = True
        self._pool = pool

    def close(self):
        if not self._open:
            return
        self._open = False
        broken = bool(self._conn.closed)
        if not broken and self._conn.status != psycopg2.extensions.STATUS_READY:
            try:
                self._conn.rollback()
            except psycopg2.Error:
                broken = True
        try:
            self._pool.putconn(self._conn, close=broken)
        finally:
            _slots.release()


def _get_pool():
    global _pool, _slots
    with _pool_lock:
        if _pool is None:
            from psycopg2.pool import ThreadedConnectionPool
            size = int(os.getenv("DB_POOL_MAX", "8"))
            _pool = ThreadedConnectionPool(0, size, os.environ["DATABASE_URL"])
            _slots = threading.BoundedSemaphore(size)
        return _pool


# Open the configured PostgreSQL connection.
def connect():
    if os.getenv("DB_SINGLE_CONNECTION") == "1":
        global _single
        _single_lock.acquire()
        try:
            if _single is None or _single.closed:
                _single = psycopg2.connect(os.environ["DATABASE_URL"])
        except Exception:
            _single_lock.release()
            raise
        return _Lease(_single)
    if int(os.getenv("DB_POOL_MAX", "8")) > 0:
        pool = _get_pool()
        if not _slots.acquire(timeout=20):
            raise psycopg2.OperationalError("all database connections are busy")
        try:
            conn = pool.getconn()
            if conn.closed:
                pool.putconn(conn, close=True)
                conn = pool.getconn()
        except Exception:
            _slots.release()
            raise
        return _Pooled(conn, pool)
    return psycopg2.connect(os.environ["DATABASE_URL"])


def save_event(cur, e):
    """Store an event. Saving the same event twice is harmless (idempotency_key)."""
    cur.execute(
        "insert into events (id,type,seller_id,correlation_id,idempotency_key,payload) "
        "values (%s,%s,%s,%s,%s,%s) on conflict (idempotency_key) do nothing",
        (e.event_id, e.type, e.seller_id, e.correlation_id,
         e.idempotency_key, e.model_dump_json()),
    )


def next_event(cur):
    """Oldest event nobody has handled yet (locked so two workers can't grab it)."""
    cur.execute(
        "select id, payload from events where processed_at is null "
        "order by created_at limit 1 for update skip locked"
    )
    return cur.fetchone()


# Mark an event as successfully processed.
def mark_done(cur, event_id):
    cur.execute("update events set processed_at = now() where id = %s", (event_id,))
