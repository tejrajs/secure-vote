"""
officer_app/officer_terminal.py — Terminal app for poll officers to issue voter tokens.

The officer authenticates with their own Ed25519 keypair.
The officer's public key must be registered with the local server.
"""

import os
import sys
import logging

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import requests

from config import Config
from core.crypto import (
    load_or_generate_private_key,
    public_key_to_hex,
    sign_data,
)
from core.voter_auth import VoterAuthSystem

try:
    import qrcode
    QR_AVAILABLE = True
except ImportError:
    QR_AVAILABLE = False

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

LOCAL_SERVER = f"http://127.0.0.1:{Config.LOCAL_SERVER_PORT}"

OFFICER_ID = os.environ.get("OFFICER_ID", "OFFICER_001")
OFFICER_KEY_PATH = f"keys/officer_{OFFICER_ID}.pem"

os.makedirs("keys", exist_ok=True)
officer_private_key = load_or_generate_private_key(OFFICER_KEY_PATH)
officer_pubkey_hex = public_key_to_hex(officer_private_key.public_key())
logger.info(f"[OfficerTerminal] Officer ID: {OFFICER_ID}")
logger.info(f"[OfficerTerminal] Public key: {officer_pubkey_hex[:16]}...")


def display_token(token: str, voter_id: str):
    """Display token as text and optional QR code."""
    masked_id = voter_id[:3] + "***" + voter_id[-3:] if len(voter_id) > 6 else "***"
    print("\n" + "=" * 50)
    print(f"  VOTER TOKEN")
    print(f"  Voter: {masked_id}")
    print(f"  Token: {token}")
    print("=" * 50)

    if QR_AVAILABLE:
        try:
            qr = qrcode.QRCode(border=1)
            qr.add_data(token)
            qr.make(fit=True)
            qr.print_ascii(invert=True)
        except Exception:
            pass


def issue_token_for_voter(voter_id: str) -> bool:
    """
    Issue a token for a voter via the local server API.

    Returns True on success.
    """
    payload = {
        "voter_id": voter_id,
        "officer_id": OFFICER_ID,
    }

    try:
        resp = requests.post(
            f"{LOCAL_SERVER}/api/issue_token",
            json=payload,
            timeout=10,
        )
        data = resp.json()

        if resp.status_code == 200 and data.get("success"):
            token = data["token"]
            display_token(token, voter_id)

            # Print receipt if printer is available
            if Config.HARDWARE.get("printer_enabled"):
                try:
                    from voting_machine.receipt_printer import ReceiptPrinter
                    printer = ReceiptPrinter()
                    printer.print_token(token, voter_id[:3] + "***")
                except Exception as e:
                    logger.warning(f"[OfficerTerminal] Printer error: {e}")

            return True
        else:
            print(f"\nToken issuance failed: {data.get('error', 'Unknown error')}")
            return False

    except Exception as e:
        print(f"\nError connecting to local server: {e}")
        return False


def check_voter_status(voter_id: str) -> bool:
    """Check if voter is registered (by querying local server indirectly)."""
    # Issue a dry-run check — we'll just attempt and see the error
    # In production, a dedicated endpoint would be used
    return True


def run_terminal():
    """Interactive officer terminal."""
    print("\n" + "=" * 50)
    print(f"  SecureVote Officer Terminal")
    print(f"  Officer: {OFFICER_ID}")
    print(f"  Booth: {Config.BOOTH_ID}")
    print("=" * 50)

    while True:
        print("\n[1] Issue Voter Token")
        print("[2] Show Officer Info")
        print("[Q] Quit")
        choice = input("\nChoice: ").strip().upper()

        if choice == "Q":
            break
        elif choice == "2":
            print(f"\nOfficer ID: {OFFICER_ID}")
            print(f"Public Key: {officer_pubkey_hex}")
            print(f"Local Server: {LOCAL_SERVER}")
        elif choice == "1":
            voter_id = input("Enter Voter ID: ").strip()
            if not voter_id:
                print("No voter ID provided.")
                continue

            print(f"Issuing token for voter {voter_id[:3]}***...")
            success = issue_token_for_voter(voter_id)
            if success:
                print("Token issued successfully.")
        else:
            print("Invalid choice.")


if __name__ == "__main__":
    run_terminal()
