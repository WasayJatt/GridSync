import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from threading import RLock
from typing import Any, Mapping


def _json_default(value: Any):
    if hasattr(value, "value"):
        return value.value
    if hasattr(value, "isoformat"):
        return value.isoformat()
    if hasattr(value, "__dataclass_fields__"):
        from dataclasses import asdict
        return asdict(value)
    raise TypeError(f"Cannot serialize {type(value).__name__}")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class SQLiteStore:
    """Per-node SQLite persistence. Use one database file for each regional node."""

    def __init__(self, path: str | Path = "data/gridsync.sqlite3") -> None:
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).expanduser().resolve().parent.mkdir(parents=True, exist_ok=True)
        self._lock = RLock()
        self._connection = sqlite3.connect(
            self.path, timeout=15, check_same_thread=False
        )
        self._connection.row_factory = sqlite3.Row
        self._connection.execute("PRAGMA foreign_keys = ON")
        self._connection.execute("PRAGMA busy_timeout = 15000")
        if self.path != ":memory:":
            self._connection.execute("PRAGMA journal_mode = WAL")
        self._initialise()

    def _initialise(self) -> None:
        with self._lock, self._connection:
            self._connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS node_state (
                    node_id TEXT PRIMARY KEY,
                    payload_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS transactions (
                    transaction_id TEXT PRIMARY KEY,
                    state TEXT NOT NULL,
                    version INTEGER NOT NULL,
                    payload_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_transactions_state
                    ON transactions(state);
                CREATE TABLE IF NOT EXISTS peer_status (
                    peer_id TEXT PRIMARY KEY,
                    status TEXT NOT NULL,
                    last_seen REAL,
                    payload_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_type TEXT NOT NULL,
                    entity_id TEXT,
                    details_json TEXT NOT NULL,
                    timestamp TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_events_timestamp
                    ON events(timestamp DESC);
                """
            )

    @staticmethod
    def _dump(payload: Mapping[str, Any] | list | tuple) -> str:
        return json.dumps(payload, default=_json_default, separators=(",", ":"), sort_keys=True)

    @staticmethod
    def _load(value: str):
        return json.loads(value)

    def save_node_state(self, node_id: str, payload: Mapping[str, Any]) -> None:
        if not node_id:
            raise ValueError("node_id is required")
        with self._lock, self._connection:
            self._connection.execute(
                """
                INSERT INTO node_state(node_id, payload_json, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(node_id) DO UPDATE SET
                    payload_json = excluded.payload_json,
                    updated_at = excluded.updated_at
                """,
                (node_id, self._dump(payload), _now()),
            )

    def get_node_state(self, node_id: str) -> dict | None:
        with self._lock:
            row = self._connection.execute(
                "SELECT node_id, payload_json, updated_at FROM node_state WHERE node_id = ?",
                (node_id,),
            ).fetchone()
        if row is None:
            return None
        return {
            "node_id": row["node_id"],
            "payload": self._load(row["payload_json"]),
            "updated_at": row["updated_at"],
        }

    def list_node_states(self) -> list[dict]:
        with self._lock:
            rows = self._connection.execute(
                "SELECT node_id, payload_json, updated_at FROM node_state ORDER BY node_id"
            ).fetchall()
        return [
            {
                "node_id": row["node_id"],
                **self._load(row["payload_json"]),
                "updated_at": row["updated_at"],
            }
            for row in rows
        ]

    def save_transaction(
        self,
        transaction_id: str,
        state: str,
        payload: Mapping[str, Any],
        version: int = 1,
    ) -> bool:
        if not transaction_id or not state:
            raise ValueError("transaction_id and state are required")
        if version <= 0:
            raise ValueError("version must be positive")
        now = _now()
        created_at = str(payload.get("created_at", now))
        with self._lock, self._connection:
            cursor = self._connection.execute(
                """
                INSERT INTO transactions(
                    transaction_id, state, version, payload_json, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(transaction_id) DO UPDATE SET
                    state = excluded.state,
                    version = excluded.version,
                    payload_json = excluded.payload_json,
                    updated_at = excluded.updated_at
                WHERE excluded.version > transactions.version
                   OR (
                        excluded.version = transactions.version
                        AND excluded.state = transactions.state
                        AND excluded.payload_json = transactions.payload_json
                   )
                """,
                (transaction_id, state, version, self._dump(payload), created_at, now),
            )
        return cursor.rowcount > 0

    def get_transaction(self, transaction_id: str) -> dict | None:
        with self._lock:
            row = self._connection.execute(
                """
                SELECT transaction_id, state, version, payload_json, created_at, updated_at
                FROM transactions WHERE transaction_id = ?
                """,
                (transaction_id,),
            ).fetchone()
        if row is None:
            return None
        return {
            "transaction_id": row["transaction_id"],
            "state": row["state"],
            "version": row["version"],
            "payload": self._load(row["payload_json"]),
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def list_transactions(self, state: str | None = None, limit: int = 100) -> list[dict]:
        if not 1 <= limit <= 1000:
            raise ValueError("limit must be between 1 and 1000")
        query = (
            "SELECT transaction_id, state, version, payload_json, created_at, updated_at "
            "FROM transactions"
        )
        params: tuple = ()
        if state:
            query += " WHERE state = ?"
            params = (state,)
        query += " ORDER BY updated_at DESC LIMIT ?"
        params += (limit,)
        with self._lock:
            rows = self._connection.execute(query, params).fetchall()
        return [
            {
                "transaction_id": row["transaction_id"],
                "state": row["state"],
                "version": row["version"],
                "payload": self._load(row["payload_json"]),
                "created_at": row["created_at"],
                "updated_at": row["updated_at"],
            }
            for row in rows
        ]

    def save_peer_status(
        self, peer_id: str, status: str, last_seen: float | None = None,
        payload: Mapping[str, Any] | None = None,
    ) -> None:
        if not peer_id or not status:
            raise ValueError("peer_id and status are required")
        with self._lock, self._connection:
            self._connection.execute(
                """
                INSERT INTO peer_status(peer_id, status, last_seen, payload_json, updated_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(peer_id) DO UPDATE SET
                    status = excluded.status,
                    last_seen = excluded.last_seen,
                    payload_json = excluded.payload_json,
                    updated_at = excluded.updated_at
                """,
                (peer_id, status, last_seen, self._dump(payload or {}), _now()),
            )

    def list_peer_status(self) -> list[dict]:
        with self._lock:
            rows = self._connection.execute(
                """
                SELECT peer_id, status, last_seen, payload_json, updated_at
                FROM peer_status ORDER BY peer_id
                """
            ).fetchall()
        return [
            {
                "peer_id": row["peer_id"],
                "status": row["status"],
                "last_seen": row["last_seen"],
                "payload": self._load(row["payload_json"]),
                "updated_at": row["updated_at"],
            }
            for row in rows
        ]

    def append_event(
        self, event_type: str, entity_id: str | None, details: Mapping[str, Any] | None = None,
        timestamp: str | None = None,
    ) -> int:
        if not event_type:
            raise ValueError("event_type is required")
        with self._lock, self._connection:
            cursor = self._connection.execute(
                """
                INSERT INTO events(event_type, entity_id, details_json, timestamp)
                VALUES (?, ?, ?, ?)
                """,
                (event_type, entity_id, self._dump(details or {}), timestamp or _now()),
            )
            return int(cursor.lastrowid)

    def list_events(self, limit: int = 100) -> list[dict]:
        if not 1 <= limit <= 1000:
            raise ValueError("limit must be between 1 and 1000")
        with self._lock:
            rows = self._connection.execute(
                "SELECT id, event_type, entity_id, details_json, timestamp "
                "FROM events ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [
            {
                "id": row["id"],
                "event_type": row["event_type"],
                "entity_id": row["entity_id"],
                "details": self._load(row["details_json"]),
                "timestamp": row["timestamp"],
            }
            for row in rows
        ]

    def close(self) -> None:
        with self._lock:
            self._connection.close()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback) -> None:
        self.close()
