"""
voting_machine/fingerprint.py — AS608 fingerprint sensor integration.

When HARDWARE['fingerprint_enabled'] is False, uses mock implementation.
"""

import logging

logger = logging.getLogger(__name__)


class FingerprintAuth:
    """AS608 fingerprint sensor driver with mock fallback."""

    def __init__(self, port: str = "/dev/ttyAMA0", baud: int = 57600, enabled: bool = False):
        self._enabled = enabled
        self._sensor = None

        if enabled:
            self._setup_sensor(port, baud)

    def _setup_sensor(self, port: str, baud: int):
        try:
            from pyfingerprint.pyfingerprint import PyFingerprint
            self._sensor = PyFingerprint(port, baud, 0xFFFFFFFF, 0x00000000)
            if not self._sensor.verifyPassword():
                raise ValueError("Fingerprint sensor password incorrect")
            logger.info("[Fingerprint] Sensor initialized on %s", port)
        except Exception as e:
            logger.warning("[Fingerprint] Sensor not available: %s — using mock", e)
            self._enabled = False

    def enroll_voter(self, voter_slot: int) -> bool:
        """
        Enroll a voter's fingerprint into the given slot.

        Returns True on success.
        """
        if not self._enabled or self._sensor is None:
            logger.info("[Fingerprint] MOCK enroll_voter(slot=%d) → True", voter_slot)
            return True

        try:
            logger.info("[Fingerprint] Place finger on sensor...")
            while not self._sensor.readImage():
                pass
            self._sensor.convertImage(0x01)
            logger.info("[Fingerprint] Remove and place again...")
            import time
            time.sleep(2)
            while not self._sensor.readImage():
                pass
            self._sensor.convertImage(0x02)
            if self._sensor.compareCharacteristics() == 0:
                logger.warning("[Fingerprint] Fingers do not match")
                return False
            self._sensor.createTemplate()
            self._sensor.storeTemplate(voter_slot)
            logger.info("[Fingerprint] Enrolled at slot %d", voter_slot)
            return True
        except Exception as e:
            logger.error("[Fingerprint] Enroll error: %s", e)
            return False

    def verify_voter(self) -> dict:
        """
        Verify a voter's fingerprint.

        Returns {matched: bool, slot?: int, accuracy?: int, reason?: str}
        """
        if not self._enabled or self._sensor is None:
            logger.info("[Fingerprint] MOCK verify_voter() → matched=True")
            return {"matched": True, "slot": 0, "accuracy": 100}

        try:
            logger.info("[Fingerprint] Place finger on sensor...")
            while not self._sensor.readImage():
                pass
            self._sensor.convertImage(0x01)
            result = self._sensor.searchTemplate()
            position_number = result[0]
            accuracy_score = result[1]

            if position_number == -1:
                return {"matched": False, "reason": "Fingerprint not found"}

            return {
                "matched": True,
                "slot": position_number,
                "accuracy": accuracy_score,
            }
        except Exception as e:
            logger.error("[Fingerprint] Verify error: %s", e)
            return {"matched": False, "reason": str(e)}
