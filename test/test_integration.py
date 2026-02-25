"""
test/test_integration.py — Integration tests: full vote flow.

Tests the complete pipeline: local server → blockchain → central server.
Uses Flask test client instead of spinning up actual servers.
"""

import pytest
import os
import json
import time
import threading

from core.crypto import (
    generate_keypair,
    public_key_to_hex,
    sign_data,
    sha256,
    generate_receipt,
)
from core.blockchain import ElectionBlockchain, Vote
from core.voter_auth import VoterAuthSystem
from core.merkle import MerkleTree


BOOTH_ID = "BOOTH_TEST"
VOTE_SALT = "INTEGRATION_TEST_SALT"
MACHINE_ID = "MACHINE_TEST_1"
OFFICER_ID = "OFFICER_TEST_1"
VOTES_PER_BLOCK = 5


@pytest.fixture(scope="module")
def sealer_keys():
    priv, pub = generate_keypair()
    return priv, pub


@pytest.fixture(scope="module")
def machine_keys():
    priv, pub = generate_keypair()
    return priv, pub


@pytest.fixture(scope="module")
def officer_keys():
    priv, pub = generate_keypair()
    return priv, pub


@pytest.fixture
def tmp_blockchain(tmp_path, sealer_keys):
    priv, pub = sealer_keys
    db = str(tmp_path / "chain.db")
    bc = ElectionBlockchain(
        sealer_id=BOOTH_ID,
        sealer_private_key=priv,
        sealer_pubkey_hex=public_key_to_hex(pub),
        db_path=db,
    )
    return bc


@pytest.fixture
def tmp_voter_auth(tmp_path):
    db = str(tmp_path / "auth.db")
    return VoterAuthSystem(db, VOTE_SALT)


def make_signed_vote(
    machine_priv, voter_hash, candidate_id, machine_id=MACHINE_ID, booth_id=BOOTH_ID
):
    """Create a machine-signed Vote object."""
    timestamp = time.time()
    payload = {
        "voter_hash": voter_hash,
        "candidate_id": candidate_id,
        "booth_id": booth_id,
        "machine_id": machine_id,
        "timestamp": timestamp,
    }
    sig = sign_data(machine_priv, payload)
    return Vote(
        voter_hash=voter_hash,
        candidate_id=candidate_id,
        booth_id=booth_id,
        machine_id=machine_id,
        timestamp=timestamp,
        machine_sig=sig,
    )


