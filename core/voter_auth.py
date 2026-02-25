"""
core/voter_auth.py — One-time voter token lifecycle management.

Tokens are signed by the issuing officer.
Voter IDs are never stored — only sha256 hashes.
"""

import sqlite3
import secrets
import time
from typing import Optional

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from core.crypto import (
    hash_voter_id,
    sign_data,
    verify_signature_hex,
    public_key_to_hex,
)

TOKEN_EXPIRY_SECONDS = 1800  # 30 minutes


class VoterAuthSystem:
    """One-time voter token lifecycle management."""

    def __init__(self, db_path: str, vote_salt: str):
        self.db_path = db_path
        self.vote_salt = vote_salt
        self._init_db()

    def _get_conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self):
        with self._get_conn() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS voter_tokens (
                    token          TEXT PRIMARY KEY,
                    voter_hash     TEXT NOT NULL UNIQUE,
                    officer_id     TEXT NOT NULL,
                    officer_pubkey TEXT NOT NULL,
                    officer_sig    TEXT NOT NULL,
                    issued_at      REAL NOT NULL,
                    expires_at     REAL NOT NULL,
                    used           INTEGER DEFAULT 0,
                    used_at        REAL,
                    booth_id       TEXT
                );

                CREATE TABLE IF NOT EXISTS registered_voters (
                    voter_id TEXT PRIMARY KEY,
                    registered INTEGER DEFAULT 1
                );

                CREATE TABLE IF NOT EXISTS registered_officers (
                    officer_id TEXT PRIMARY KEY,
                    pubkey_hex TEXT NOT NULL,
                    name       TEXT,
                    active     INTEGER DEFAULT 1
                );

                CREATE TABLE IF NOT EXISTS registered_machines (
                    machine_id    TEXT PRIMARY KEY,
                    pubkey_hex    TEXT NOT NULL,
                    registered_at REAL
                );
            """)

    def register_voter(self, voter_id: str):
        """Register a single voter."""
        with self._get_conn() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO registered_voters (voter_id) VALUES (?)",
                (voter_id,),
            )

    def register_voters_bulk(self, voter_ids: list):
        """Register multiple voters at once."""
        with self._get_conn() as conn:
            conn.executemany(
                "INSERT OR IGNORE INTO registered_voters (voter_id) VALUES (?)",
                [(vid,) for vid in voter_ids],
            )

    def register_officer(self, officer_id: str, pubkey_hex: str, name: str = ""):
        """Register a poll officer with their Ed25519 public key."""
        with self._get_conn() as conn:
            conn.execute(
                """INSERT OR REPLACE INTO registered_officers
                   (officer_id, pubkey_hex, name, active)
                   VALUES (?, ?, ?, 1)""",
                (officer_id, pubkey_hex, name),
            )

    def register_machine(self, machine_id: str, pubkey_hex: str):
        """Register a voting machine."""
        with self._get_conn() as conn:
            conn.execute(
                """INSERT OR REPLACE INTO registered_machines
                   (machine_id, pubkey_hex, registered_at)
                   VALUES (?, ?, ?)""",
                (machine_id, pubkey_hex, time.time()),
            )

    def is_voter_registered(self, voter_id: str) -> bool:
        """Check if voter is in the registered roll."""
        with self._get_conn() as conn:
            row = conn.execute(
                "SELECT voter_id FROM registered_voters WHERE voter_id = ?",
                (voter_id,),
            ).fetchone()
        return row is not None

    def voter_already_issued_token(self, voter_id: str) -> bool:
        """Check if voter already has a token issued (by voter_hash)."""
        voter_hash = hash_voter_id(voter_id, self.vote_salt)
        with self._get_conn() as conn:
            row = conn.execute(
                "SELECT token FROM voter_tokens WHERE voter_hash = ?",
                (voter_hash,),
            ).fetchone()
        return row is not None

    def _get_officer(self, officer_id: str) -> Optional[sqlite3.Row]:
        with self._get_conn() as conn:
            return conn.execute(
                "SELECT * FROM registered_officers WHERE officer_id = ? AND active = 1",
                (officer_id,),
            ).fetchone()

    def issue_token(
        self,
        voter_id: str,
        officer_id: str,
        officer_private_key: Ed25519PrivateKey,
    ) -> dict:
        """
        Issue a one-time token for a voter.

        Returns: {success, token, voter_hash, expires_at, officer_id}
        OR:      {success: False, error: str}
        """
        if not self.is_voter_registered(voter_id):
            return {"success": False, "error": "Voter not registered"}

        if self.voter_already_issued_token(voter_id):
            return {"success": False, "error": "Token already issued for this voter"}

        officer = self._get_officer(officer_id)
        if officer is None:
            return {"success": False, "error": "Officer not registered or inactive"}

        voter_hash = hash_voter_id(voter_id, self.vote_salt)
        token = secrets.token_hex(16)  # 32 hex chars
        issued_at = time.time()
        expires_at = issued_at + TOKEN_EXPIRY_SECONDS

        # Officer signs the issuance
        sign_payload = {
            "voter_hash": voter_hash,
            "token": token,
            "officer_id": officer_id,
            "issued_at": issued_at,
        }
        officer_sig = sign_data(officer_private_key, sign_payload)
        officer_pubkey_hex = public_key_to_hex(officer_private_key.public_key())

        try:
            with self._get_conn() as conn:
                conn.execute(
                    """INSERT INTO voter_tokens
                       (token, voter_hash, officer_id, officer_pubkey, officer_sig,
                        issued_at, expires_at, used)
                       VALUES (?, ?, ?, ?, ?, ?, ?, 0)""",
                    (
                        token,
                        voter_hash,
                        officer_id,
                        officer_pubkey_hex,
                        officer_sig,
                        issued_at,
                        expires_at,
                    ),
                )
        except sqlite3.IntegrityError as e:
            return {"success": False, "error": f"Database error: {e}"}

        return {
            "success": True,
            "token": token,
            "voter_hash": voter_hash,
            "expires_at": expires_at,
            "officer_id": officer_id,
        }

    def consume_token(self, token: str, booth_id: str) -> dict:
        """
        Consume a one-time token for vote submission.

        Verifies officer signature before consuming.
        Marks token as used (cannot be re-consumed).
        Returns: {valid: True, voter_hash, officer_id}
        OR:      {valid: False, reason: str}
        """
        with self._get_conn() as conn:
            row = conn.execute(
                "SELECT * FROM voter_tokens WHERE token = ?",
                (token,),
            ).fetchone()

        if row is None:
            return {"valid": False, "reason": "Token not found"}

        if row["used"]:
            return {"valid": False, "reason": "Token already used"}

        now = time.time()
        if now > row["expires_at"]:
            return {"valid": False, "reason": "Token expired"}

        # Verify officer signature
        sign_payload = {
            "voter_hash": row["voter_hash"],
            "token": token,
            "officer_id": row["officer_id"],
            "issued_at": row["issued_at"],
        }
        if not verify_signature_hex(row["officer_pubkey"], sign_payload, row["officer_sig"]):
            return {"valid": False, "reason": "Invalid officer signature"}

        # Mark token as used
        with self._get_conn() as conn:
            updated = conn.execute(
                """UPDATE voter_tokens
                   SET used = 1, used_at = ?, booth_id = ?
                   WHERE token = ? AND used = 0""",
                (now, booth_id, token),
            ).rowcount

        if updated == 0:
            return {"valid": False, "reason": "Token already used (race condition)"}

        return {
            "valid": True,
            "voter_hash": row["voter_hash"],
            "officer_id": row["officer_id"],
        }

    def get_stats(self) -> dict:
        """Return voter auth statistics."""
        with self._get_conn() as conn:
            registered = conn.execute(
                "SELECT COUNT(*) FROM registered_voters"
            ).fetchone()[0]
            issued = conn.execute(
                "SELECT COUNT(*) FROM voter_tokens"
            ).fetchone()[0]
            used = conn.execute(
                "SELECT COUNT(*) FROM voter_tokens WHERE used = 1"
            ).fetchone()[0]
            now = time.time()
            expired = conn.execute(
                "SELECT COUNT(*) FROM voter_tokens WHERE used = 0 AND expires_at < ?",
                (now,),
            ).fetchone()[0]
            pending = conn.execute(
                "SELECT COUNT(*) FROM voter_tokens WHERE used = 0 AND expires_at >= ?",
                (now,),
            ).fetchone()[0]

        turnout_pct = round((used / registered * 100), 2) if registered > 0 else 0.0

        return {
            "registered_voters": registered,
            "tokens_issued": issued,
            "tokens_used": used,
            "tokens_expired": expired,
            "tokens_pending": pending,
            "turnout_pct": turnout_pct,
        }
