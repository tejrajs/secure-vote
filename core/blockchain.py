"""
core/blockchain.py — Proof-of-Authority blockchain engine.

Each block contains VOTES_PER_BLOCK votes and is sealed with:
- SHA-256 hash of canonical JSON
- Ed25519 signature from the booth sealer
- Merkle root of all votes
- Link to previous block hash
"""

import sqlite3
import json
import time
from dataclasses import dataclass, field, asdict
from typing import List, Optional, Dict, Set

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from core.crypto import (
    sha256,
    sign_data,
    verify_signature,
    verify_signature_hex,
    public_key_from_hex,
)
from core.merkle import MerkleTree, compute_merkle_root

GENESIS_HASH = "0" * 64


@dataclass
class Vote:
    voter_hash: str
    candidate_id: str
    booth_id: str
    machine_id: str
    timestamp: float
    machine_sig: str  # Ed25519 sig from voting machine


@dataclass
class Block:
    index: int
    votes: List[dict]
    previous_hash: str
    timestamp: float
    sealed_by: str
    merkle_root: str
    block_hash: str = ""
    sealer_sig: str = ""


class ElectionBlockchain:
    """Proof-of-Authority blockchain engine for election vote tallying."""

    VOTES_PER_BLOCK: int = 5

    def __init__(
        self,
        sealer_id: str,
        sealer_private_key: Ed25519PrivateKey,
        sealer_pubkey_hex: str,
        db_path: str = "blockchain.db",
    ):
        self.sealer_id = sealer_id
        self._sealer_private_key = sealer_private_key
        self.sealer_pubkey_hex = sealer_pubkey_hex
        self.db_path = db_path

        self._chain: List[Block] = []
        self._pending_votes: List[Vote] = []
        self._used_voter_hashes: Set[str] = set()
        self._registered_machines: Dict[str, str] = {}  # machine_id -> pubkey_hex

        self._init_db()
        self._load_chain()

        if not self._chain:
            self._create_genesis_block()

    def _get_conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self):
        with self._get_conn() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS blocks (
                    block_index  INTEGER PRIMARY KEY,
                    block_hash   TEXT NOT NULL UNIQUE,
                    block_data   TEXT NOT NULL,
                    created_at   REAL
                );

                CREATE TABLE IF NOT EXISTS used_voters (
                    voter_hash TEXT PRIMARY KEY
                );

                CREATE TABLE IF NOT EXISTS trusted_machines (
                    machine_id    TEXT PRIMARY KEY,
                    pubkey_hex    TEXT NOT NULL,
                    registered_at REAL
                );
            """)

    def _load_chain(self):
        """Load existing chain from DB."""
        with self._get_conn() as conn:
            rows = conn.execute(
                "SELECT block_data FROM blocks ORDER BY block_index ASC"
            ).fetchall()
            for row in rows:
                block_dict = json.loads(row["block_data"])
                block = Block(**block_dict)
                self._chain.append(block)

            # Load used voter hashes
            voter_rows = conn.execute("SELECT voter_hash FROM used_voters").fetchall()
            self._used_voter_hashes = {r["voter_hash"] for r in voter_rows}

            # Load registered machines
            machine_rows = conn.execute(
                "SELECT machine_id, pubkey_hex FROM trusted_machines"
            ).fetchall()
            for row in machine_rows:
                self._registered_machines[row["machine_id"]] = row["pubkey_hex"]

    def _create_genesis_block(self):
        """Create and persist the genesis block."""
        genesis = Block(
            index=0,
            votes=[],
            previous_hash=GENESIS_HASH,
            timestamp=time.time(),
            sealed_by=self.sealer_id,
            merkle_root="0" * 64,
            block_hash="",
            sealer_sig="",
        )
        genesis.block_hash = self._compute_block_hash(genesis)
        genesis.sealer_sig = sign_data(self._sealer_private_key, genesis.block_hash)
        self._persist_block(genesis)
        self._chain.append(genesis)

    def _compute_block_hash(self, block: Block) -> str:
        """Compute SHA-256 hash of block's canonical JSON."""
        canonical = {
            "index": block.index,
            "votes": block.votes,
            "previous_hash": block.previous_hash,
            "timestamp": block.timestamp,
            "sealed_by": block.sealed_by,
            "merkle_root": block.merkle_root,
        }
        return sha256(json.dumps(canonical, sort_keys=True))

    def _persist_block(self, block: Block):
        """Persist block to SQLite."""
        block_dict = {
            "index": block.index,
            "votes": block.votes,
            "previous_hash": block.previous_hash,
            "timestamp": block.timestamp,
            "sealed_by": block.sealed_by,
            "merkle_root": block.merkle_root,
            "block_hash": block.block_hash,
            "sealer_sig": block.sealer_sig,
        }
        with self._get_conn() as conn:
            conn.execute(
                """INSERT OR REPLACE INTO blocks
                   (block_index, block_hash, block_data, created_at)
                   VALUES (?, ?, ?, ?)""",
                (block.index, block.block_hash, json.dumps(block_dict), time.time()),
            )

    def register_machine(self, machine_id: str, pubkey_hex: str):
        """Register a voting machine's public key."""
        self._registered_machines[machine_id] = pubkey_hex
        with self._get_conn() as conn:
            conn.execute(
                """INSERT OR REPLACE INTO trusted_machines
                   (machine_id, pubkey_hex, registered_at)
                   VALUES (?, ?, ?)""",
                (machine_id, pubkey_hex, time.time()),
            )

    def _seal_block(self) -> Block:
        """Seal current pending votes into a new block."""
        vote_dicts = [
            {
                "voter_hash": v.voter_hash,
                "candidate_id": v.candidate_id,
                "booth_id": v.booth_id,
                "machine_id": v.machine_id,
                "timestamp": v.timestamp,
                "machine_sig": v.machine_sig,
            }
            for v in self._pending_votes
        ]

        # Build Merkle tree from JSON strings
        vote_strings = [json.dumps(vd, sort_keys=True) for vd in vote_dicts]
        merkle_root = compute_merkle_root(vote_strings)

        prev_hash = self._chain[-1].block_hash if self._chain else GENESIS_HASH
        block_index = len(self._chain)

        block = Block(
            index=block_index,
            votes=vote_dicts,
            previous_hash=prev_hash,
            timestamp=time.time(),
            sealed_by=self.sealer_id,
            merkle_root=merkle_root,
            block_hash="",
            sealer_sig="",
        )

        block.block_hash = self._compute_block_hash(block)
        block.sealer_sig = sign_data(self._sealer_private_key, block.block_hash)

        self._persist_block(block)

        # Record voter hashes
        with self._get_conn() as conn:
            conn.executemany(
                "INSERT OR IGNORE INTO used_voters (voter_hash) VALUES (?)",
                [(v.voter_hash,) for v in self._pending_votes],
            )

        self._chain.append(block)
        self._pending_votes.clear()
        return block

    def add_vote(self, vote: Vote) -> dict:
        """
        Add a vote to the pending pool.

        1. Verify machine is registered
        2. Verify machine Ed25519 signature
        3. Check voter_hash not in used set
        4. Add to pending_votes
        5. Auto-seal if pending >= VOTES_PER_BLOCK

        Returns: {success, pending, block_sealed, block_index?, block_hash?, merkle_root?}
        """
        # 1. Verify machine registered
        if vote.machine_id not in self._registered_machines:
            return {"success": False, "error": f"Machine '{vote.machine_id}' not registered"}

        # 2. Verify machine signature
        # The voting machine signs with voter_hash="" because voter_hash is
        # derived server-side from the token after consumption; the machine
        # never sees it (privacy by design).
        machine_pubkey_hex = self._registered_machines[vote.machine_id]
        sign_payload = {
            "voter_hash": "",
            "candidate_id": vote.candidate_id,
            "booth_id": vote.booth_id,
            "machine_id": vote.machine_id,
            "timestamp": vote.timestamp,
        }
        if not verify_signature_hex(machine_pubkey_hex, sign_payload, vote.machine_sig):
            return {"success": False, "error": "Invalid machine signature"}

        # 3. Check double vote
        if vote.voter_hash in self._used_voter_hashes:
            return {"success": False, "error": "Voter has already voted"}

        # 4. Add to pending
        self._used_voter_hashes.add(vote.voter_hash)
        self._pending_votes.append(vote)

        # 5. Auto-seal
        if len(self._pending_votes) >= self.VOTES_PER_BLOCK:
            block = self._seal_block()
            return {
                "success": True,
                "pending": 0,
                "block_sealed": True,
                "block_index": block.index,
                "block_hash": block.block_hash,
                "merkle_root": block.merkle_root,
            }

        return {
            "success": True,
            "pending": len(self._pending_votes),
            "block_sealed": False,
        }

    def force_seal(self) -> Optional[Block]:
        """Seal remaining pending votes (election close). Returns None if no pending."""
        if not self._pending_votes:
            return None
        return self._seal_block()

    def get_merkle_proof(self, voter_hash: str) -> Optional[dict]:
        """
        Find a vote in the sealed chain by voter_hash and return its Merkle proof.

        Returns: {block_index, block_hash, merkle_root, vote_index, merkle_proof, vote_json}
        """
        for block in self._chain[1:]:  # Skip genesis
            for idx, vote_dict in enumerate(block.votes):
                if vote_dict.get("voter_hash") == voter_hash:
                    vote_strings = [
                        json.dumps(vd, sort_keys=True) for vd in block.votes
                    ]
                    tree = MerkleTree(vote_strings)
                    proof = tree.get_proof(idx)
                    vote_json = json.dumps(vote_dict, sort_keys=True)
                    return {
                        "block_index": block.index,
                        "block_hash": block.block_hash,
                        "merkle_root": block.merkle_root,
                        "vote_index": idx,
                        "merkle_proof": proof,
                        "vote_json": vote_json,
                    }
        return None

    def is_chain_valid(self, trusted_sealer_pubkeys: dict = None) -> dict:
        """
        Validate the entire chain.

        Checks: hash integrity, chain linkage, sealer signatures, Merkle roots.
        Returns: {valid: bool, blocks_checked: int, issues: list}
        """
        issues = []
        blocks_checked = 0

        if trusted_sealer_pubkeys is None:
            trusted_sealer_pubkeys = {self.sealer_id: self.sealer_pubkey_hex}

        for i, block in enumerate(self._chain):
            blocks_checked += 1

            # Check block hash
            expected_hash = self._compute_block_hash(block)
            if block.block_hash != expected_hash:
                issues.append(f"Block {i}: hash mismatch (expected {expected_hash[:8]}...)")

            # Check chain linkage
            if i > 0:
                prev_block = self._chain[i - 1]
                if block.previous_hash != prev_block.block_hash:
                    issues.append(f"Block {i}: previous_hash mismatch")

            # Check sealer signature
            if block.sealer_sig:
                sealer_pubkey_hex = trusted_sealer_pubkeys.get(block.sealed_by)
                if sealer_pubkey_hex:
                    if not verify_signature_hex(
                        sealer_pubkey_hex, block.block_hash, block.sealer_sig
                    ):
                        issues.append(f"Block {i}: invalid sealer signature")
                else:
                    issues.append(f"Block {i}: unknown sealer '{block.sealed_by}'")

            # Check Merkle root (skip genesis)
            if i > 0 and block.votes:
                vote_strings = [json.dumps(vd, sort_keys=True) for vd in block.votes]
                computed_root = compute_merkle_root(vote_strings)
                if computed_root != block.merkle_root:
                    issues.append(f"Block {i}: Merkle root mismatch")

        return {
            "valid": len(issues) == 0,
            "blocks_checked": blocks_checked,
            "issues": issues,
        }

    def get_results(self) -> dict:
        """Tally votes from sealed blocks only."""
        tally: Dict[str, int] = {}
        total = 0
        for block in self._chain[1:]:  # Skip genesis
            for vote_dict in block.votes:
                cid = vote_dict.get("candidate_id", "UNKNOWN")
                tally[cid] = tally.get(cid, 0) + 1
                total += 1
        return {
            "tally": tally,
            "total_votes": total,
            "blocks_sealed": len(self._chain) - 1,
        }

    def to_dict(self) -> dict:
        """Return full serializable representation of the chain."""
        return {
            "sealer_id": self.sealer_id,
            "sealer_pubkey_hex": self.sealer_pubkey_hex,
            "chain_length": len(self._chain),
            "pending_votes": len(self._pending_votes),
            "blocks": [
                {
                    "index": b.index,
                    "votes": b.votes,
                    "previous_hash": b.previous_hash,
                    "timestamp": b.timestamp,
                    "sealed_by": b.sealed_by,
                    "merkle_root": b.merkle_root,
                    "block_hash": b.block_hash,
                    "sealer_sig": b.sealer_sig,
                }
                for b in self._chain
            ],
        }

    @property
    def chain(self) -> List[Block]:
        return self._chain

    @property
    def pending_count(self) -> int:
        return len(self._pending_votes)
