"""
central_server/central_node.py — National aggregation server.

Receives blocks from all booths, validates them, and provides
a unified national results view.
"""

import os
import sys
import json
import sqlite3
import time
import logging
from functools import wraps

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from flask import Flask, request, jsonify
from flask_socketio import SocketIO

from config import Config
from core.crypto import sha256, verify_signature_hex
from core.merkle import compute_merkle_root

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# ─── Flask App ───────────────────────────────────────────────────────────────
app = Flask(__name__)
app.config["SECRET_KEY"] = Config.SECRET_KEY
socketio = SocketIO(app, async_mode="eventlet", cors_allowed_origins="*")

CENTRAL_DB = "data/central_election.db"

os.makedirs("data", exist_ok=True)


# ─── Database ────────────────────────────────────────────────────────────────
def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(CENTRAL_DB)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with get_conn() as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS registered_booths (
                booth_id      TEXT PRIMARY KEY,
                token         TEXT NOT NULL,
                name          TEXT,
                location      TEXT,
                sealer_pub    TEXT,
                registered_at REAL,
                last_seen     REAL
            );

            CREATE TABLE IF NOT EXISTS booth_blocks (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                booth_id    TEXT NOT NULL,
                block_index INTEGER NOT NULL,
                block_hash  TEXT NOT NULL UNIQUE,
                prev_hash   TEXT,
                merkle_root TEXT,
                sealer_id   TEXT,
                sealer_sig  TEXT,
                votes_count INTEGER,
                block_data  TEXT NOT NULL,
                received_at REAL,
                verified    INTEGER DEFAULT 0,
                UNIQUE(booth_id, block_index)
            );

            CREATE TABLE IF NOT EXISTS national_voters (
                voter_hash  TEXT PRIMARY KEY,
                booth_id    TEXT NOT NULL,
                block_index INTEGER
            );

            CREATE TABLE IF NOT EXISTS audit_log (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                booth_id   TEXT,
                event      TEXT,
                detail     TEXT,
                severity   TEXT DEFAULT 'INFO',
                created_at REAL
            );
        """)


init_db()

# Pre-register booths from config
with get_conn() as conn:
    for bid, bconf in Config.BOOTHS.items():
        conn.execute(
            """INSERT OR IGNORE INTO registered_booths
               (booth_id, token, name, location, registered_at)
               VALUES (?, ?, ?, ?, ?)""",
            (
                bid,
                bconf.get("token", ""),
                bconf.get("name", ""),
                bconf.get("location", ""),
                time.time(),
            ),
        )


# ─── Auth Helpers ────────────────────────────────────────────────────────────
def _validate_booth(booth_id: str, booth_token: str) -> bool:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT token FROM registered_booths WHERE booth_id = ?",
            (booth_id,),
        ).fetchone()
    return row is not None and row["token"] == booth_token


def require_booth(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        booth_id = request.headers.get("X-Booth-ID", "")
        booth_token = request.headers.get("X-Booth-Token", "")
        if not _validate_booth(booth_id, booth_token):
            return jsonify({"error": "Unauthorized booth"}), 403
        return f(*args, **kwargs)
    return decorated


def require_admin(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if request.headers.get("X-Admin-Secret") != Config.ADMIN_SECRET:
            return jsonify({"error": "Unauthorized"}), 403
        return f(*args, **kwargs)
    return decorated


def audit_log(booth_id: str, event: str, detail: str, severity: str = "INFO"):
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO audit_log (booth_id, event, detail, severity, created_at)
               VALUES (?, ?, ?, ?, ?)""",
            (booth_id, event, detail, severity, time.time()),
        )


# ─── Block Validation ────────────────────────────────────────────────────────
def _compute_block_hash(block: dict) -> str:
    canonical = {
        "index": block["index"],
        "votes": block["votes"],
        "previous_hash": block["previous_hash"],
        "timestamp": block["timestamp"],
        "sealed_by": block["sealed_by"],
        "merkle_root": block["merkle_root"],
    }
    return sha256(json.dumps(canonical, sort_keys=True))


