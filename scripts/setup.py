"""
scripts/setup.py — Pre-election key generation and registration.

Generates keypairs for sealer, officers, and machines.
Registers them with the local server (if running).

If the local server is not yet running, key generation still completes
successfully. Any failed registration steps are collected and printed
at the end as curl commands you can run once the server is up.
"""

import os
import sys
import json
import getpass

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import requests

from config import Config
from core.crypto import (
    load_or_generate_private_key,
    public_key_to_hex,
)

LOCAL_SERVER = f"http://127.0.0.1:{Config.LOCAL_SERVER_PORT}"

# Collects registration steps that failed due to server being unreachable,
# so we can print retry instructions at the end.
_pending_registrations: list[str] = []


def check_server_reachable() -> bool:
    """Return True if the local server is reachable."""
    try:
        resp = requests.get(f"{LOCAL_SERVER}/api/candidates", timeout=5)
        return resp.status_code == 200
    except (requests.exceptions.ConnectionError, requests.exceptions.Timeout):
        return False


def get_admin_secret() -> str:
    return getpass.getpass("Admin secret: ")


def setup_sealer():
    """Generate or load sealer keypair (always offline — no server needed)."""
    print("\n[Setup] Generating sealer keypair...")
    os.makedirs("keys", exist_ok=True)
    priv = load_or_generate_private_key(Config.LOCAL_SEALER_KEY_PATH)
    pub_hex = public_key_to_hex(priv.public_key())
    print(f"  Sealer public key: {pub_hex[:16]}...")
    return priv, pub_hex


def setup_officer(officer_id: str, officer_name: str, admin_secret: str):
    """Generate officer keypair and register with local server."""
    key_path = f"keys/officer_{officer_id}.pem"
    os.makedirs("keys", exist_ok=True)
    priv = load_or_generate_private_key(key_path)
    pub_hex = public_key_to_hex(priv.public_key())
    print(f"\n[Setup] Registering officer {officer_id} (key: {pub_hex[:16]}...)...")

    payload = {"officer_id": officer_id, "pubkey_hex": pub_hex, "name": officer_name}
    try:
        resp = requests.post(
            f"{LOCAL_SERVER}/api/admin/register_officer",
            json=payload,
            headers={"X-Admin-Secret": admin_secret},
            timeout=10,
        )
        if resp.status_code == 200:
            print(f"  Officer {officer_id} registered successfully.")
        else:
            print(f"  Registration failed (HTTP {resp.status_code}): {resp.json()}")
    except (requests.exceptions.ConnectionError, requests.exceptions.Timeout) as e:
        print(f"  Server unreachable — key generated locally. Register later with:")
        curl = (
            f"  curl -s -X POST {LOCAL_SERVER}/api/admin/register_officer \\\n"
            f"    -H 'Content-Type: application/json' \\\n"
            f"    -H 'X-Admin-Secret: <your_admin_secret>' \\\n"
            f"    -d '{json.dumps(payload)}'"
        )
        print(curl)
        _pending_registrations.append(f"Officer {officer_id}:\n{curl}")


def setup_machine(machine_id: str, admin_secret: str):
    """Generate machine keypair and register with local server."""
    key_path = f"keys/machine_{machine_id}.pem"
    os.makedirs("keys", exist_ok=True)
    priv = load_or_generate_private_key(key_path)
    pub_hex = public_key_to_hex(priv.public_key())
    print(f"\n[Setup] Registering machine {machine_id} (key: {pub_hex[:16]}...)...")

    payload = {"machine_id": machine_id, "pubkey_hex": pub_hex}
    try:
        resp = requests.post(
            f"{LOCAL_SERVER}/api/admin/register_machine",
            json=payload,
            headers={"X-Admin-Secret": admin_secret},
            timeout=10,
        )
        if resp.status_code == 200:
            print(f"  Machine {machine_id} registered successfully.")
        else:
            print(f"  Registration failed (HTTP {resp.status_code}): {resp.json()}")
    except (requests.exceptions.ConnectionError, requests.exceptions.Timeout) as e:
        print(f"  Server unreachable — key generated locally. Register later with:")
        curl = (
            f"  curl -s -X POST {LOCAL_SERVER}/api/admin/register_machine \\\n"
            f"    -H 'Content-Type: application/json' \\\n"
            f"    -H 'X-Admin-Secret: <your_admin_secret>' \\\n"
            f"    -d '{json.dumps(payload)}'"
        )
        print(curl)
        _pending_registrations.append(f"Machine {machine_id}:\n{curl}")