class TestFullVoteFlow:
    """Integration test: full vote submission pipeline."""

    def test_register_machine_and_officer(self, tmp_blockchain, tmp_voter_auth, machine_keys, officer_keys):
        machine_priv, machine_pub = machine_keys
        officer_priv, officer_pub = officer_keys

        # Register machine in blockchain
        tmp_blockchain.register_machine(MACHINE_ID, public_key_to_hex(machine_pub))

        # Register officer and voters
        tmp_voter_auth.register_officer(OFFICER_ID, public_key_to_hex(officer_pub), "Test Officer")
        tmp_voter_auth.register_voters_bulk([f"VOTER_{i:04d}" for i in range(20)])

        assert tmp_voter_auth.is_voter_registered("VOTER_0000") is True
        assert not tmp_voter_auth.voter_already_issued_token("VOTER_0000")

    def test_issue_token_and_submit_vote(
        self, tmp_blockchain, tmp_voter_auth, machine_keys, officer_keys
    ):
        machine_priv, machine_pub = machine_keys
        officer_priv, officer_pub = officer_keys

        # Re-register (fresh fixtures each test)
        tmp_blockchain.register_machine(MACHINE_ID, public_key_to_hex(machine_pub))
        tmp_voter_auth.register_officer(OFFICER_ID, public_key_to_hex(officer_pub))
        tmp_voter_auth.register_voter("VOTER_SINGLE")

        # Issue token
        issue_result = tmp_voter_auth.issue_token("VOTER_SINGLE", OFFICER_ID, officer_priv)
        assert issue_result["success"] is True
        token = issue_result["token"]
        voter_hash = issue_result["voter_hash"]

        # Consume token
        consume_result = tmp_voter_auth.consume_token(token, BOOTH_ID)
        assert consume_result["valid"] is True
        assert consume_result["voter_hash"] == voter_hash

        # Submit vote
        vote = make_signed_vote(machine_priv, voter_hash, "C001")
        vote_result = tmp_blockchain.add_vote(vote)
        assert vote_result["success"] is True

        # Verify receipt generation
        receipt = generate_receipt(voter_hash)
        assert len(receipt) == 17
        assert receipt[8] == "-"

    def test_full_block_seal_at_votes_per_block(
        self, tmp_blockchain, tmp_voter_auth, machine_keys, officer_keys
    ):
        machine_priv, machine_pub = machine_keys
        officer_priv, officer_pub = officer_keys

        tmp_blockchain.register_machine(MACHINE_ID, public_key_to_hex(machine_pub))
        tmp_voter_auth.register_officer(OFFICER_ID, public_key_to_hex(officer_pub))
        tmp_voter_auth.register_voters_bulk([f"VINT_{i:04d}" for i in range(VOTES_PER_BLOCK)])

        sealed_result = None
        for i in range(VOTES_PER_BLOCK):
            voter_id = f"VINT_{i:04d}"
            issue = tmp_voter_auth.issue_token(voter_id, OFFICER_ID, officer_priv)
            consume = tmp_voter_auth.consume_token(issue["token"], BOOTH_ID)
            vote = make_signed_vote(machine_priv, consume["voter_hash"], "C001")
            result = tmp_blockchain.add_vote(vote)
            if result.get("block_sealed"):
                sealed_result = result

        assert sealed_result is not None, "Block should have been sealed"
        assert sealed_result["block_sealed"] is True
        assert sealed_result["block_index"] == 1
        assert len(sealed_result["block_hash"]) == 64
        assert len(sealed_result["merkle_root"]) == 64

        # Chain should have genesis + 1 sealed block
        assert len(tmp_blockchain.chain) == 2

    def test_merkle_proof_for_each_vote(
        self, tmp_blockchain, tmp_voter_auth, machine_keys, officer_keys
    ):
        machine_priv, machine_pub = machine_keys
        officer_priv, officer_pub = officer_keys

        tmp_blockchain.register_machine(MACHINE_ID, public_key_to_hex(machine_pub))
        tmp_voter_auth.register_officer(OFFICER_ID, public_key_to_hex(officer_pub))
        tmp_voter_auth.register_voters_bulk([f"VMERKLE_{i:04d}" for i in range(VOTES_PER_BLOCK)])

        voter_hashes = []
        for i in range(VOTES_PER_BLOCK):
            voter_id = f"VMERKLE_{i:04d}"
            issue = tmp_voter_auth.issue_token(voter_id, OFFICER_ID, officer_priv)
            consume = tmp_voter_auth.consume_token(issue["token"], BOOTH_ID)
            vote = make_signed_vote(machine_priv, consume["voter_hash"], "C001")
            tmp_blockchain.add_vote(vote)
            voter_hashes.append(consume["voter_hash"])

        # Verify Merkle proof for each vote
        for vh in voter_hashes:
            proof_data = tmp_blockchain.get_merkle_proof(vh)
            assert proof_data is not None, f"No proof for voter {vh[:8]}"
            valid = MerkleTree.verify_proof(
                proof_data["vote_json"],
                proof_data["merkle_proof"],
                proof_data["merkle_root"],
            )
            assert valid, f"Merkle proof invalid for voter {vh[:8]}"

    def test_national_tally_correct(
        self, tmp_blockchain, tmp_voter_auth, machine_keys, officer_keys
    ):
        machine_priv, machine_pub = machine_keys
        officer_priv, officer_pub = officer_keys

        tmp_blockchain.register_machine(MACHINE_ID, public_key_to_hex(machine_pub))
        tmp_voter_auth.register_officer(OFFICER_ID, public_key_to_hex(officer_pub))
        tmp_voter_auth.register_voters_bulk([f"VTALLY_{i:04d}" for i in range(VOTES_PER_BLOCK)])

        candidates = ["C001", "C001", "C001", "C002", "C002"]
        for i in range(VOTES_PER_BLOCK):
            voter_id = f"VTALLY_{i:04d}"
            issue = tmp_voter_auth.issue_token(voter_id, OFFICER_ID, officer_priv)
            consume = tmp_voter_auth.consume_token(issue["token"], BOOTH_ID)
            vote = make_signed_vote(machine_priv, consume["voter_hash"], candidates[i])
            tmp_blockchain.add_vote(vote)

        results = tmp_blockchain.get_results()
        assert results["total_votes"] == VOTES_PER_BLOCK
        assert results["tally"]["C001"] == 3
        assert results["tally"]["C002"] == 2

    def test_double_vote_prevention(
        self, tmp_blockchain, tmp_voter_auth, machine_keys, officer_keys
    ):
        machine_priv, machine_pub = machine_keys
        officer_priv, officer_pub = officer_keys

        tmp_blockchain.register_machine(MACHINE_ID, public_key_to_hex(machine_pub))
        tmp_voter_auth.register_officer(OFFICER_ID, public_key_to_hex(officer_pub))
        tmp_voter_auth.register_voter("VOTER_DOUBLE")

        # First vote
        issue = tmp_voter_auth.issue_token("VOTER_DOUBLE", OFFICER_ID, officer_priv)
        consume = tmp_voter_auth.consume_token(issue["token"], BOOTH_ID)
        voter_hash = consume["voter_hash"]

        vote1 = make_signed_vote(machine_priv, voter_hash, "C001")
        r1 = tmp_blockchain.add_vote(vote1)
        assert r1["success"] is True

        # Attempt second vote with same voter_hash
        vote2 = make_signed_vote(machine_priv, voter_hash, "C002")
        r2 = tmp_blockchain.add_vote(vote2)
        assert r2["success"] is False
        assert "already voted" in r2["error"]

        # Token also cannot be reused
        r3 = tmp_voter_auth.consume_token(issue["token"], BOOTH_ID)
        assert r3["valid"] is False
        assert "already used" in r3["reason"]

    def test_chain_validation_after_votes(
        self, tmp_blockchain, tmp_voter_auth, machine_keys, officer_keys, sealer_keys
    ):
        machine_priv, machine_pub = machine_keys
        officer_priv, officer_pub = officer_keys
        sealer_priv, sealer_pub = sealer_keys

        tmp_blockchain.register_machine(MACHINE_ID, public_key_to_hex(machine_pub))
        tmp_voter_auth.register_officer(OFFICER_ID, public_key_to_hex(officer_pub))
        tmp_voter_auth.register_voters_bulk([f"VCHAIN_{i:04d}" for i in range(VOTES_PER_BLOCK)])

        for i in range(VOTES_PER_BLOCK):
            voter_id = f"VCHAIN_{i:04d}"
            issue = tmp_voter_auth.issue_token(voter_id, OFFICER_ID, officer_priv)
            consume = tmp_voter_auth.consume_token(issue["token"], BOOTH_ID)
            vote = make_signed_vote(machine_priv, consume["voter_hash"], "C001")
            tmp_blockchain.add_vote(vote)

        validation = tmp_blockchain.is_chain_valid(
            {BOOTH_ID: public_key_to_hex(sealer_pub)}
        )
        assert validation["valid"] is True, f"Chain invalid: {validation['issues']}"
        assert validation["blocks_checked"] >= 2

    def test_force_seal_and_close(
        self, tmp_blockchain, tmp_voter_auth, machine_keys, officer_keys
    ):
        machine_priv, machine_pub = machine_keys
        officer_priv, officer_pub = officer_keys

        tmp_blockchain.register_machine(MACHINE_ID, public_key_to_hex(machine_pub))
        tmp_voter_auth.register_officer(OFFICER_ID, public_key_to_hex(officer_pub))
        tmp_voter_auth.register_voters_bulk([f"VCLOSE_{i:04d}" for i in range(3)])

        for i in range(3):
            voter_id = f"VCLOSE_{i:04d}"
            issue = tmp_voter_auth.issue_token(voter_id, OFFICER_ID, officer_priv)
            consume = tmp_voter_auth.consume_token(issue["token"], BOOTH_ID)
            vote = make_signed_vote(machine_priv, consume["voter_hash"], "C001")
            tmp_blockchain.add_vote(vote)

        assert tmp_blockchain.pending_count == 3
        block = tmp_blockchain.force_seal()
        assert block is not None
        assert block.index >= 1
        assert len(block.votes) == 3
        assert tmp_blockchain.pending_count == 0


