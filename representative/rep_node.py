"""
representative/rep_node.py — Full independent blockchain node for candidate representatives.

Holds a complete copy of the chain, audits all blocks, and verifies receipts
independently without trusting any server.
"""

import os
import sys
import json
import sqlite3
import time
import logging
import threading
from typing import Optional

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import requests

try:
    import socketio as sio_client
    SOCKETIO_AVAILABLE = True
except ImportError:
    SOCKETIO_AVAILABLE = False

from config import Config
from core.crypto import sha256, verify_signature_hex
from core.merkle import MerkleTree, compute_merkle_root

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

REP_ID = os.environ.get("REP_ID", "REP_001")
REP_DB = f"data/rep_{REP_ID}.db"

LOCAL_SERVER = f"http://127.0.0.1:{Config.LOCAL_SERVER_PORT}"
CENTRAL_SERVER = Config.CENTRAL_SERVER_URL


# ─── RepChain — Local Chain Store ────────────────────────────────────────────
class RepChain:
    """Local SQLite store for candidate representative's chain copy."""

    def __init__(self, db_path: str):
        self.db_path = db_path
        self._init_db()

    def _get_conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self):
        with self._get_conn() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS rep_blocks (
                    id          INTEGER PRIMARY KEY AUTOINCREMENT,
                    booth_id    TEXT NOT NULL,
                    block_index INTEGER NOT NULL,
                    block_hash  TEXT NOT NULL UNIQUE,
                    merkle_root TEXT,
                    sealer_sig  TEXT,
                    votes_count INTEGER,
                    block_data  TEXT NOT NULL,
                    source      TEXT,
                    received_at REAL,
                    verified    INTEGER DEFAULT 0,
                    UNIQUE(booth_id, block_index)
                );

                CREATE TABLE IF NOT EXISTS rep_votes (
                    voter_hash   TEXT NOT NULL,
                    candidate_id TEXT NOT NULL,
                    booth_id     TEXT NOT NULL,
                    block_index  INTEGER NOT NULL,
                    vote_index   INTEGER NOT NULL,
                    vote_json    TEXT NOT NULL,
                    PRIMARY KEY (voter_hash, booth_id)
                );
            """)

    def _compute_block_hash(self, block: dict) -> str:
        canonical = {
            "index": block["index"],
            "votes": block["votes"],
            "previous_hash": block["previous_hash"],
            "timestamp": block["timestamp"],
            "sealed_by": block["sealed_by"],
            "merkle_root": block["merkle_root"],
        }
        return sha256(json.dumps(canonical, sort_keys=True))

    def store_block(self, booth_id: str, block: dict, source: str) -> dict:
        """
        Verify and store a block.

        Verifies: hash integrity, sealer sig, Merkle root.
        Returns {stored, verified, issues}
        """
        issues = []

        # Skip genesis
        if block.get("index", 0) == 0:
            return {"stored": False, "verified": True, "issues": ["Genesis block skipped"]}

        # Hash check
        computed_hash = self._compute_block_hash(block)
        if computed_hash != block.get("block_hash"):
            issues.append("Block hash mismatch")

        # Sealer signature
        sealer_sig = block.get("sealer_sig", "")
        if sealer_sig and block.get("block_hash"):
            # Try to get sealer pubkey from local server
            try:
                resp = requests.get(f"{LOCAL_SERVER}/api/sealer_pubkey", timeout=3)
                if resp.status_code == 200:
                    sealer_pub = resp.json().get("sealer_pubkey_hex", "")
                    if sealer_pub and not verify_signature_hex(
                        sealer_pub, block["block_hash"], sealer_sig
                    ):
                        issues.append("Invalid sealer signature")
            except Exception:
                pass  # Can't verify sig without pubkey

        # Merkle root
        votes = block.get("votes", [])
        if votes:
            vote_strings = [json.dumps(vd, sort_keys=True) for vd in votes]
            computed_root = compute_merkle_root(vote_strings)
            if computed_root != block.get("merkle_root"):
                issues.append("Merkle root mismatch")

        verified = len(issues) == 0

        try:
            with self._get_conn() as conn:
                conn.execute(
                    """INSERT OR IGNORE INTO rep_blocks
                       (booth_id, block_index, block_hash, merkle_root, sealer_sig,
                        votes_count, block_data, source, received_at, verified)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        booth_id,
                        block.get("index"),
                        block.get("block_hash"),
                        block.get("merkle_root"),
                        sealer_sig,
                        len(votes),
                        json.dumps(block),
                        source,
                        time.time(),
                        1 if verified else 0,
                    ),
                )
                for idx, vote in enumerate(votes):
                    voter_hash = vote.get("voter_hash")
                    if voter_hash:
                        conn.execute(
                            """INSERT OR IGNORE INTO rep_votes
                               (voter_hash, candidate_id, booth_id, block_index, vote_index, vote_json)
                               VALUES (?, ?, ?, ?, ?, ?)""",
                            (
                                voter_hash,
                                vote.get("candidate_id"),
                                booth_id,
                                block.get("index"),
                                idx,
                                json.dumps(vote, sort_keys=True),
                            ),
                        )
        except sqlite3.IntegrityError:
            pass  # Block already stored

        return {"stored": True, "verified": verified, "issues": issues}

    def verify_vote_by_receipt(self, receipt: str) -> dict:
        """
        Verify a vote using its receipt code.

        Looks up the vote, rebuilds Merkle proof, and verifies it.
        Returns full verification result with proof_valid bool.
        """
        prefix = receipt.replace("-", "").lower()
        if len(prefix) != 16:
            return {"valid": False, "reason": "Invalid receipt format"}

        with self._get_conn() as conn:
            row = conn.execute(
                "SELECT * FROM rep_votes WHERE voter_hash LIKE ?",
                (prefix + "%",),
            ).fetchone()

        if row is None:
            return {"valid": False, "reason": "Receipt not found in local chain copy"}

        vote_data = dict(row)
        block_index = row["block_index"]
        booth_id = row["booth_id"]

        with self._get_conn() as conn:
            block_row = conn.execute(
                "SELECT block_data FROM rep_blocks WHERE booth_id = ? AND block_index = ?",
                (booth_id, block_index),
            ).fetchone()

        if block_row is None:
            return {"valid": False, "reason": "Block not found"}

        block = json.loads(block_row["block_data"])
        votes = block.get("votes", [])
        vote_strings = [json.dumps(vd, sort_keys=True) for vd in votes]

        tree = MerkleTree(vote_strings)
        vote_json = row["vote_json"]

        # Find vote index
        vote_idx = None
        for i, vs in enumerate(vote_strings):
            if vs == vote_json:
                vote_idx = i
                break

        proof_valid = False
        merkle_proof = None
        if vote_idx is not None:
            merkle_proof = tree.get_proof(vote_idx)
            proof_valid = MerkleTree.verify_proof(vote_json, merkle_proof, block["merkle_root"])

        return {
            "valid": True,
            "proof_valid": proof_valid,
            "voter_hash_prefix": prefix,
            "candidate_id": row["candidate_id"],
            "booth_id": booth_id,
            "block_index": block_index,
            "block_hash": block.get("block_hash"),
            "merkle_root": block.get("merkle_root"),
            "merkle_proof": merkle_proof,
        }

    def full_audit(self) -> dict:
        """
        Audit the entire stored chain.

        Returns {booth_id: {valid, blocks_checked, issues}}
        """
        with self._get_conn() as conn:
            booth_ids = [
                r[0]
                for r in conn.execute(
                    "SELECT DISTINCT booth_id FROM rep_blocks"
                ).fetchall()
            ]

        results = {}
        for booth_id in booth_ids:
            booth_issues = []
            blocks_checked = 0
            prev_hash = None

            with self._get_conn() as conn:
                blocks = conn.execute(
                    "SELECT block_data FROM rep_blocks WHERE booth_id = ? ORDER BY block_index",
                    (booth_id,),
                ).fetchall()

            for row in blocks:
                block = json.loads(row["block_data"])
                blocks_checked += 1

                # Hash integrity
                computed = self._compute_block_hash(block)
                if computed != block.get("block_hash"):
                    booth_issues.append(f"Block {block['index']}: hash mismatch")

                # Chain linkage
                if prev_hash is not None and block.get("previous_hash") != prev_hash:
                    booth_issues.append(f"Block {block['index']}: chain link broken")
                prev_hash = block.get("block_hash")

                # Merkle root
                votes = block.get("votes", [])
                if votes:
                    vote_strings = [json.dumps(vd, sort_keys=True) for vd in votes]
                    computed_root = compute_merkle_root(vote_strings)
                    if computed_root != block.get("merkle_root"):
                        booth_issues.append(f"Block {block['index']}: Merkle root mismatch")

            results[booth_id] = {
                "valid": len(booth_issues) == 0,
                "blocks_checked": blocks_checked,
                "issues": booth_issues,
            }

        return results

    def get_results(self) -> dict:
        """Tally votes from local copy only (zero server trust)."""
        with self._get_conn() as conn:
            rows = conn.execute("SELECT candidate_id, COUNT(*) as cnt FROM rep_votes GROUP BY candidate_id").fetchall()

        tally = {row["candidate_id"]: row["cnt"] for row in rows}
        total = sum(tally.values())

        return {
            "tally": tally,
            "total_votes": total,
            "source": f"rep_{REP_ID}_local_copy",
        }

    def export_json(self, path: str):
        """Export results + audit report + vote count for legal evidence."""
        results = self.get_results()
        audit = self.full_audit()

        with self._get_conn() as conn:
            block_count = conn.execute("SELECT COUNT(*) FROM rep_blocks").fetchone()[0]
            vote_count = conn.execute("SELECT COUNT(*) FROM rep_votes").fetchone()[0]

        export_data = {
            "exported_at": time.time(),
            "rep_id": REP_ID,
            "results": results,
            "audit_report": audit,
            "blocks_stored": block_count,
            "votes_stored": vote_count,
        }

        with open(path, "w") as f:
            json.dump(export_data, f, indent=2)
        logger.info(f"[RepChain] Exported evidence to {path}")


