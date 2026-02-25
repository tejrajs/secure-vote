"""
local_server/status_leds.py — GPIO status LED controller.

When HARDWARE['leds_enabled'] is False, logs to console instead.
"""

import logging

logger = logging.getLogger(__name__)


class StatusLEDs:
    PINS = {
        "server_online": 17,
        "chain_valid": 27,
        "central_sync": 22,
        "vote_in_progress": 23,
        "error": 24,
    }

    def __init__(self, enabled: bool = False):
        self._enabled = enabled
        self._gpio = None
        self._states = {name: False for name in self.PINS}

        if enabled:
            self._setup_gpio()

    def _setup_gpio(self):
        try:
            import RPi.GPIO as GPIO
            self._gpio = GPIO
            GPIO.setmode(GPIO.BCM)
            for pin in self.PINS.values():
                GPIO.setup(pin, GPIO.OUT, initial=GPIO.LOW)
            logger.info("[StatusLEDs] GPIO initialized")
        except ImportError:
            logger.warning("[StatusLEDs] RPi.GPIO not available — falling back to mock")
            self._enabled = False

    def set(self, name: str, state: bool):
        """Set a named LED on or off."""
        self._states[name] = state
        if self._enabled and self._gpio and name in self.PINS:
            import RPi.GPIO as GPIO
            self._gpio.output(self.PINS[name], GPIO.HIGH if state else GPIO.LOW)
        else:
            logger.debug(f"[LED] {name} -> {'ON' if state else 'OFF'}")

    def startup_sequence(self):
        """Flash all LEDs in sequence on startup."""
        for name in self.PINS:
            self.set(name, True)
        import time
        time.sleep(0.5)
        for name in self.PINS:
            self.set(name, False)

    def cleanup(self):
        """Release GPIO resources."""
        if self._enabled and self._gpio:
            self._gpio.cleanup()
            logger.info("[StatusLEDs] GPIO cleaned up")
