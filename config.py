"""
config.py — Central configuration for SecureVote Election System.

All configurable values live here. Never hardcode secrets.
"""

import os
from dotenv import load_dotenv

load_dotenv()


class Config:
    # Identity
    BOOTH_ID = os.environ.get("BOOTH_ID", "BOOTH_1")
    BOOTH_TOKEN = os.environ.get("BOOTH_TOKEN", "change_in_production")

    # Network
    LOCAL_SERVER_HOST = "0.0.0.0"
    LOCAL_SERVER_PORT = 5000
    CENTRAL_SERVER_URL = os.environ.get("CENTRAL_SERVER_URL", "http://203.0.113.10:8000")
    CENTRAL_PORT = 8000

    # Security
    SECRET_KEY = os.environ.get("SECRET_KEY", "change_in_production")
    ADMIN_SECRET = os.environ.get("ADMIN_SECRET", "change_in_production")
    VOTE_SALT = os.environ.get("VOTE_SALT", "ELECTION_SALT_2024_CHANGE")

    # Key paths
    LOCAL_SEALER_KEY_PATH = "keys/local_sealer.pem"
    MACHINE_KEY_PATH = "keys/machine.pem"
    OFFICER_KEY_PATH = "keys/officer.pem"

    # Election data
    CANDIDATES = {
        "C001": "Alice Johnson",
        "C002": "Bob Smith",
        "C003": "Carol Davis",
    }

    # Registered booths (for central server)
    BOOTHS = {
        "BOOTH_1": {
            "token": "booth1_token",
            "name": "City Hall Booth",
            "location": "Mumbai",
        },
    }

    # Sync
    SYNC_CHECK_INTERVAL = 30  # seconds
    SYNC_RETRY_LIMIT = 10

    # Blockchain
    VOTES_PER_BLOCK = 5

    # Hardware flags — set True on Raspberry Pi
    HARDWARE = {
        "fingerprint_enabled": False,
        "nfc_enabled": False,
        "printer_enabled": False,
        "leds_enabled": False,
        "tft_enabled": False,
    }

    # Ethereum / Web3
    ETH_RPC_URL = os.environ.get("ETH_RPC_URL", "http://127.0.0.1:8545")
    ETH_SEALER_PRIVATE_KEY = ""  # hex, 0x prefixed
    CONTRACT_ADDRESSES = {
        "registry": "0x5FbDB2315678afecb367f032d93F642f64180aa3",
        "tokenManager": "0xe7f1725E7734CE288F8367e1Bb143E90bb3F0512",
        "voteLedger": "0x9fE46736679d2D9a65F0992F2272dE9f3c7fa6e0",
        "electionAudit": "0xCf7Ed3AccA5a467e9e704C703E8D87F634fB0Fc9",
        "orchestrator": "0xDc64a140Aa3E981100a9becA4E685f962f0cF6C9"
    }
    ETH_ENABLED = False  # Set True to submit blocks on-chain

    @classmethod
    def get_blockchain_db(cls) -> str:
        return f"data/blockchain_{cls.BOOTH_ID}.db"

    @classmethod
    def get_voter_auth_db(cls) -> str:
        return f"data/voter_auth_{cls.BOOTH_ID}.db"

    @classmethod
    def get_sync_db(cls) -> str:
        return f"data/sync_{cls.BOOTH_ID}.db"