def validate_and_store_block(booth_id: str, block: dict, sealer_pubkey: str = "") -> dict:
    """
    Validate a block from a booth and store it.

    1. Compute + verify block hash
    2. Verify sealer Ed25519 signature
    3. Verify Merkle root
    4. Check cross-booth double votes
    5. Store block and voter hashes
    """
    issues = []

    # 1. Block hash check
    computed_hash = _compute_block_hash(block)
    if computed_hash != block.get("block_hash"):
        issues.append("Block hash mismatch")

    # 2. Sealer signature
    if sealer_pubkey and block.get("sealer_sig"):
        if not verify_signature_hex(sealer_pubkey, block["block_hash"], block["sealer_sig"]):
            issues.append("Invalid sealer signature")

    # 3. Merkle root
    votes = block.get("votes", [])
    if votes:
        vote_strings = [json.dumps(vd, sort_keys=True) for vd in votes]
        computed_root = compute_merkle_root(vote_strings)
        if computed_root != block.get("merkle_root"):
            issues.append("Merkle root mismatch")

    # 4. Cross-booth double vote check
    cross_booth_voters = []
    with get_conn() as conn:
        for vote in votes:
            voter_hash = vote.get("voter_hash")
            if voter_hash:
                existing = conn.execute(
                    "SELECT booth_id FROM national_voters WHERE voter_hash = ?",
                    (voter_hash,),
                ).fetchone()
                if existing and existing["booth_id"] != booth_id:
                    issues.append(f"Cross-booth double vote: {voter_hash[:8]}...")
                    cross_booth_voters.append(voter_hash)

    if issues:
        severity = "ERROR" if cross_booth_voters else "WARNING"
        audit_log(booth_id, "BLOCK_INVALID", "; ".join(issues), severity)
        return {"accepted": False, "issues": issues}

    # 5. Store block
    with get_conn() as conn:
        try:
            conn.execute(
                """INSERT OR IGNORE INTO booth_blocks
                   (booth_id, block_index, block_hash, prev_hash, merkle_root,
                    sealer_id, sealer_sig, votes_count, block_data, received_at, verified)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    booth_id,
                    block.get("index"),
                    block.get("block_hash"),
                    block.get("previous_hash"),
                    block.get("merkle_root"),
                    block.get("sealed_by"),
                    block.get("sealer_sig"),
                    len(votes),
                    json.dumps(block),
                    time.time(),
                    1,
                ),
            )
            for vote in votes:
                voter_hash = vote.get("voter_hash")
                if voter_hash:
                    conn.execute(
                        """INSERT OR IGNORE INTO national_voters
                           (voter_hash, booth_id, block_index)
                           VALUES (?, ?, ?)""",
                        (voter_hash, booth_id, block.get("index")),
                    )
        except sqlite3.IntegrityError as e:
            # Block already exists — idempotent
            logger.info(f"[Central] Block already stored: {e}")

    # Update last_seen for booth
    with get_conn() as conn:
        conn.execute(
            "UPDATE registered_booths SET last_seen = ? WHERE booth_id = ?",
            (time.time(), booth_id),
        )

    # Update sealer pubkey if provided
    if sealer_pubkey:
        with get_conn() as conn:
            conn.execute(
                "UPDATE registered_booths SET sealer_pub = ? WHERE booth_id = ?",
                (sealer_pubkey, booth_id),
            )

    audit_log(booth_id, "BLOCK_RECEIVED", f"Block {block.get('index')} stored")
    socketio.emit("central_event", {
        "event": "BLOCK_RECEIVED",
        "booth_id": booth_id,
        "block_index": block.get("index"),
        "block_hash": block.get("block_hash"),
    })

    return {"accepted": True, "issues": []}


# ─── API Endpoints ───────────────────────────────────────────────────────────
@app.route("/health", methods=["GET"])
def health():
    """Unauthenticated liveness probe for Docker / load-balancer health checks."""
    return jsonify({"status": "ok"}), 200


@app.route("/api/ping", methods=["GET"])
@require_booth
def ping():
    """Connectivity check for booth sync managers."""
    booth_id = request.headers.get("X-Booth-ID")
    with get_conn() as conn:
        conn.execute(
            "UPDATE registered_booths SET last_seen = ? WHERE booth_id = ?",
            (time.time(), booth_id),
        )
    return jsonify({"status": "ok", "booth_id": booth_id}), 200


@app.route("/api/receive_block", methods=["POST"])
@require_booth
def receive_block():
    """Accept a single sealed block from a booth."""
    data = request.get_json(force=True)
    booth_id = request.headers.get("X-Booth-ID")
    block = data.get("block")
    sealer_pubkey = data.get("sealer_pubkey", "")

    if not block:
        return jsonify({"error": "Missing block data"}), 400

    result = validate_and_store_block(booth_id, block, sealer_pubkey)
    status = 200 if result["accepted"] else 422
    return jsonify(result), status


@app.route("/api/receive_full_chain", methods=["POST"])
@require_booth
def receive_full_chain():
    """Accept a full chain from a booth (recovery sync)."""
    data = request.get_json(force=True)
    booth_id = request.headers.get("X-Booth-ID")
    chain = data.get("chain", [])

    stored = 0
    for block in chain:
        if block.get("index", 0) == 0:
            continue  # Skip genesis
        result = validate_and_store_block(booth_id, block)
        if result["accepted"]:
            stored += 1

    socketio.emit("central_event", {
        "event": "FULL_CHAIN_RECEIVED",
        "booth_id": booth_id,
        "blocks_stored": stored,
    })
    return jsonify({"accepted": True, "blocks_stored": stored}), 200


@app.route("/api/register_sealer", methods=["POST"])
@require_booth
def register_sealer():
    """Register or update a booth's sealer public key."""
    data = request.get_json(force=True)
    booth_id = request.headers.get("X-Booth-ID")
    sealer_pub = data.get("sealer_pubkey_hex", "")

    with get_conn() as conn:
        conn.execute(
            "UPDATE registered_booths SET sealer_pub = ? WHERE booth_id = ?",
            (sealer_pub, booth_id),
        )
    return jsonify({"success": True}), 200


@app.route("/api/national_results", methods=["GET"])
def national_results():
    """Aggregate vote tally across all booths."""
    with get_conn() as conn:
        blocks = conn.execute(
            "SELECT block_data FROM booth_blocks WHERE verified = 1"
        ).fetchall()

    tally = {}
    total = 0
    for row in blocks:
        block = json.loads(row["block_data"])
        for vote in block.get("votes", []):
            cid = vote.get("candidate_id", "UNKNOWN")
            tally[cid] = tally.get(cid, 0) + 1
            total += 1

    candidates = Config.CANDIDATES
    result_list = [
        {"id": cid, "name": candidates.get(cid, cid), "votes": tally.get(cid, 0)}
        for cid in candidates
    ]

    return jsonify({
        "tally": tally,
        "results": result_list,
        "total_votes": total,
        "candidate_names": candidates,
    }), 200


@app.route("/api/booth_status", methods=["GET"])
def booth_status():
    """Per-booth status."""
    with get_conn() as conn:
        rows = conn.execute("SELECT * FROM registered_booths").fetchall()
        booth_data = []
        for row in rows:
            block_count = conn.execute(
                "SELECT COUNT(*) FROM booth_blocks WHERE booth_id = ?",
                (row["booth_id"],),
            ).fetchone()[0]
            vote_count = conn.execute(
                "SELECT COUNT(*) FROM national_voters WHERE booth_id = ?",
                (row["booth_id"],),
            ).fetchone()[0]
            booth_data.append({
                "booth_id": row["booth_id"],
                "name": row["name"],
                "location": row["location"],
                "last_seen": row["last_seen"],
                "blocks_received": block_count,
                "votes_received": vote_count,
            })

    return jsonify({"booths": booth_data}), 200


@app.route("/api/all_blocks", methods=["GET"])
def all_blocks():
    """All blocks grouped by booth."""
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT booth_id, block_data FROM booth_blocks ORDER BY booth_id, block_index"
        ).fetchall()

    grouped = {}
    for row in rows:
        bid = row["booth_id"]
        if bid not in grouped:
            grouped[bid] = []
        grouped[bid].append(json.loads(row["block_data"]))

    return jsonify(grouped), 200


