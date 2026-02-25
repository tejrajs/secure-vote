"""
test/test_blockchain.py — Unit tests for core/blockchain.py
"""

import pytest
import os
import time
import json

from core.crypto import (
    generate_keypair,
    public_key_to_hex,
    sign_data,
    sha256,
)
from core.blockchain import ElectionBlockchain, Vote
from core.merkle import MerkleTree, compute_merkle_root


BOOTH_ID = "BOOTH_TEST"
VOTES_PER_BLOCK = 5


@pytest.fixture
def sealer_keys():
    priv, pub = generate_keypair()
    return priv, pub


@pytest.fixture
def machine_keys():
    priv, pub = generate_keypair()
    return priv, pub


@pytest.fixture
def blockchain(tmp_path, sealer_keys):
    priv, pub = sealer_keys
    db_path = str(tmp_path / "test_chain.db")
    bc = ElectionBlockchain(
        sealer_id=BOOTH_ID,
        sealer_private_key=priv,
        sealer_pubkey_hex=public_key_to_hex(pub),
        db_path=db_path,
    )
    return bc


@pytest.fixture
def blockchain_with_machine(blockchain, machine_keys):
    priv, pub = machine_keys
    blockchain.register_machine("MACHINE_1", public_key_to_hex(pub))
    return blockchain, priv, pub


def make_vote(machine_priv, voter_hash="voter_aaa", candidate_id="C001",
              machine_id="MACHINE_1", booth_id=BOOTH_ID):
    """Helper to create a signed vote."""
    timestamp = time.time()
    payload = {
        "voter_hash": voter_hash,
        "candidate_id": candidate_id,
        "booth_id": booth_id,
        "machine_id": machine_id,
        "timestamp": timestamp,
    }
    machine_sig = sign_data(machine_priv, payload)
    return Vote(
        voter_hash=voter_hash,
        candidate_id=candidate_id,
        booth_id=booth_id,
        machine_id=machine_id,
        timestamp=timestamp,
        machine_sig=machine_sig,
    )


class TestGenesisBlock:
    def test_genesis_block_created_on_init(self, blockchain):
        assert len(blockchain.chain) == 1
        genesis = blockchain.chain[0]
        assert genesis.index == 0
        assert genesis.votes == []
        assert genesis.previous_hash == "0" * 64

    def test_genesis_block_has_valid_hash(self, blockchain):
        genesis = blockchain.chain[0]
        assert len(genesis.block_hash) == 64
        assert genesis.block_hash != ""

    def test_genesis_block_has_sealer_sig(self, blockchain):
        genesis = blockchain.chain[0]
        assert genesis.sealer_sig != ""


class TestVoteRejection:
    def test_vote_rejected_for_unknown_machine(self, blockchain_with_machine):
        bc, machine_priv, _ = blockchain_with_machine
        vote = make_vote(machine_priv, machine_id="UNKNOWN_MACHINE")
        result = bc.add_vote(vote)
        assert result["success"] is False
        assert "not registered" in result["error"]

    def test_vote_rejected_for_invalid_machine_signature(self, blockchain_with_machine):
        bc, machine_priv, _ = blockchain_with_machine
        vote = make_vote(machine_priv)
        # Tamper the signature
        vote.machine_sig = "invalidsig=="
        result = bc.add_vote(vote)
        assert result["success"] is False
        assert "signature" in result["error"].lower()

    def test_vote_rejected_for_double_voting(self, blockchain_with_machine):
        bc, machine_priv, _ = blockchain_with_machine
        vote1 = make_vote(machine_priv, voter_hash="VOTER_AAA")
        r1 = bc.add_vote(vote1)
        assert r1["success"] is True

        # Same voter hash
        vote2 = make_vote(machine_priv, voter_hash="VOTER_AAA")
        r2 = bc.add_vote(vote2)
        assert r2["success"] is False
        assert "already voted" in r2["error"]


