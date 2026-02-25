"""
voting_machine/receipt_printer.py — Thermal receipt printer integration.

When HARDWARE['printer_enabled'] is False, prints to console.
"""

import logging
import time

logger = logging.getLogger(__name__)


class ReceiptPrinter:
    """Thermal printer with console fallback."""

    def __init__(self, enabled: bool = False, tx_pin: int = 17, rx_pin: int = 27):
        self._enabled = enabled
        self._printer = None

        if enabled:
            self._setup_printer(tx_pin, rx_pin)

    def _setup_printer(self, tx_pin: int, rx_pin: int):
        try:
            # Adafruit thermal printer or Escpos-compatible
            import serial
            self._serial = serial.Serial(
                port="/dev/ttyS0",
                baudrate=19200,
                timeout=1,
            )
            logger.info("[Printer] Thermal printer initialized")
        except Exception as e:
            logger.warning("[Printer] Printer not available: %s — using console fallback", e)
            self._enabled = False

    def _print_line(self, text: str = ""):
        if self._enabled and self._serial:
            try:
                self._serial.write((text + "\n").encode("ascii", errors="replace"))
            except Exception as e:
                logger.error("[Printer] Write error: %s", e)
        else:
            print(f"[RECEIPT] {text}")

    def print_receipt(
        self, receipt: str, candidate: str, booth: str, timestamp: str
    ):
        """Print a voter receipt."""
        self._print_line("=" * 32)
        self._print_line("  SECUREVOTE RECEIPT")
        self._print_line("=" * 32)
        self._print_line(f"  Booth:     {booth}")
        self._print_line(f"  Time:      {timestamp}")
        self._print_line(f"  Candidate: {candidate}")
        self._print_line(f"  Receipt:   {receipt}")
        self._print_line("=" * 32)
        self._print_line("  Keep this receipt to verify")
        self._print_line("  your vote on the public ledger.")
        self._print_line("=" * 32)
        self._print_line("")

    def print_token(self, token: str, voter_id_masked: str):
        """Print a voter token with QR code."""
        self._print_line("=" * 32)
        self._print_line("  VOTER TOKEN")
        self._print_line("=" * 32)
        self._print_line(f"  Voter: {voter_id_masked}")
        self._print_line(f"  Token: {token[:16]}")
        self._print_line(f"         {token[16:]}")
        self._print_line("")
        self._print_line("  Valid for 30 minutes.")
        self._print_line("  Do not share this token.")
        self._print_line("=" * 32)
        self._print_line("")

        # Try to print QR code if qrcode library available
        try:
            import qrcode
            qr = qrcode.QRCode(border=1)
            qr.add_data(token)
            qr.make(fit=True)
            # For thermal printers, we'd need bitmap conversion
            # For now, print ASCII representation
            if not self._enabled:
                qr.print_ascii(invert=True)
        except ImportError:
            pass
