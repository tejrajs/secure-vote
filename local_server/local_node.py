"""
local_server/local_node.py — Flask + SocketIO booth LAN server.

Manages vote submission, token issuance, blockchain, and sync.
"""

import os
import sys
import json
import logging
from functools import wraps

# Add project root to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from flask import Flask, request, jsonify
from flask_socketio import SocketIO, emit

from config import Config
from core.crypto import (
    load_or_generate_private_key,
    public_key_to_hex,
    generate_receipt,
    sha256,
)
from core.blockchain import ElectionBlockchain, Vote
from core.voter_auth import VoterAuthSystem
from local_server.sync_queue import SyncQueue
from local_server.sync_manager import SyncManager
from local_server.status_leds import StatusLEDs

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# ─── Initialize Flask ────────────────────────────────────────────────────────
app = Flask(__name__)
app.config["SECRET_KEY"] = Config.SECRET_KEY
socketio = SocketIO(app, async_mode="eventlet", cors_allowed_origins="*")

# ─── Load Keys ───────────────────────────────────────────────────────────────
os.makedirs("keys", exist_ok=True)
os.makedirs("data", exist_ok=True)

sealer_private_key = load_or_generate_private_key(Config.LOCAL_SEALER_KEY_PATH)
sealer_pubkey_hex = public_key_to_hex(sealer_private_key.public_key())

# ─── Initialize Core Systems ─────────────────────────────────────────────────
blockchain = ElectionBlockchain(
    sealer_id=Config.BOOTH_ID,
    sealer_private_key=sealer_private_key,
    sealer_pubkey_hex=sealer_pubkey_hex,
    db_path=Config.get_blockchain_db(),
)

voter_auth = VoterAuthSystem(
    db_path=Config.get_voter_auth_db(),
    vote_salt=Config.VOTE_SALT,
)

sync_queue = SyncQueue(db_path=Config.get_sync_db())

# ─── Auto-load voter roll ─────────────────────────────────────────────────────
_VOTER_ROLL_PATH = "data/voter_roll.csv"
if os.path.exists(_VOTER_ROLL_PATH) and voter_auth.get_stats()["registered_voters"] == 0:
    _voter_ids = []
    with open(_VOTER_ROLL_PATH) as _f:
        for _line in _f:
            _vid = _line.strip()
            if _vid:
                _voter_ids.append(_vid)
    if _voter_ids:
        voter_auth.register_voters_bulk(_voter_ids)
        logger.info(f"[LocalNode] Auto-loaded {len(_voter_ids)} voters from {_VOTER_ROLL_PATH}")

# ─── Auto-register officers and machines whose key files are on disk ──────────
for _key_file in os.listdir("keys"):
    if _key_file.startswith("officer_") and _key_file.endswith(".pem"):
        _oid = _key_file[len("officer_"):-len(".pem")]
        _opriv = load_or_generate_private_key(f"keys/{_key_file}")
        _opub = public_key_to_hex(_opriv.public_key())
        voter_auth.register_officer(_oid, _opub)
        logger.info(f"[LocalNode] Auto-registered officer {_oid}")
    elif _key_file.startswith("machine_") and _key_file.endswith(".pem"):
        _mid = _key_file[len("machine_"):-len(".pem")]
        _mpriv = load_or_generate_private_key(f"keys/{_key_file}")
        _mpub = public_key_to_hex(_mpriv.public_key())
        blockchain.register_machine(_mid, _mpub)
        voter_auth.register_machine(_mid, _mpub)
        logger.info(f"[LocalNode] Auto-registered machine {_mid}")

sync_manager = SyncManager(
    central_url=Config.CENTRAL_SERVER_URL,
    booth_id=Config.BOOTH_ID,
    booth_token=Config.BOOTH_TOKEN,
    sync_queue=sync_queue,
    sealer_pubkey_hex=sealer_pubkey_hex,
)

leds = StatusLEDs(enabled=Config.HARDWARE.get("leds_enabled", False))

_election_closed = False