def load_voter_roll(csv_path: str, admin_secret: str):
    """Load voter IDs from CSV file and register them."""
    if not os.path.exists(csv_path):
        print(f"\n[Setup] Voter roll file not found: {csv_path}")
        return

    voter_ids = []
    with open(csv_path) as f:
        for line in f:
            vid = line.strip()
            if vid:
                voter_ids.append(vid)

    if not voter_ids:
        print(f"\n[Setup] Voter roll file is empty: {csv_path}")
        return

    print(f"\n[Setup] Registering {len(voter_ids)} voters from {csv_path}...")
    payload = {"voter_ids": voter_ids}
    try:
        resp = requests.post(
            f"{LOCAL_SERVER}/api/admin/register_voters",
            json=payload,
            headers={"X-Admin-Secret": admin_secret},
            timeout=30,
        )
        if resp.status_code == 200:
            print(f"  Registered {resp.json().get('registered', 0)} voters.")
        else:
            print(f"  Registration failed (HTTP {resp.status_code}): {resp.json()}")
    except (requests.exceptions.ConnectionError, requests.exceptions.Timeout) as e:
        print(f"  Server unreachable — run this command once the server is up:")
        curl = (
            f"  curl -s -X POST {LOCAL_SERVER}/api/admin/register_voters \\\n"
            f"    -H 'Content-Type: application/json' \\\n"
            f"    -H 'X-Admin-Secret: <your_admin_secret>' \\\n"
            f"    -d '{json.dumps(payload)}'"
        )
        print(curl)
        _pending_registrations.append(f"Voter roll ({len(voter_ids)} voters):\n{curl}")


def main():
    print("=" * 50)
    print("  SecureVote Pre-Election Setup")
    print(f"  Booth: {Config.BOOTH_ID}")
    print("=" * 50)

    admin_secret = get_admin_secret()
    print(f"Admin secret: {admin_secret}")
    # 1. Sealer keypair — always offline, no server required
    setup_sealer()

    # 2. Check server reachability and warn (but don't abort)
    server_up = check_server_reachable()
    if not server_up:
        print(
            "\n[Setup] WARNING: Local server not reachable at "
            f"{LOCAL_SERVER}\n"
            "  Keys will be generated now. Start the server and re-run,\n"
            "  or use the curl commands printed below to register manually.\n"
            "  Start the server with:\n"
            "    python local_server/local_node.py\n"
        )

    # 3. Default officer
    setup_officer("OFFICER_001", "Chief Officer", admin_secret)

    # 4. Default machine
    setup_machine("MACHINE_1A", admin_secret)

    # 5. Load voter roll if available
    voter_roll_path = "data/voter_roll.csv"
    if os.path.exists(voter_roll_path):
        load_voter_roll(voter_roll_path, admin_secret)
    else:
        print(f"\n[Setup] No voter roll at {voter_roll_path} — skipping voter registration.")
        print("  To register voters, create data/voter_roll.csv with one voter ID per line,")
        print("  then run: python scripts/setup.py  (or use the register_voters API directly)")

    print("\n" + "=" * 50)
    if _pending_registrations:
        print("  Setup complete — PENDING REGISTRATIONS")
        print("  The following steps failed because the server was not running.")
        print("  Once the server is up, run each command below:")
        print("=" * 50)
        for item in _pending_registrations:
            print(f"\n  {item}")
        print()
    else:
        print("  Setup complete!")
        print("=" * 50)

    print("\nNext steps:")
    print("  1. Start local server:       python local_server/local_node.py")
    print("  2. Start voting machine:     python voting_machine/voting_app.py")
    print("  3. Start officer terminal:   python officer_app/officer_terminal.py")
    print("  4. Validate chain (admin):   curl http://127.0.0.1:5000/api/admin/validate_chain \\")
    print(f"                                 -H 'X-Admin-Secret: <your_admin_secret>'")


if __name__ == "__main__":
    main()