@app.route("/api/block/<booth_id>/<int:index>", methods=["GET"])
def get_block(booth_id: str, index: int):
    """Get a single block by booth and index."""
    with get_conn() as conn:
        row = conn.execute(
            "SELECT block_data FROM booth_blocks WHERE booth_id = ? AND block_index = ?",
            (booth_id, index),
        ).fetchone()
    if row is None:
        return jsonify({"error": "Block not found"}), 404
    return jsonify(json.loads(row["block_data"])), 200


@app.route("/api/verify_receipt/<receipt>", methods=["GET"])
def verify_receipt(receipt: str):
    """National receipt verification."""
    prefix = receipt.replace("-", "").lower()
    if len(prefix) != 16:
        return jsonify({"valid": False, "reason": "Invalid receipt format"}), 400

    with get_conn() as conn:
        blocks = conn.execute(
            "SELECT booth_id, block_data FROM booth_blocks WHERE verified = 1"
        ).fetchall()

    for row in blocks:
        block = json.loads(row["block_data"])
        for vote in block.get("votes", []):
            if vote.get("voter_hash", "").startswith(prefix):
                return jsonify({
                    "valid": True,
                    "booth_id": row["booth_id"],
                    "block_index": block["index"],
                    "candidate_id": vote["candidate_id"],
                }), 200

    return jsonify({"valid": False, "reason": "Receipt not found nationally"}), 404


@app.route("/api/trusted_sealers", methods=["GET"])
def trusted_sealers():
    """Return all registered sealer public keys."""
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT booth_id, sealer_pub FROM registered_booths WHERE sealer_pub IS NOT NULL"
        ).fetchall()
    return jsonify({row["booth_id"]: row["sealer_pub"] for row in rows}), 200


@app.route("/api/audit_log", methods=["GET"])
@require_admin
def get_audit_log():
    """Return audit log entries."""
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM audit_log ORDER BY created_at DESC LIMIT 500"
        ).fetchall()
    return jsonify([dict(r) for r in rows]), 200


# ─── WebSocket ────────────────────────────────────────────────────────────────
@socketio.on("connect")
def on_connect():
    logger.info(f"[Central SocketIO] Client connected: {request.sid}")


@socketio.on("disconnect")
def on_disconnect():
    logger.info(f"[Central SocketIO] Client disconnected: {request.sid}")


# ─── Entry Point ─────────────────────────────────────────────────────────────
def create_app():
    return app, socketio


if __name__ == "__main__":
    logger.info(f"[CentralNode] Starting on port {Config.CENTRAL_PORT}")
    socketio.run(app, host="0.0.0.0", port=Config.CENTRAL_PORT, debug=False)