class TestBlockSealing:
    def test_block_auto_sealed_at_votes_per_block(self, blockchain_with_machine):
        bc, machine_priv, _ = blockchain_with_machine
        results = []
        for i in range(VOTES_PER_BLOCK):
            vote = make_vote(machine_priv, voter_hash=f"VOTER_{i:04d}")
            result = bc.add_vote(vote)
            results.append(result)

        # Last vote should seal the block
        last = results[-1]
        assert last["success"] is True
        assert last["block_sealed"] is True
        assert last["block_index"] == 1
        assert "block_hash" in last
        assert "merkle_root" in last

    def test_chain_grows_on_seal(self, blockchain_with_machine):
        bc, machine_priv, _ = blockchain_with_machine
        initial_len = len(bc.chain)
        for i in range(VOTES_PER_BLOCK):
            vote = make_vote(machine_priv, voter_hash=f"VOTER_{i:04d}")
            bc.add_vote(vote)
        assert len(bc.chain) == initial_len + 1

    def test_pending_cleared_after_seal(self, blockchain_with_machine):
        bc, machine_priv, _ = blockchain_with_machine
        for i in range(VOTES_PER_BLOCK):
            vote = make_vote(machine_priv, voter_hash=f"VOTER_{i:04d}")
            bc.add_vote(vote)
        assert bc.pending_count == 0

    def test_block_hash_is_correct(self, blockchain_with_machine, sealer_keys):
        bc, machine_priv, _ = blockchain_with_machine
        sealer_priv, sealer_pub = sealer_keys

        for i in range(VOTES_PER_BLOCK):
            vote = make_vote(machine_priv, voter_hash=f"VOTER_{i:04d}")
            bc.add_vote(vote)

        block = bc.chain[1]
        # Recompute canonical hash
        canonical = {
            "index": block.index,
            "votes": block.votes,
            "previous_hash": block.previous_hash,
            "timestamp": block.timestamp,
            "sealed_by": block.sealed_by,
            "merkle_root": block.merkle_root,
        }
        expected_hash = sha256(json.dumps(canonical, sort_keys=True))
        assert block.block_hash == expected_hash

    def test_sealer_signature_is_valid(self, blockchain_with_machine, sealer_keys):
        bc, machine_priv, _ = blockchain_with_machine
        sealer_priv, sealer_pub = sealer_keys

        for i in range(VOTES_PER_BLOCK):
            vote = make_vote(machine_priv, voter_hash=f"VOTER_{i:04d}")
            bc.add_vote(vote)

        from core.crypto import verify_signature_hex
        block = bc.chain[1]
        assert verify_signature_hex(
            public_key_to_hex(sealer_pub), block.block_hash, block.sealer_sig
        ) is True

    def test_merkle_root_matches_votes(self, blockchain_with_machine):
        bc, machine_priv, _ = blockchain_with_machine
        for i in range(VOTES_PER_BLOCK):
            vote = make_vote(machine_priv, voter_hash=f"VOTER_{i:04d}")
            bc.add_vote(vote)

        block = bc.chain[1]
        vote_strings = [json.dumps(vd, sort_keys=True) for vd in block.votes]
        expected_root = compute_merkle_root(vote_strings)
        assert block.merkle_root == expected_root

    def test_chain_linkage(self, blockchain_with_machine):
        bc, machine_priv, _ = blockchain_with_machine
        # Seal two blocks
        for i in range(VOTES_PER_BLOCK * 2):
            vote = make_vote(machine_priv, voter_hash=f"VOTER_{i:04d}")
            bc.add_vote(vote)

        assert len(bc.chain) == 3  # genesis + 2 sealed
        assert bc.chain[2].previous_hash == bc.chain[1].block_hash

    def test_force_seal(self, blockchain_with_machine):
        bc, machine_priv, _ = blockchain_with_machine
        # Add 3 votes (less than VOTES_PER_BLOCK)
        for i in range(3):
            vote = make_vote(machine_priv, voter_hash=f"VOTER_{i:04d}")
            bc.add_vote(vote)

        assert bc.pending_count == 3
        block = bc.force_seal()
        assert block is not None
        assert len(block.votes) == 3
        assert bc.pending_count == 0

    def test_force_seal_no_pending(self, blockchain_with_machine):
        bc, machine_priv, _ = blockchain_with_machine
        result = bc.force_seal()
        assert result is None


