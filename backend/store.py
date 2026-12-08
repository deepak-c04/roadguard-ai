"""Local SQLite storage and serverless Neon/Postgres storage."""
import hashlib
import json
import os
import sqlite3
import threading
import time
from contextlib import closing, contextmanager
from pathlib import Path
from typing import Any

DB_PATH = os.getenv("ROADGUARD_DB_PATH", str(Path(__file__).resolve().parent.parent / "roadguard.db"))
MIGRATION = Path(__file__).resolve().parent / "migrations" / "001_neon.sql"
_LOCAL_LOCKS = tuple(threading.RLock() for _ in range(64))


class StoreUnavailable(RuntimeError):
    pass


@contextmanager
def transaction_lock(key: str):
    """Serialize a short state transition across requests, including Neon instances."""
    if using_postgres():
        with _postgres_connect() as db:
            try:
                db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (key,))
            except Exception as exc:
                raise StoreUnavailable(f"Neon state lock failed: {type(exc).__name__}") from exc
            yield
        return
    if os.getenv("VERCEL"):
        raise StoreUnavailable("DATABASE_URL is required for hosted state locks")
    lock = _LOCAL_LOCKS[int(hashlib.sha256(key.encode()).hexdigest()[:8], 16) % len(_LOCAL_LOCKS)]
    with lock:
        yield


def report_fingerprint_lock(fingerprint: str):
    return transaction_lock(f"report:{fingerprint}")


def incident_action_lock(incident_id: str):
    return transaction_lock(f"incident:{incident_id}")


def _database_url() -> str | None:
    return os.getenv("DATABASE_URL") or None


def _postgres_connect():
    url = _database_url()
    if not url:
        raise StoreUnavailable("DATABASE_URL is required for hosted persistence")
    try:
        import psycopg
        from psycopg.rows import dict_row
        return psycopg.connect(url, row_factory=dict_row, connect_timeout=5)
    except Exception as exc:
        raise StoreUnavailable(f"Neon/Postgres is unavailable: {type(exc).__name__}") from exc


def _sqlite_connect() -> sqlite3.Connection:
    connection = sqlite3.connect(DB_PATH, timeout=8)
    connection.row_factory = sqlite3.Row
    return connection


def using_postgres() -> bool:
    return bool(_database_url())


def initialize() -> None:
    if using_postgres():
        try:
            with _postgres_connect() as db:
                # Multiple serverless cold starts may initialize together. A
                # transaction-scoped lock prevents concurrent CREATE INDEX
                # catalog races while keeping repeat startup migrations safe.
                db.execute(
                    "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                    ("roadguard:neon-schema",),
                )
                for statement in MIGRATION.read_text(encoding="utf-8").split(";"):
                    if statement.strip():
                        db.execute(statement)
        except StoreUnavailable:
            raise
        except Exception as exc:
            raise StoreUnavailable(f"Neon schema initialization failed: {type(exc).__name__}") from exc
        return
    if os.getenv("VERCEL"):
        raise StoreUnavailable("DATABASE_URL is required on Vercel; SQLite fallback is disabled")
    with closing(_sqlite_connect()) as db:
        with db:
            db.execute("CREATE TABLE IF NOT EXISTS incidents (id TEXT PRIMARY KEY, created_at TEXT NOT NULL, payload TEXT NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS roadguard_rate_limits (bucket TEXT PRIMARY KEY, window_start INTEGER NOT NULL, hits INTEGER NOT NULL)")


def _merge_duplicate_receipts(incident: dict[str, Any], previous: dict[str, Any]) -> None:
    incident["duplicate_report_count"] = max(int(incident.get("duplicate_report_count", 0)), int(previous.get("duplicate_report_count", 0)))
    old_receipts = [step for step in previous.get("trace", []) if step.get("kind") == "duplicate intake gate"]
    trace = incident.setdefault("trace", [])
    known = {step.get("id") for step in trace}
    trace.extend(step for step in old_receipts if step.get("id") not in known)


def save(incident: dict[str, Any]) -> None:
    if using_postgres():
        try:
            with _postgres_connect() as db:
                previous = db.execute("SELECT payload FROM roadguard_incidents WHERE id=%s FOR UPDATE", (incident["id"],)).fetchone()
                if previous:
                    _merge_duplicate_receipts(incident, _decode_payload(previous["payload"]))
                payload = json.dumps(incident, ensure_ascii=False)
                db.execute(
                    "INSERT INTO roadguard_incidents (id, created_at, payload) VALUES (%s, %s, %s::jsonb) "
                    "ON CONFLICT (id) DO UPDATE SET created_at=EXCLUDED.created_at, payload=EXCLUDED.payload",
                    (incident["id"], incident["created_at"], payload),
                )
        except StoreUnavailable:
            raise
        except Exception as exc:
            raise StoreUnavailable(f"Neon incident write failed: {type(exc).__name__}") from exc
        return
    if os.getenv("VERCEL"):
        raise StoreUnavailable("DATABASE_URL is required on Vercel; SQLite fallback is disabled")
    with closing(_sqlite_connect()) as db:
        with db:
            db.execute("BEGIN IMMEDIATE")
            previous = db.execute("SELECT payload FROM incidents WHERE id=?", (incident["id"],)).fetchone()
            if previous:
                _merge_duplicate_receipts(incident, _decode_payload(previous["payload"]))
            payload = json.dumps(incident, ensure_ascii=False)
            db.execute("INSERT INTO incidents (id, created_at, payload) VALUES (?, ?, ?) ON CONFLICT(id) DO UPDATE SET created_at=excluded.created_at, payload=excluded.payload",
                       (incident["id"], incident["created_at"], payload))