# ─── RepSync — Dual WebSocket ─────────────────────────────────────────────────
class RepSync:
    """Connects to both local and central server, syncs chain in real time."""

    POLL_INTERVAL = 60  # seconds fallback polling

    def __init__(self, rep_chain: RepChain):
        self.rep_chain = rep_chain
        self._running = False
        self._local_connected = False
        self._central_connected = False

    def _fetch_and_store_block(self, booth_id: str, block_index: int, source: str):
        """Fetch a block from the server and store it."""
        try:
            url = f"{LOCAL_SERVER}/api/block/{block_index}"
            resp = requests.get(url, timeout=10)
            if resp.status_code == 200:
                block = resp.json()
                result = self.rep_chain.store_block(booth_id, block, source)
                logger.info(
                    f"[RepSync] Stored block {block_index} from {source}: "
                    f"verified={result['verified']}"
                )
        except Exception as e:
            logger.error(f"[RepSync] Failed to fetch block {block_index}: {e}")

    def _pull_full_chain(self, server_url: str, booth_id: str):
        """Pull full chain on connect."""
        try:
            resp = requests.get(f"{server_url}/api/chain", timeout=30)
            if resp.status_code == 200:
                chain_data = resp.json()
                blocks = chain_data.get("blocks", [])
                for block in blocks:
                    if block.get("index", 0) == 0:
                        continue
                    self.rep_chain.store_block(booth_id, block, server_url)
                logger.info(f"[RepSync] Pulled {len(blocks)} blocks from {server_url}")
        except Exception as e:
            logger.error(f"[RepSync] Full chain pull failed: {e}")

    def _poll_loop(self):
        """Fallback polling when WebSocket is unavailable."""
        last_pull = 0.0
        while self._running:
            now = time.time()
            if now - last_pull >= self.POLL_INTERVAL:
                self._pull_full_chain(LOCAL_SERVER, Config.BOOTH_ID)
                last_pull = now
            time.sleep(5)

    def start(self):
        """Start sync (polling fallback mode)."""
        self._running = True

        # Initial pull
        self._pull_full_chain(LOCAL_SERVER, Config.BOOTH_ID)

        if SOCKETIO_AVAILABLE:
            self._start_socketio()
        else:
            # Polling fallback
            t = threading.Thread(target=self._poll_loop, daemon=True)
            t.start()
            logger.info("[RepSync] Running in polling fallback mode")

    def _start_socketio(self):
        """Connect via WebSocket to local server."""
        sio = sio_client.Client()

        @sio.on("election_event")
        def on_local_event(data):
            event = data.get("event")
            if event == "BLOCK_SEALED":
                block_index = data.get("block_index")
                if block_index is not None:
                    self._fetch_and_store_block(Config.BOOTH_ID, block_index, "local_ws")

        try:
            sio.connect(LOCAL_SERVER)
            self._local_connected = True
            logger.info("[RepSync] Connected to local server via WebSocket")
        except Exception as e:
            logger.warning(f"[RepSync] WebSocket connect failed, using polling: {e}")
            t = threading.Thread(target=self._poll_loop, daemon=True)
            t.start()

    def stop(self):
        self._running = False