class TestChainValidation:
    def test_is_chain_valid_clean(self, blockchain_with_machine, sealer_keys):
        bc, machine_priv, _ = blockchain_with_machine
        sealer_priv, sealer_pub = sealer_keys

        for i in range(VOTES_PER_BLOCK):
            vote = make_vote(machine_priv, voter_hash=f"VOTER_{i:04d}")
            bc.add_vote(vote)

        result = bc.is_chain_valid({BOOTH_ID: public_key_to_hex(sealer_pub)})
        assert result["valid"] is True
        assert result["blocks_checked"] == 2  # genesis + 1 sealed
        assert result["issues"] == []

    def test_is_chain_valid_detects_tampered_hash(self, blockchain_with_machine, sealer_keys):
        bc, machine_priv, _ = blockchain_with_machine
        sealer_priv, sealer_pub = sealer_keys

        for i in range(VOTES_PER_BLOCK):
            vote = make_vote(machine_priv, voter_hash=f"VOTER_{i:04d}")
            bc.add_vote(vote)

        # Tamper the block hash
        bc.chain[1].block_hash = "tampered" + "0" * 56

        result = bc.is_chain_valid({BOOTH_ID: public_key_to_hex(sealer_pub)})
        assert result["valid"] is False
        assert len(result["issues"]) > 0

    def test_is_chain_valid_detects_tampered_vote(self, blockchain_with_machine, sealer_keys):
        bc, machine_priv, _ = blockchain_with_machine
        sealer_priv, sealer_pub = sealer_keys

        for i in range(VOTES_PER_BLOCK):
            vote = make_vote(machine_priv, voter_hash=f"VOTER_{i:04d}")
            bc.add_vote(vote)

        # Tamper a vote in the sealed block
        bc.chain[1].votes[0]["candidate_id"] = "TAMPERED"

        result = bc.is_chain_valid({BOOTH_ID: public_key_to_hex(sealer_pub)})
        assert result["valid"] is False


class TestGetResults:
    def test_get_results_empty(self, blockchain):
        results = blockchain.get_results()
        assert results["total_votes"] == 0
        assert results["tally"] == {}

    def test_get_results_after_votes(self, blockchain_with_machine):
        bc, machine_priv, _ = blockchain_with_machine
        for i in range(VOTES_PER_BLOCK):
            cid = "C001" if i < 3 else "C002"
            vote = make_vote(machine_priv, voter_hash=f"VOTER_{i:04d}", candidate_id=cid)
            bc.add_vote(vote)

        results = bc.get_results()
        assert results["total_votes"] == VOTES_PER_BLOCK
        assert results["tally"]["C001"] == 3
        assert results["tally"]["C002"] == 2


class TestMerkleProof:
    def test_get_merkle_proof(self, blockchain_with_machine):
        bc, machine_priv, _ = blockchain_with_machine
        for i in range(VOTES_PER_BLOCK):
            vote = make_vote(machine_priv, voter_hash=f"VOTER_{i:04d}")
            bc.add_vote(vote)

        proof_data = bc.get_merkle_proof("VOTER_0000")
        assert proof_data is not None
        assert proof_data["block_index"] == 1
        assert "merkle_proof" in proof_data
        assert "vote_json" in proof_data

        # Verify the proof
        assert MerkleTree.verify_proof(
            proof_data["vote_json"],
            proof_data["merkle_proof"],
            proof_data["merkle_root"],
        ) is True

    def test_get_merkle_proof_not_found(self, blockchain_with_machine):
        bc, machine_priv, _ = blockchain_with_machine
        result = bc.get_merkle_proof("NONEXISTENT_VOTER")
        assert result is None