class TestMockCentralSync:
    """Test sync queue logic without actual network."""

    def test_sync_queue_enqueue_and_pending(self, tmp_path):
        from local_server.sync_queue import SyncQueue
        db = str(tmp_path / "sync.db")
        sq = SyncQueue(db)

        block_data = {"index": 1, "block_hash": "abc123", "votes": []}
        sq.enqueue("BOOTH_1", 1, "abc123", block_data)

        pending = sq.get_pending()
        assert len(pending) == 1
        assert pending[0]["block_hash"] == "abc123"
        assert pending[0]["synced"] == 0

    def test_sync_queue_mark_synced(self, tmp_path):
        from local_server.sync_queue import SyncQueue
        db = str(tmp_path / "sync.db")
        sq = SyncQueue(db)

        sq.enqueue("BOOTH_1", 1, "hash001", {"index": 1})
        sq.mark_synced("hash001")

        pending = sq.get_pending()
        assert len(pending) == 0

    def test_sync_queue_mark_failed(self, tmp_path):
        from local_server.sync_queue import SyncQueue
        db = str(tmp_path / "sync.db")
        sq = SyncQueue(db)

        sq.enqueue("BOOTH_1", 1, "hash002", {"index": 1})
        sq.mark_failed("hash002", "Connection refused")

        pending = sq.get_pending()
        assert len(pending) == 1
        assert pending[0]["retry_count"] == 1
        assert "Connection refused" in pending[0]["last_error"]