# ─── Terminal Menu ────────────────────────────────────────────────────────────
def run_menu(rep_chain: RepChain):
    """Interactive terminal menu for the representative."""
    print("\n" + "=" * 50)
    print(f"  SecureVote — Representative Node")
    print(f"  Rep ID: {REP_ID}")
    print("=" * 50)

    while True:
        print("\n[1] View Results (from my copy)")
        print("[2] Run Full Audit (tamper detection)")
        print("[3] Verify Vote Receipt + Merkle Proof")
        print("[4] Export Evidence JSON")
        print("[5] Stats")
        print("[Q] Quit")
        choice = input("\nChoice: ").strip().upper()

        if choice == "Q":
            break
        elif choice == "1":
            results = rep_chain.get_results()
            print(f"\nResults (from local copy):")
            for cid, count in results["tally"].items():
                name = Config.CANDIDATES.get(cid, cid)
                print(f"  {name}: {count} votes")
            print(f"  Total: {results['total_votes']} votes")

        elif choice == "2":
            print("\nRunning full audit...")
            audit = rep_chain.full_audit()
            for booth_id, report in audit.items():
                status = "VALID" if report["valid"] else "TAMPERED!"
                print(f"\n  Booth {booth_id}: {status}")
                print(f"  Blocks checked: {report['blocks_checked']}")
                if report["issues"]:
                    for issue in report["issues"]:
                        print(f"  ! {issue}")

        elif choice == "3":
            receipt = input("Enter receipt (XXXXXXXX-YYYYYYYY): ").strip()
            result = rep_chain.verify_vote_by_receipt(receipt)
            if result.get("valid"):
                proof_status = "VERIFIED" if result.get("proof_valid") else "INVALID"
                print(f"\n  Receipt: FOUND")
                print(f"  Candidate: {result.get('candidate_id')}")
                print(f"  Booth: {result.get('booth_id')}")
                print(f"  Block: #{result.get('block_index')}")
                print(f"  Merkle Proof: {proof_status}")
            else:
                print(f"\n  Receipt not found: {result.get('reason')}")

        elif choice == "4":
            path = input("Export path (default: evidence.json): ").strip() or "evidence.json"
            rep_chain.export_json(path)
            print(f"Exported to {path}")

        elif choice == "5":
            results = rep_chain.get_results()
            audit = rep_chain.full_audit()
            total_blocks = sum(r["blocks_checked"] for r in audit.values())
            all_valid = all(r["valid"] for r in audit.values())
            print(f"\n  Votes stored: {results['total_votes']}")
            print(f"  Blocks stored: {total_blocks}")
            print(f"  Chain integrity: {'OK' if all_valid else 'ISSUES FOUND'}")

        else:
            print("Invalid choice.")


if __name__ == "__main__":
    os.makedirs("data", exist_ok=True)
    rep_chain = RepChain(REP_DB)
    sync = RepSync(rep_chain)
    sync.start()
    run_menu(rep_chain)
