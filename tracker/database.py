"""SQLite persistence for the first tracker vertical slice."""

from datetime import datetime, timezone
from pathlib import Path
import json
import sqlite3


SCHEMA = """
CREATE TABLE IF NOT EXISTS devices (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    device_id TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'unknown',
    last_seen TEXT,
    firmware_version TEXT,
    protocol_version INTEGER,
    uptime_seconds INTEGER,
    wifi_rssi INTEGER,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS command_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    device_id TEXT NOT NULL,
    command_id TEXT NOT NULL UNIQUE,
    action TEXT NOT NULL,
    parameters_json TEXT NOT NULL,
    response_json TEXT,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL,
    completed_at TEXT
)
"""


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class DeviceRepository:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.initialize()

    def connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path)
        connection.row_factory = sqlite3.Row
        return connection

    def initialize(self) -> None:
        with self.connect() as connection:
            connection.executescript(SCHEMA)
            columns = {
                row[1] for row in connection.execute("PRAGMA table_info(devices)")
            }
            for name, definition in (
                ("uptime_seconds", "INTEGER"),
                ("wifi_rssi", "INTEGER"),
            ):
                if name not in columns:
                    connection.execute(f"ALTER TABLE devices ADD COLUMN {name} {definition}")

    def create(self, device_id: str, name: str, description: str) -> dict:
        created_at = utc_now()
        with self.connect() as connection:
            cursor = connection.execute(
                """
                INSERT INTO devices
                    (device_id, name, description, status, created_at)
                VALUES (?, ?, ?, 'unknown', ?)
                """,
                (device_id, name, description, created_at),
            )
            row = connection.execute(
                "SELECT * FROM devices WHERE id = ?", (cursor.lastrowid,)
            ).fetchone()
        return dict(row)

    def record_heartbeat(self, heartbeat: dict) -> bool:
        device_id = heartbeat.get("device_id")
        if not isinstance(device_id, str) or not device_id:
            return False
        with self.connect() as connection:
            cursor = connection.execute(
                """
                UPDATE devices
                   SET status = 'online',
                       last_seen = ?,
                       firmware_version = COALESCE(?, firmware_version),
                       protocol_version = COALESCE(?, protocol_version),
                       uptime_seconds = ?,
                       wifi_rssi = ?
                 WHERE device_id = ?
                """,
                (
                    utc_now(),
                    heartbeat.get("firmware_version"),
                    heartbeat.get("protocol_version"),
                    heartbeat.get("uptime_seconds"),
                    heartbeat.get("wifi_rssi"),
                    device_id,
                ),
            )
        return cursor.rowcount == 1

    def record_command(
        self, device_id: str, command_id: str, action: str, parameters: dict
    ) -> dict:
        if self.get(device_id) is None:
            raise ValueError("Unknown device")
        with self.connect() as connection:
            cursor = connection.execute(
                """
                INSERT INTO command_history
                    (device_id, command_id, action, parameters_json, status, created_at)
                VALUES (?, ?, ?, ?, 'sent', ?)
                """,
                (device_id, command_id, action, json.dumps(parameters), utc_now()),
            )
            row = connection.execute(
                "SELECT * FROM command_history WHERE id = ?", (cursor.lastrowid,)
            ).fetchone()
        return dict(row)

    def complete_command(self, command_id: str, response: dict) -> bool:
        status = "completed" if response.get("success") is not False else "failed"
        with self.connect() as connection:
            cursor = connection.execute(
                """
                UPDATE command_history
                   SET response_json = ?, status = ?, completed_at = ?
                 WHERE command_id = ?
                """,
                (json.dumps(response), status, utc_now(), command_id),
            )
        return cursor.rowcount == 1

    def list_commands(self, device_id: str, limit: int = 100) -> list[dict]:
        with self.connect() as connection:
            rows = connection.execute(
                """
                SELECT * FROM command_history
                 WHERE device_id = ?
                 ORDER BY id DESC LIMIT ?
                """,
                (device_id, max(1, min(limit, 500))),
            ).fetchall()
        return [dict(row) for row in rows]

    def mark_stale(self, timeout_seconds: int = 90) -> None:
        with self.connect() as connection:
            connection.execute(
                """
                UPDATE devices
                   SET status = 'offline'
                 WHERE status = 'online'
                   AND last_seen IS NOT NULL
                   AND (unixepoch('now') - unixepoch(last_seen)) > ?
                """,
                (timeout_seconds,),
            )

    def list(self) -> list[dict]:
        self.mark_stale()
        with self.connect() as connection:
            rows = connection.execute(
                "SELECT * FROM devices ORDER BY created_at DESC, id DESC"
            ).fetchall()
        return [dict(row) for row in rows]


    def get(self, device_id: str) -> dict | None:
        with self.connect() as connection:
            row = connection.execute(
                "SELECT * FROM devices WHERE device_id = ?", (device_id,)
            ).fetchone()
        return dict(row) if row else None

    def delete(self, device_id: str) -> bool:
        with self.connect() as connection:
            cursor = connection.execute(
                "DELETE FROM devices WHERE device_id = ?", (device_id,)
            )
        return cursor.rowcount == 1
