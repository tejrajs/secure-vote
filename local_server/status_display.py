"""
local_server/status_display.py — TFT status screen integration.

Renders server status on a 160x128 ST7735 TFT display.
When HARDWARE['tft_enabled'] is False, logs to console.
"""

import logging

logger = logging.getLogger(__name__)


class ServerStatusDisplay:
    """TFT display driver with console fallback."""

    WIDTH = 160
    HEIGHT = 128

    def __init__(self, enabled: bool = False):
        self._enabled = enabled
        self._display = None

        if enabled:
            self._setup_display()

    def _setup_display(self):
        try:
            import board
            import busio
            import digitalio
            from adafruit_st7735r import ST7735R
            from adafruit_display_text import label

            spi = busio.SPI(clock=board.SCLK, MOSI=board.MOSI)
            cs = digitalio.DigitalInOut(board.CE0)
            dc = digitalio.DigitalInOut(board.D25)
            reset = digitalio.DigitalInOut(board.D24)

            self._display = ST7735R(
                spi, rotation=90, cs=cs, dc=dc, rst=reset,
                width=self.WIDTH, height=self.HEIGHT,
            )
            logger.info("[TFT] ST7735 display initialized")
        except Exception as e:
            logger.warning("[TFT] Display not available: %s — using console fallback", e)
            self._enabled = False

    def update(self, stats: dict):
        """
        Update the status display.

        stats keys: booth_id, total_votes, chain_len, pending, online, valid
        """
        if self._enabled and self._display:
            self._render_display(stats)
        else:
            self._log_status(stats)

    def _log_status(self, stats: dict):
        logger.debug(
            "[TFT] Status: booth=%s votes=%d chain=%d pending=%d online=%s valid=%s",
            stats.get("booth_id", "?"),
            stats.get("total_votes", 0),
            stats.get("chain_len", 0),
            stats.get("pending", 0),
            stats.get("online", False),
            stats.get("valid", True),
        )

    def _render_display(self, stats: dict):
        """Render stats to TFT display using Pillow."""
        try:
            from PIL import Image, ImageDraw, ImageFont

            img = Image.new("RGB", (self.WIDTH, self.HEIGHT), color=(0, 0, 32))
            draw = ImageDraw.Draw(img)

            y = 4
            draw.text((4, y), f"Booth: {stats.get('booth_id', '?')}", fill=(255, 255, 255))
            y += 16
            draw.text((4, y), f"Votes: {stats.get('total_votes', 0)}", fill=(0, 255, 0))
            y += 16
            draw.text((4, y), f"Chain: {stats.get('chain_len', 0)} blks", fill=(200, 200, 200))
            y += 16
            draw.text((4, y), f"Pending: {stats.get('pending', 0)}", fill=(255, 200, 0))
            y += 16

            online_color = (0, 255, 0) if stats.get("online") else (255, 0, 0)
            online_text = "ONLINE" if stats.get("online") else "OFFLINE"
            draw.text((4, y), online_text, fill=online_color)
            y += 16

            valid_color = (0, 255, 0) if stats.get("valid", True) else (255, 0, 0)
            valid_text = "CHAIN OK" if stats.get("valid", True) else "CHAIN ERR"
            draw.text((4, y), valid_text, fill=valid_color)

            # Push to display
            self._display.image(img)
        except Exception as e:
            logger.error("[TFT] Render error: %s", e)