# ─── Auth Helpers ────────────────────────────────────────────────────────────
def require_admin(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if request.headers.get("X-Admin-Secret") != Config.ADMIN_SECRET:
            return jsonify({"error": "Unauthorized"}), 403
        return f(*args, **kwargs)
    return decorated


# ─── WebSocket Helpers ───────────────────────────────────────────────────────
def broadcast_event(event_type: str, extra: dict = None):
    payload = {
        "event": event_type,
        "booth": Config.BOOTH_ID,
        "total": blockchain.get_results()["total_votes"],
        "pending": blockchain.pending_count,
        "chain_len": len(blockchain.chain),
    }
    if extra:
        payload.update(extra)
    socketio.emit("election_event", payload)


# ─── Public API Endpoints ────────────────────────────────────────────────────
@app.route("/api/submit_vote", methods=["POST"])
def submit_vote():
    """Accept a signed vote from a voting machine."""
    if _election_closed:
        return jsonify({"error": "Election is closed"}), 403

    data = request.get_json(force=True)
    token = data.get("token")
    machine_id = data.get("machine_id")
    candidate_id = data.get("candidate_id")
    timestamp = data.get("timestamp")
    machine_sig = data.get("machine_sig")

    if not all([token, machine_id, candidate_id, timestamp, machine_sig]):
        return jsonify({"error": "Missing required fields"}), 400

    # 1. Consume token
    token_result = voter_auth.consume_token(token, Config.BOOTH_ID)
    if not token_result["valid"]:
        return jsonify({"error": token_result["reason"]}), 403

    voter_hash = token_result["voter_hash"]

    # 2. Validate candidate
    if candidate_id not in Config.CANDIDATES:
        return jsonify({"error": f"Invalid candidate '{candidate_id}'"}), 400

    # 3. Create and submit vote
    vote = Vote(
        voter_hash=voter_hash,
        candidate_id=candidate_id,
        booth_id=Config.BOOTH_ID,
        machine_id=machine_id,
        timestamp=float(timestamp),
        machine_sig=machine_sig,
    )

    vote_result = blockchain.add_vote(vote)
    if not vote_result.get("success"):
        return jsonify({"error": vote_result.get("error", "Vote rejected")}), 409

    receipt = generate_receipt(voter_hash)

    response = {
        "success": True,
        "receipt": receipt,
        "pending": vote_result["pending"],
        "block_sealed": vote_result.get("block_sealed", False),
    }

    # 4. Handle block sealed
    if vote_result.get("block_sealed"):
        block_index = vote_result["block_index"]
        block_hash = vote_result["block_hash"]
        merkle_root = vote_result["merkle_root"]

        # Get full block data for sync
        chain_dict = blockchain.to_dict()
        block_data = chain_dict["blocks"][block_index]

        sync_queue.enqueue(
            booth_id=Config.BOOTH_ID,
            block_index=block_index,
            block_hash=block_hash,
            block_data=block_data,
        )

        if sync_manager.online:
            sync_manager.sync_pending()

        leds.set("chain_valid", True)

        response.update({
            "block_index": block_index,
            "block_hash": block_hash,
            "merkle_root": merkle_root,
        })

        broadcast_event("BLOCK_SEALED", {
            "receipt": receipt,
            "block_index": block_index,
            "block_hash": block_hash,
        })
    else:
        broadcast_event("VOTE_CAST", {"receipt": receipt})

    leds.set("vote_in_progress", False)
    return jsonify(response), 200


@app.route("/api/issue_token", methods=["POST"])
def issue_token():
    """Issue a one-time voter token (officer endpoint)."""
    if _election_closed:
        return jsonify({"error": "Election is closed"}), 403

    data = request.get_json(force=True)
    voter_id = data.get("voter_id")
    officer_id = data.get("officer_id")
    officer_sig = data.get("officer_sig")  # Officer authenticates themselves

    if not all([voter_id, officer_id]):
        return jsonify({"error": "Missing voter_id or officer_id"}), 400

    # Load officer key from key path (officer running on local machine)
    officer_key_path = f"keys/officer_{officer_id}.pem"
    if not os.path.exists(officer_key_path):
        return jsonify({"error": "Officer key not found"}), 403

    officer_private_key = load_or_generate_private_key(officer_key_path)
    result = voter_auth.issue_token(voter_id, officer_id, officer_private_key)

    if result["success"]:
        return jsonify(result), 200
    return jsonify(result), 400


@app.route("/api/block/<int:index>", methods=["GET"])
def get_block(index: int):
    """Get a single block by index."""
    chain = blockchain.to_dict()
    blocks = chain["blocks"]
    if index < 0 or index >= len(blocks):
        return jsonify({"error": "Block not found"}), 404
    return jsonify(blocks[index]), 200


@app.route("/api/chain", methods=["GET"])
def get_chain():
    """Get full chain JSON."""
    return jsonify(blockchain.to_dict()), 200


@app.route("/api/candidates", methods=["GET"])
def get_candidates():
    """List all candidates."""
    return jsonify({"candidates": Config.CANDIDATES}), 200


@app.route("/api/sealer_pubkey", methods=["GET"])
def get_sealer_pubkey():
    """Return this booth's sealer public key."""
    return jsonify({
        "booth_id": Config.BOOTH_ID,
        "sealer_pubkey_hex": sealer_pubkey_hex,
    }), 200


@app.route("/api/merkle_proof/<voter_hash>", methods=["GET"])
def get_merkle_proof(voter_hash: str):
    """Get Merkle proof for a specific voter."""
    proof = blockchain.get_merkle_proof(voter_hash)
    if proof is None:
        return jsonify({"error": "Voter hash not found in any sealed block"}), 404
    return jsonify(proof), 200


@app.route("/api/verify_receipt/<receipt>", methods=["GET"])
def verify_receipt(receipt: str):
    """Verify a voter receipt (8-char format XXXXXXXX-YYYYYYYY)."""
    # Receipt = first 16 chars of voter_hash (uppercase, split at 8)
    prefix = receipt.replace("-", "").lower()
    if len(prefix) != 16:
        return jsonify({"valid": False, "reason": "Invalid receipt format"}), 400

    chain = blockchain.to_dict()
    for block in chain["blocks"][1:]:  # Skip genesis
        for vote in block["votes"]:
            if vote["voter_hash"].startswith(prefix):
                return jsonify({
                    "valid": True,
                    "block_index": block["index"],
                    "block_hash": block["block_hash"],
                    "candidate_id": vote["candidate_id"],
                    "booth_id": vote["booth_id"],
                }), 200

    return jsonify({"valid": False, "reason": "Receipt not found"}), 404


@app.route("/api/results", methods=["GET"])
def get_results():
    """Return current vote tally."""
    return jsonify(blockchain.get_results()), 200


@app.route("/api/sync_status", methods=["GET"])
def get_sync_status():
    """Return sync manager status."""
    return jsonify(sync_manager.status()), 200


# ─── Admin Endpoints ─────────────────────────────────────────────────────────
@app.route("/api/admin/register_machine", methods=["POST"])
@require_admin
def register_machine():
    """Register a voting machine."""
    data = request.get_json(force=True)
    machine_id = data.get("machine_id")
    pubkey_hex = data.get("pubkey_hex")
    if not machine_id or not pubkey_hex:
        return jsonify({"error": "Missing machine_id or pubkey_hex"}), 400

    blockchain.register_machine(machine_id, pubkey_hex)
    voter_auth.register_machine(machine_id, pubkey_hex)
    return jsonify({"success": True, "machine_id": machine_id}), 200


@app.route("/api/admin/register_officer", methods=["POST"])
@require_admin
def register_officer():
    """Register a poll officer."""
    data = request.get_json(force=True)
    officer_id = data.get("officer_id")
    pubkey_hex = data.get("pubkey_hex")
    name = data.get("name", "")
    if not officer_id or not pubkey_hex:
        return jsonify({"error": "Missing officer_id or pubkey_hex"}), 400

    voter_auth.register_officer(officer_id, pubkey_hex, name)
    return jsonify({"success": True, "officer_id": officer_id}), 200


@app.route("/api/admin/register_voters", methods=["POST"])
@require_admin
def register_voters():
    """Bulk load voter roll."""
    data = request.get_json(force=True)
    voter_ids = data.get("voter_ids", [])
    if not isinstance(voter_ids, list):
        return jsonify({"error": "voter_ids must be a list"}), 400

    voter_auth.register_voters_bulk(voter_ids)
    return jsonify({"success": True, "registered": len(voter_ids)}), 200


@app.route("/api/admin/close_election", methods=["POST"])
@require_admin
def close_election():
    """Force seal pending votes and close election."""
    global _election_closed
    block = blockchain.force_seal()
    _election_closed = True
    leds.set("server_online", False)
    broadcast_event("ELECTION_CLOSED")
    result = {
        "success": True,
        "election_closed": True,
        "results": blockchain.get_results(),
    }
    if block:
        result["final_block"] = {
            "index": block.index,
            "hash": block.block_hash,
            "votes": len(block.votes),
        }
    return jsonify(result), 200


@app.route("/api/admin/force_sync", methods=["POST"])
@require_admin
def force_sync():
    """Manually push pending blocks to central."""
    result = sync_manager.sync_pending()
    return jsonify(result), 200


@app.route("/api/admin/validate_chain", methods=["GET"])
@require_admin
def validate_chain():
    """Run full chain validation."""
    result = blockchain.is_chain_valid()
    return jsonify(result), 200


# ─── WebSocket Events ─────────────────────────────────────────────────────────
@socketio.on("connect")
def on_connect():
    logger.info(f"[SocketIO] Client connected: {request.sid}")
    leds.set("server_online", True)


@socketio.on("disconnect")
def on_disconnect():
    logger.info(f"[SocketIO] Client disconnected: {request.sid}")


# ─── Entry Point ─────────────────────────────────────────────────────────────
def create_app():
    """Factory for testing."""
    return app, socketio


if __name__ == "__main__":
    sync_manager.start()
    leds.startup_sequence()
    leds.set("server_online", True)
    logger.info(
        f"[LocalNode] Starting booth {Config.BOOTH_ID} on "
        f"{Config.LOCAL_SERVER_HOST}:{Config.LOCAL_SERVER_PORT}"
    )
    socketio.run(
        app,
        host=Config.LOCAL_SERVER_HOST,
        port=Config.LOCAL_SERVER_PORT,
        debug=False,
    )