def _decode_payload(value: Any) -> dict[str, Any]:
    return json.loads(value) if isinstance(value, str) else value


def get(incident_id: str) -> dict[str, Any] | None:
    if using_postgres():
        try:
            with _postgres_connect() as db:
                row = db.execute("SELECT payload FROM roadguard_incidents WHERE id=%s", (incident_id,)).fetchone()
        except StoreUnavailable:
            raise
        except Exception as exc:
            raise StoreUnavailable(f"Neon incident read failed: {type(exc).__name__}") from exc
        return _decode_payload(row["payload"]) if row else None
    if os.getenv("VERCEL"):
        raise StoreUnavailable("DATABASE_URL is required on Vercel; SQLite fallback is disabled")
    with closing(_sqlite_connect()) as db:
        row = db.execute("SELECT payload FROM incidents WHERE id=?", (incident_id,)).fetchone()
    return _decode_payload(row["payload"]) if row else None


def all_incidents() -> list[dict[str, Any]]:
    if using_postgres():
        try:
            with _postgres_connect() as db:
                rows = db.execute("SELECT payload FROM roadguard_incidents ORDER BY created_at DESC LIMIT 50").fetchall()
        except StoreUnavailable:
            raise
        except Exception as exc:
            raise StoreUnavailable(f"Neon incident query failed: {type(exc).__name__}") from exc
        return [_decode_payload(row["payload"]) for row in rows]
    if os.getenv("VERCEL"):
        raise StoreUnavailable("DATABASE_URL is required on Vercel; SQLite fallback is disabled")
    with closing(_sqlite_connect()) as db:
        rows = db.execute("SELECT payload FROM incidents ORDER BY created_at DESC LIMIT 50").fetchall()
    return [_decode_payload(row["payload"]) for row in rows]


def _bucket_key(lane: str, client_id: str | None) -> str:
    if client_id is None:
        return f"{lane}:global"
    digest = hashlib.sha256(client_id.encode("utf-8", "replace")).hexdigest()[:24]
    return f"{lane}:client:{digest}"


def consume_quota(lane: str, client_id: str, *, limit: int, window_seconds: int, now: int | None = None) -> bool:
    """Atomically consume a global and hashed-caller quota in shared storage."""
    if limit < 1 or window_seconds < 1:
        raise ValueError("Quota limits and windows must be positive")
    timestamp = int(time.time()) if now is None else now
    window_start = timestamp // window_seconds * window_seconds
    keys = (_bucket_key(lane, None), _bucket_key(lane, client_id))
    if using_postgres():
        try:
            with _postgres_connect() as db:
                for key in keys:
                    row = db.execute(
                        "INSERT INTO roadguard_rate_limits (bucket, window_start, hits) VALUES (%s, %s, 1) "
                        "ON CONFLICT (bucket) DO UPDATE SET window_start=EXCLUDED.window_start, "
                        "hits=CASE WHEN roadguard_rate_limits.window_start=EXCLUDED.window_start "
                        "THEN roadguard_rate_limits.hits+1 ELSE 1 END "
                        "WHERE roadguard_rate_limits.window_start<>EXCLUDED.window_start OR roadguard_rate_limits.hits<%s "
                        "RETURNING hits", (key, window_start, limit),
                    ).fetchone()
                    if row is None:
                        return False
            return True
        except StoreUnavailable:
            raise
        except Exception as exc:
            raise StoreUnavailable(f"Neon quota check failed: {type(exc).__name__}") from exc
    if os.getenv("VERCEL"):
        raise StoreUnavailable("DATABASE_URL is required for hosted request quotas")
    try:
        with closing(_sqlite_connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            for key in keys:
                row = db.execute(
                    "INSERT INTO roadguard_rate_limits (bucket, window_start, hits) VALUES (?, ?, 1) "
                    "ON CONFLICT(bucket) DO UPDATE SET window_start=excluded.window_start, "
                    "hits=CASE WHEN roadguard_rate_limits.window_start=excluded.window_start "
                    "THEN roadguard_rate_limits.hits+1 ELSE 1 END "
                    "WHERE roadguard_rate_limits.window_start<>excluded.window_start OR roadguard_rate_limits.hits<? "
                    "RETURNING hits", (key, window_start, limit),
                ).fetchone()
                if row is None:
                    db.rollback()
                    return False
            db.commit()
        return True
    except sqlite3.Error as exc:
        raise StoreUnavailable(f"SQLite quota check failed: {type(exc).__name__}") from exc
