"""
voting_machine/card_reader.py — MFRC522 NFC card reader integration.

When HARDWARE['nfc_enabled'] is False, uses mock implementation.
"""

import logging
import time

logger = logging.getLogger(__name__)


class VoterCardReader:
    """MFRC522 NFC card reader with mock fallback."""

    def __init__(self, enabled: bool = False):
        self._enabled = enabled
        self._reader = None

        if enabled:
            self._setup_reader()

    def _setup_reader(self):
        try:
            import mfrc522
            self._reader = mfrc522.SimpleMFRC522()
            logger.info("[NFC] MFRC522 initialized")
        except Exception as e:
            logger.warning("[NFC] Reader not available: %s — using mock", e)
            self._enabled = False

    def read_card(self, timeout_seconds: int = 30) -> dict:
        """
        Wait for an NFC card and read its UID.

        Returns {detected: bool, card_uid?: str, card_hash?: str}
        """
        if not self._enabled or self._reader is None:
            logger.info("[NFC] MOCK read_card() → detected=False (no hardware)")
            return {"detected": False}

        start = time.time()
        try:
            logger.info("[NFC] Waiting for card...")
            while time.time() - start < timeout_seconds:
                uid, _ = self._reader.read_no_block()
                if uid is not None:
                    from core.crypto import sha256
                    card_uid = str(uid)
                    card_hash = sha256(card_uid)
                    logger.info("[NFC] Card detected: %s", card_uid[:8] + "...")
                    return {
                        "detected": True,
                        "card_uid": card_uid,
                        "card_hash": card_hash,
                    }
                time.sleep(0.1)
            return {"detected": False}
        except Exception as e:
            logger.error("[NFC] Read error: %s", e)
            return {"detected": False}
