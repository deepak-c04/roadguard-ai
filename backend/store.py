import json
import os
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any

DB_PATH = os.getenv("ROADGUARD_DB_PATH", str(Path(__file__).resolve().parent.parent / "roadguard.db"))


def connect() -> sqlite3.Connection:
    connection = sqlite3.connect(DB_PATH, timeout=8)
    connection.row_factory = sqlite3.Row
    return connection


def initialize() -> None:
    with closing(connect()) as db:
        with db:
            db.execute("""CREATE TABLE IF NOT EXISTS incidents (
                id TEXT PRIMARY KEY, created_at TEXT NOT NULL, payload TEXT NOT NULL
            )""")


def save(incident: dict[str, Any]) -> None:
    with closing(connect()) as db:
        with db:
            db.execute("INSERT INTO incidents (id, created_at, payload) VALUES (?, ?, ?) "
                       "ON CONFLICT(id) DO UPDATE SET payload=excluded.payload",
                       (incident["id"], incident["created_at"], json.dumps(incident)))


def get(incident_id: str) -> dict[str, Any] | None:
    with closing(connect()) as db:
        row = db.execute("SELECT payload FROM incidents WHERE id=?", (incident_id,)).fetchone()
    return json.loads(row["payload"]) if row else None


def all_incidents() -> list[dict[str, Any]]:
    with closing(connect()) as db:
        rows = db.execute("SELECT payload FROM incidents ORDER BY created_at DESC LIMIT 50").fetchall()
    return [json.loads(row["payload"]) for row in rows]
