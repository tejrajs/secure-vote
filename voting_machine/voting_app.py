"""
voting_machine/voting_app.py — Voting terminal running on each Raspberry Pi.

Loads or generates Ed25519 machine keypair, connects to local server,
and handles the vote submission flow.

Run with --register to register the machine with the local server.
"""

import os
import sys
import json
import time
import argparse
import logging
import getpass

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import requests

from config import Config
from core.crypto import (
    load_or_generate_private_key,
    public_key_to_hex,
    sign_data,
    sha256,
)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

LOCAL_SERVER = f"http://{Config.LOCAL_SERVER_HOST if Config.LOCAL_SERVER_HOST != '0.0.0.0' else '127.0.0.1'}:{Config.LOCAL_SERVER_PORT}"

MACHINE_ID = os.environ.get("MACHINE_ID", "MACHINE_1A")
MACHINE_KEY_PATH = f"keys/machine_{MACHINE_ID}.pem"

# ─── Load Machine Key ─────────────────────────────────────────────────────────
os.makedirs("keys", exist_ok=True)
machine_private_key = load_or_generate_private_key(MACHINE_KEY_PATH)
machine_pubkey_hex = public_key_to_hex(machine_private_key.public_key())
logger.info(f"[VotingMachine] Machine ID: {MACHINE_ID}")
logger.info(f"[VotingMachine] Public key: {machine_pubkey_hex[:16]}...")


def fetch_candidates() -> dict:
    """Fetch candidate list from local server."""
    try:
        resp = requests.get(f"{LOCAL_SERVER}/api/candidates", timeout=5)
        if resp.status_code == 200:
            return resp.json().get("candidates", {})
    except Exception as e:
        logger.error(f"[VotingMachine] Failed to fetch candidates: {e}")
    return Config.CANDIDATES  # Fallback to local config


def sign_vote(token: str, candidate_id: str) -> dict:
    """
    Build and sign the vote payload.

    Machine signs: {candidate_id, booth_id, machine_id, timestamp, token_hash}
    """
    timestamp = time.time()
    token_hash = sha256(token)

    sign_payload = {
        "voter_hash": "",  # Will be set by server after token consumption
        "candidate_id": candidate_id,
        "booth_id": Config.BOOTH_ID,
        "machine_id": MACHINE_ID,
        "timestamp": timestamp,
    }
    machine_sig = sign_data(machine_private_key, sign_payload)

    return {
        "token": token,
        "machine_id": MACHINE_ID,
        "candidate_id": candidate_id,
        "timestamp": timestamp,
        "machine_sig": machine_sig,
        "token_hash": token_hash,
    }


def submit_vote(token: str, candidate_id: str) -> dict:
    """Submit signed vote to local server."""
    vote_payload = sign_vote(token, candidate_id)

    try:
        resp = requests.post(
            f"{LOCAL_SERVER}/api/submit_vote",
            json=vote_payload,
            timeout=10,
        )
        return {"status_code": resp.status_code, "data": resp.json()}
    except Exception as e:
        return {"status_code": 0, "data": {"error": str(e)}}


def register_machine():
    """Register this machine with the local server."""
    admin_secret = getpass.getpass("Admin secret: ")

    print(f"\nRegistering machine {MACHINE_ID}...")
    print(f"Public key: {machine_pubkey_hex}")

    try:
        resp = requests.post(
            f"{LOCAL_SERVER}/api/admin/register_machine",
            json={"machine_id": MACHINE_ID, "pubkey_hex": machine_pubkey_hex},
            headers={"X-Admin-Secret": admin_secret},
            timeout=10,
        )
        data = resp.json()
        if resp.status_code == 200:
            print(f"Machine registered successfully: {data}")
        else:
            print(f"Registration failed: {data}")
    except Exception as e:
        print(f"Error: {e}")


def run_terminal():
    """Interactive voting terminal (CLI mode for testing)."""
    candidates = fetch_candidates()
    print("\n" + "=" * 50)
    print(f"  SecureVote — Booth: {Config.BOOTH_ID}")
    print(f"  Machine: {MACHINE_ID}")
    print("=" * 50)

    while True:
        print("\n[1] Cast Vote")
        print("[2] Show Machine Info")
        print("[Q] Quit")
        choice = input("\nChoice: ").strip().upper()

        if choice == "Q":
            break
        elif choice == "2":
            print(f"\nMachine ID: {MACHINE_ID}")
            print(f"Public Key: {machine_pubkey_hex}")
            print(f"Local Server: {LOCAL_SERVER}")
        elif choice == "1":
            token = input("Enter voter token: ").strip()
            if not token:
                print("No token provided.")
                continue

            print("\nCandidates:")
            for cid, name in candidates.items():
                print(f"  {cid}: {name}")

            candidate_id = input("Select candidate ID: ").strip()
            if candidate_id not in candidates:
                print("Invalid candidate.")
                continue

            print(f"\nConfirm vote for {candidates[candidate_id]}? [y/N]")
            confirm = input().strip().lower()
            if confirm != "y":
                print("Vote cancelled.")
                continue

            result = submit_vote(token, candidate_id)
            if result["status_code"] == 200:
                data = result["data"]
                print(f"\nVote accepted!")
                print(f"Receipt: {data.get('receipt', 'N/A')}")
                if data.get("block_sealed"):
                    print(f"Block sealed: #{data.get('block_index')}")
            else:
                print(f"\nVote rejected: {result['data'].get('error', 'Unknown error')}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="SecureVote Machine")
    parser.add_argument("--register", action="store_true", help="Register machine with local server")
    args = parser.parse_args()

    if args.register:
        register_machine()
    else:
        run_terminal()
