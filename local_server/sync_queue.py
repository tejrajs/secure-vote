"""
local_server/sync_queue.py — SQLite offline block buffer for sync.

Queues sealed blocks that need to be sent to the central server.
Survives reboots and network outages.
"""

import sqlite3
import json
import time
from typing import List, Optional


class SyncQueue:
    """SQLite-backed queue for blocks awaiting sync to central server."""

    def __init__(self, db_path: str):
        self.db_path = db_path
        self._init_db()

    def _get_conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self):
        with self._get_conn() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS sync_queue (
                    id          INTEGER PRIMARY KEY AUTOINCREMENT,
                    booth_id    TEXT NOT NULL,
                    block_index INTEGER NOT NULL,
                    block_hash  TEXT NOT NULL UNIQUE,
                    block_data  TEXT NOT NULL,
                    queued_at   REAL NOT NULL,
                    synced      INTEGER DEFAULT 0,
                    synced_at   REAL,
                    retry_count INTEGER DEFAULT 0,
                    last_error  TEXT
                );

                CREATE TABLE IF NOT EXISTS sync_log (
                    id         INTEGER PRIMARY KEY AUTOINCREMENT,
                    booth_id   TEXT,
                    event      TEXT,
                    detail     TEXT,
                    created_at REAL
                );
            """)

    def enqueue(self, booth_id: str, block_index: int, block_hash: str, block_data: dict):
        """Add a block to the sync queue."""
        with self._get_conn() as conn:
            conn.execute(
                """INSERT OR IGNORE INTO sync_queue
                   (booth_id, block_index, block_hash, block_data, queued_at)
                   VALUES (?, ?, ?, ?, ?)""",
                (booth_id, block_index, block_hash, json.dumps(block_data), time.time()),
            )

    def get_pending(self, limit: int = 50) -> List[dict]:
        """Get unsynced blocks ordered by block_index."""
        with self._get_conn() as conn:
            rows = conn.execute(
                """SELECT * FROM sync_queue
                   WHERE synced = 0
                   ORDER BY block_index ASC
                   LIMIT ?""",
                (limit,),
            ).fetchall()
        return [dict(row) for row in rows]

    def mark_synced(self, block_hash: str):
        """Mark a block as successfully synced."""
        with self._get_conn() as conn:
            conn.execute(
                "UPDATE sync_queue SET synced = 1, synced_at = ? WHERE block_hash = ?",
                (time.time(), block_hash),
            )

    def mark_failed(self, block_hash: str, error: str):
        """Increment retry count and store error message."""
        with self._get_conn() as conn:
            conn.execute(
                """UPDATE sync_queue
                   SET retry_count = retry_count + 1, last_error = ?
                   WHERE block_hash = ?""",
                (error, block_hash),
            )

    def pending_count(self) -> int:
        """Return number of unsynced blocks."""
        with self._get_conn() as conn:
            return conn.execute(
                "SELECT COUNT(*) FROM sync_queue WHERE synced = 0"
            ).fetchone()[0]

    def log_event(self, booth_id: str, event: str, detail: str = ""):
        """Write an entry to the sync log."""
        with self._get_conn() as conn:
            conn.execute(
                "INSERT INTO sync_log (booth_id, event, detail, created_at) VALUES (?, ?, ?, ?)",
                (booth_id, event, detail, time.time()),
            )
