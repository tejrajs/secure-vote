"""
local_server/sync_manager.py — Background thread managing sync to central server.

Checks connectivity every 30s and syncs pending blocks every 10s when online.
"""

import threading
import time
import logging
import json
from typing import Optional

import requests

from local_server.sync_queue import SyncQueue

logger = logging.getLogger(__name__)


class SyncManager:
    CHECK_INTERVAL = 30   # seconds between connectivity checks
    SYNC_INTERVAL = 10    # seconds between sync attempts when online

    def __init__(
        self,
        central_url: str,
        booth_id: str,
        booth_token: str,
        sync_queue: SyncQueue,
        sealer_pubkey_hex: str = "",
    ):
        self.central_url = central_url.rstrip("/")
        self.booth_id = booth_id
        self.booth_token = booth_token
        self.sync_queue = sync_queue
        self.sealer_pubkey_hex = sealer_pubkey_hex

        self._online = False
        self._running = False
        self._thread: Optional[threading.Thread] = None
        self._last_sync = 0.0

    @property
    def online(self) -> bool:
        return self._online

    def check_connectivity(self) -> bool:
        """Ping central server. Returns True if reachable."""
        try:
            resp = requests.get(
                f"{self.central_url}/api/ping",
                headers={
                    "X-Booth-ID": self.booth_id,
                    "X-Booth-Token": self.booth_token,
                },
                timeout=5,
            )
            return resp.status_code == 200
        except Exception:
            return False

    def sync_pending(self) -> dict:
        """
        Push all unsynced blocks to central server.

        Returns {synced: int, failed: int}
        """
        synced = 0
        failed = 0
        pending = self.sync_queue.get_pending()

        for entry in pending:
            block_data = json.loads(entry["block_data"])
            payload = {
                "booth_id": self.booth_id,
                "sealer_pubkey": self.sealer_pubkey_hex,
                "block": block_data,
            }
            try:
                resp = requests.post(
                    f"{self.central_url}/api/receive_block",
                    json=payload,
                    headers={
                        "X-Booth-ID": self.booth_id,
                        "X-Booth-Token": self.booth_token,
                    },
                    timeout=10,
                )
                if resp.status_code == 200 and resp.json().get("accepted"):
                    self.sync_queue.mark_synced(entry["block_hash"])
                    synced += 1
                    logger.info(
                        f"[SyncManager] Synced block {entry['block_index']} to central"
                    )
                else:
                    error = f"HTTP {resp.status_code}: {resp.text[:200]}"
                    self.sync_queue.mark_failed(entry["block_hash"], error)
                    failed += 1
                    logger.warning(f"[SyncManager] Failed block {entry['block_index']}: {error}")
            except Exception as e:
                self.sync_queue.mark_failed(entry["block_hash"], str(e))
                failed += 1
                logger.error(f"[SyncManager] Error syncing block {entry['block_index']}: {e}")

        return {"synced": synced, "failed": failed}

    def push_full_chain(self, chain_data: list) -> bool:
        """Push complete chain for recovery sync."""
        try:
            resp = requests.post(
                f"{self.central_url}/api/receive_full_chain",
                json={"booth_id": self.booth_id, "chain": chain_data},
                headers={
                    "X-Booth-ID": self.booth_id,
                    "X-Booth-Token": self.booth_token,
                },
                timeout=60,
            )
            return resp.status_code == 200
        except Exception as e:
            logger.error(f"[SyncManager] Full chain push failed: {e}")
            return False

    def _run_loop(self):
        """Background thread: check connectivity and sync pending blocks."""
        logger.info(f"[SyncManager] Starting sync loop for booth {self.booth_id}")
        last_check = 0.0

        while self._running:
            now = time.time()

            # Connectivity check every CHECK_INTERVAL
            if now - last_check >= self.CHECK_INTERVAL:
                was_online = self._online
                self._online = self.check_connectivity()
                last_check = now

                if self._online and not was_online:
                    logger.info("[SyncManager] Back online — starting sync")
                    self.sync_queue.log_event(self.booth_id, "ONLINE", "Connectivity restored")
                elif not self._online and was_online:
                    logger.warning("[SyncManager] Gone offline")
                    self.sync_queue.log_event(self.booth_id, "OFFLINE", "Lost connectivity")

            # Sync when online
            if self._online and self.sync_queue.pending_count() > 0:
                if now - self._last_sync >= self.SYNC_INTERVAL:
                    result = self.sync_pending()
                    self._last_sync = now
                    if result["synced"] > 0 or result["failed"] > 0:
                        logger.info(f"[SyncManager] Sync: {result}")

            time.sleep(1)

    def start(self):
        """Launch the sync manager as a daemon thread."""
        if self._running:
            return
        self._running = True
        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()
        logger.info("[SyncManager] Daemon thread started")

    def stop(self):
        """Stop the background thread."""
        self._running = False

    def status(self) -> dict:
        """Return current sync manager status."""
        return {
            "online": self._online,
            "pending_blocks": self.sync_queue.pending_count(),
            "central_url": self.central_url,
            "booth_id": self.booth_id,
        }
