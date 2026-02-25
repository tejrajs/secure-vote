"""
test/test_voter_auth.py — Unit tests for core/voter_auth.py
"""

import pytest
import time
import os
import tempfile

from core.crypto import generate_keypair, public_key_to_hex
from core.voter_auth import VoterAuthSystem, TOKEN_EXPIRY_SECONDS


SALT = "TEST_SALT_2024"


@pytest.fixture
def db_path(tmp_path):
    return str(tmp_path / "voter_auth_test.db")


@pytest.fixture
def auth(db_path):
    return VoterAuthSystem(db_path, SALT)


@pytest.fixture
def officer_key():
    priv, pub = generate_keypair()
    return priv, pub


@pytest.fixture
def registered_auth(auth, officer_key):
    priv, pub = officer_key
    auth.register_voter("VOTER001")
    auth.register_voter("VOTER002")
    auth.register_officer("OFF001", public_key_to_hex(pub), "Test Officer")
    return auth


class TestRegistration:
    def test_register_voter(self, auth):
        auth.register_voter("V001")
        assert auth.is_voter_registered("V001") is True

    def test_unregistered_voter(self, auth):
        assert auth.is_voter_registered("UNKNOWN") is False

    def test_register_voters_bulk(self, auth):
        auth.register_voters_bulk(["VA", "VB", "VC"])
        assert auth.is_voter_registered("VA") is True
        assert auth.is_voter_registered("VB") is True
        assert auth.is_voter_registered("VC") is True

    def test_duplicate_registration_ok(self, auth):
        auth.register_voter("V001")
        auth.register_voter("V001")  # Should not raise
        assert auth.is_voter_registered("V001") is True

    def test_register_officer(self, auth, officer_key):
        priv, pub = officer_key
        auth.register_officer("OFF1", public_key_to_hex(pub))
        # Officer now registered; issue_token will succeed

    def test_register_machine(self, auth):
        _, pub = generate_keypair()
        auth.register_machine("M001", public_key_to_hex(pub))
        # No error means success


class TestIssueToken:
    def test_token_issued_for_registered_voter(self, registered_auth, officer_key):
        priv, pub = officer_key
        result = registered_auth.issue_token("VOTER001", "OFF001", priv)
        assert result["success"] is True
        assert "token" in result
        assert len(result["token"]) == 32  # secrets.token_hex(16) = 32 chars
        assert "voter_hash" in result
        assert "expires_at" in result

    def test_token_rejected_for_unregistered_voter(self, registered_auth, officer_key):
        priv, pub = officer_key
        result = registered_auth.issue_token("UNKNOWN_VOTER", "OFF001", priv)
        assert result["success"] is False
        assert "not registered" in result["error"]

    def test_token_rejected_if_already_issued(self, registered_auth, officer_key):
        priv, pub = officer_key
        r1 = registered_auth.issue_token("VOTER001", "OFF001", priv)
        assert r1["success"] is True
        r2 = registered_auth.issue_token("VOTER001", "OFF001", priv)
        assert r2["success"] is False
        assert "already issued" in r2["error"]

    def test_token_rejected_for_unknown_officer(self, registered_auth):
        priv, pub = generate_keypair()
        result = registered_auth.issue_token("VOTER001", "UNKNOWN_OFF", priv)
        assert result["success"] is False
        assert "Officer not registered" in result["error"]

    def test_token_has_30_min_expiry(self, registered_auth, officer_key):
        priv, pub = officer_key
        before = time.time()
        result = registered_auth.issue_token("VOTER001", "OFF001", priv)
        after = time.time()
        assert result["success"] is True
        assert result["expires_at"] >= before + TOKEN_EXPIRY_SECONDS
        assert result["expires_at"] <= after + TOKEN_EXPIRY_SECONDS


class TestConsumeToken:
    def test_token_consumed_successfully(self, registered_auth, officer_key):
        priv, pub = officer_key
        issue = registered_auth.issue_token("VOTER001", "OFF001", priv)
        assert issue["success"] is True

        result = registered_auth.consume_token(issue["token"], "BOOTH_1")
        assert result["valid"] is True
        assert result["voter_hash"] == issue["voter_hash"]
        assert result["officer_id"] == "OFF001"

    def test_token_rejected_after_consumption(self, registered_auth, officer_key):
        priv, pub = officer_key
        issue = registered_auth.issue_token("VOTER001", "OFF001", priv)
        registered_auth.consume_token(issue["token"], "BOOTH_1")

        # Try consuming again
        result = registered_auth.consume_token(issue["token"], "BOOTH_1")
        assert result["valid"] is False
        assert "already used" in result["reason"]

    def test_token_not_found(self, registered_auth):
        result = registered_auth.consume_token("nonexistent_token", "BOOTH_1")
        assert result["valid"] is False
        assert "not found" in result["reason"]

    def test_token_expired(self, registered_auth, officer_key, monkeypatch):
        priv, pub = officer_key
        issue = registered_auth.issue_token("VOTER001", "OFF001", priv)
        assert issue["success"] is True

        # Simulate time passing beyond expiry
        future_time = time.time() + TOKEN_EXPIRY_SECONDS + 1
        monkeypatch.setattr("core.voter_auth.time.time", lambda: future_time)

        result = registered_auth.consume_token(issue["token"], "BOOTH_1")
        assert result["valid"] is False
        assert "expired" in result["reason"]

    def test_officer_signature_verified(self, registered_auth, officer_key, db_path):
        priv, pub = officer_key
        issue = registered_auth.issue_token("VOTER001", "OFF001", priv)
        assert issue["success"] is True

        # Manually tamper with officer_sig in the database
        import sqlite3
        conn = sqlite3.connect(db_path)
        conn.execute(
            "UPDATE voter_tokens SET officer_sig = 'invalidsig==' WHERE token = ?",
            (issue["token"],),
        )
        conn.commit()
        conn.close()

        result = registered_auth.consume_token(issue["token"], "BOOTH_1")
        assert result["valid"] is False
        assert "signature" in result["reason"]


class TestStats:
    def test_stats_initial(self, auth):
        stats = auth.get_stats()
        assert stats["registered_voters"] == 0
        assert stats["tokens_issued"] == 0
        assert stats["tokens_used"] == 0
        assert stats["turnout_pct"] == 0.0

    def test_stats_after_registration_and_token(self, registered_auth, officer_key):
        priv, pub = officer_key
        issue = registered_auth.issue_token("VOTER001", "OFF001", priv)
        registered_auth.consume_token(issue["token"], "BOOTH_1")

        stats = registered_auth.get_stats()
        assert stats["registered_voters"] == 2
        assert stats["tokens_issued"] == 1
        assert stats["tokens_used"] == 1
        assert stats["turnout_pct"] == 50.0

    def test_voter_already_issued_token(self, registered_auth, officer_key):
        priv, pub = officer_key
        assert registered_auth.voter_already_issued_token("VOTER001") is False
        registered_auth.issue_token("VOTER001", "OFF001", priv)
        assert registered_auth.voter_already_issued_token("VOTER001") is True
