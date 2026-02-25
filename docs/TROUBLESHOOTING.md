# SecureVote — Troubleshooting Guide

---

## Table of Contents

1. [Local Server Issues](#1-local-server-issues)
2. [Voting Machine Issues](#2-voting-machine-issues)
3. [Officer Terminal Issues](#3-officer-terminal-issues)
4. [Sync and Connectivity Issues](#4-sync-and-connectivity-issues)
5. [Blockchain and Block Issues](#5-blockchain-and-block-issues)
6. [Central Server Issues](#6-central-server-issues)
7. [Smart Contract Issues](#7-smart-contract-issues)
8. [Database Issues](#8-database-issues)
9. [Key and Cryptography Issues](#9-key-and-cryptography-issues)
10. [Python and Dependency Issues](#10-python-and-dependency-issues)
11. [Diagnostic Commands Reference](#11-diagnostic-commands-reference)

---

## 1. Local Server Issues

### Server fails to start — "Address already in use"

```
OSError: [Errno 98] Address already in use
```

**Cause:** Another process is using port 5000.

```bash
# Find the process
lsof -i :5000
# or
ss -tlnp | grep 5000

# Kill it
kill -9 <PID>

# Restart
python local_server/local_node.py
```

**Alternate fix:** Change port in `config.py → LOCAL_SERVER_PORT`.

---

### Server starts but returns 500 on all requests

**Cause:** Database initialization error or missing `data/` directory.

```bash
# Check directory exists
ls data/

# Create if missing
mkdir -p data keys

# Run server with verbose logging
python -u local_server/local_node.py 2>&1 | head -50
```

---

### "Admin secret not set — using default" warning

**Cause:** `config.py → ADMIN_SECRET` is still `"change_in_production"`.

```bash
# Generate a proper secret
python -c "import secrets; print(secrets.token_hex(32))"
# Update config.py
```

---

### POST /api/submit_vote returns 403 "Election is closed"

**Cause:** `close_election` was called. The server must be restarted with a fresh database to accept new votes (not recommended — this is intentional protection).

---

### Server crashes with "No module named 'eventlet'"

```bash
pip install eventlet flask-socketio
```

---

## 2. Voting Machine Issues

### "Machine 'MACHINE_X' not registered" error

**Cause:** The machine's public key hasn't been registered with the local server.

```bash
# Re-register
MACHINE_ID="MACHINE_1A" python voting_machine/voting_app.py --register
# Enter admin secret when prompted
```

Or manually:

```bash
# Get the machine's public key
python -c "
from core.crypto import load_or_generate_private_key, public_key_to_hex
priv = load_or_generate_private_key('keys/machine_MACHINE_1A.pem')
print(public_key_to_hex(priv.public_key()))
"

# Register via API
curl -X POST http://localhost:5000/api/admin/register_machine \
  -H "X-Admin-Secret: $ADMIN_SECRET" \
  -d '{"machine_id": "MACHINE_1A", "pubkey_hex": "<above output>"}'
```

---

### "Invalid machine signature" error

**Cause:** Machine's private key changed (or a new key was generated) but the old public key is still registered.

```bash
# Re-register with the new key
MACHINE_ID="MACHINE_1A" python voting_machine/voting_app.py --register
```

**Prevention:** Always use `load_or_generate_private_key()` which loads existing keys rather than generating new ones.

---

### Machine cannot connect to local server

```bash
# Test connectivity
curl http://localhost:5000/api/candidates

# Check local server is running
ps aux | grep local_node

# If using hostname, ensure it resolves
ping booth1-server
```

**Fix:** Edit the `LOCAL_SERVER` variable in `voting_machine/voting_app.py` or set `LOCAL_SERVER_HOST` in config to the correct IP.

---

### Vote submitted but no receipt shown

**Cause:** The submission succeeded but the response wasn't displayed (UI issue in CLI mode).

```bash
# Check via API what receipts exist (look for recent votes)
curl http://localhost:5000/api/results
```

---

## 3. Officer Terminal Issues

### "Officer not registered or inactive" error when issuing token

**Cause:** The officer's public key hasn't been registered, or the officer was deactivated.

```bash
# Get officer public key
python -c "
from core.crypto import load_or_generate_private_key, public_key_to_hex
priv = load_or_generate_private_key('keys/officer_OFF001.pem')
print(public_key_to_hex(priv.public_key()))
"

# Register officer
curl -X POST http://localhost:5000/api/admin/register_officer \
  -H "X-Admin-Secret: $ADMIN_SECRET" \
  -d '{"officer_id": "OFF001", "pubkey_hex": "<above>", "name": "Chief Officer"}'
```

---

### "Voter not registered" error

**Cause:** The voter ID is not in the electoral roll.

```bash
# Check how many voters are registered
curl http://localhost:5000/api/results
# Look at total_votes vs expected

# Re-load voter roll
curl -X POST http://localhost:5000/api/admin/register_voters \
  -H "X-Admin-Secret: $ADMIN_SECRET" \
  -d '{"voter_ids": ["EL-001", "EL-002"]}'
```

---

### "Token already issued for this voter" error

**Cause:** Normal behaviour — voter was already given a token. If the voter claims they never received it, investigate:

```bash
# Check token status directly in database
sqlite3 data/voter_auth_BOOTH_1.db \
  "SELECT token, issued_at, expires_at, used FROM voter_tokens WHERE voter_hash = '<hash>';"
```

Do **not** issue a second token without verifying identity and documenting the incident.

---

### QR code not displaying

**Cause:** `qrcode` library not installed.

```bash
pip install qrcode[pil]
```

---

## 4. Sync and Connectivity Issues

### Sync manager shows "offline" even when network is up

**Cause:** Central server is unreachable or `CENTRAL_SERVER_URL` is wrong.

```bash
# Test connectivity manually
curl http://<central-server>:8000/api/ping \
  -H "X-Booth-ID: BOOTH_1" \
  -H "X-Booth-Token: booth1_token"

# Check the URL in config
python -c "from config import Config; print(Config.CENTRAL_SERVER_URL)"
```

**Common fix:** Ensure the central server's firewall allows inbound on port 8000 from booth IPs.

---

### "Unauthorized booth" error from central server

**Cause:** Booth ID or booth token doesn't match what's configured on the central server.

```bash
# Check central server's BOOTHS config
# Both local and central must have matching entries:
# config.py → BOOTHS → "BOOTH_1" → "token": "same_value_here"
```

---

### Blocks stuck in sync queue — never syncing

```bash
# Check queue depth
curl http://localhost:5000/api/sync_status
# {"online": false, "pending_blocks": 5, ...}

# Force a sync attempt
curl -X POST http://localhost:5000/api/admin/force_sync \
  -H "X-Admin-Secret: $ADMIN_SECRET"

# Check what error the last attempt got
sqlite3 data/sync_BOOTH_1.db \
  "SELECT block_index, retry_count, last_error FROM sync_queue WHERE synced=0;"
```

---

### "Retry limit exceeded" — blocks never syncing

```bash
# Check if central server is accepting blocks
curl -X POST http://localhost:8000/api/receive_block \
  -H "X-Booth-ID: BOOTH_1" \
  -H "X-Booth-Token: booth1_token" \
  -H "Content-Type: application/json" \
  -d '{"booth_id": "BOOTH_1", "block": {...}}'

# Look at central audit log for rejection reasons
curl http://localhost:8000/api/audit_log \
  -H "X-Admin-Secret: $ADMIN_SECRET" | python -m json.tool | grep -A3 "ERROR"
```

---

## 5. Blockchain and Block Issues

### "Chain integrity violation" — is_chain_valid returns false

```bash
# Get full validation report
curl http://localhost:5000/api/admin/validate_chain \
  -H "X-Admin-Secret: $ADMIN_SECRET"
```

**Possible causes:**

| Issue in report | Cause |
|---|---|
| "hash mismatch" | Block content was modified after sealing |
| "previous_hash mismatch" | A block was inserted or deleted |
| "invalid sealer signature" | Block was re-sealed by a different key |
| "Merkle root mismatch" | Individual votes were modified |

**If tampering is confirmed:**
1. Do not close the election
2. Collect all representative node chain copies
3. Compare block hashes between copies
4. Raise a dispute on-chain
5. Contact Election Commission legal team

---

### Votes are in "pending" forever — block never sealed

**Cause:** `VOTES_PER_BLOCK = 5` means a block is sealed every 5 votes. With fewer than 5 votes submitted, no block is sealed.

```bash
# Check pending count
curl http://localhost:5000/api/results
# {"pending": 3, "blocks_sealed": 0, ...}

# At election close, force seal
curl -X POST http://localhost:5000/api/admin/close_election \
  -H "X-Admin-Secret: $ADMIN_SECRET"
```

---

### "Voter has already voted" for a voter who hasn't voted

**Cause:** Voter hash collision (extremely unlikely with SHA-256) or voter hash was incorrectly computed.

```bash
# Check the used_voters table
sqlite3 data/blockchain_BOOTH_1.db \
  "SELECT voter_hash FROM used_voters WHERE voter_hash LIKE '<prefix>%';"
```

If the hash is genuinely wrong, check that `VOTE_SALT` matches between the voter auth system and blockchain — they should be the same value in `config.py`.

---

### "Block index N already exists" when submitting to central

**Cause:** Normal — the block was already synced. Idempotent — the central server ignores duplicate blocks.

---

## 6. Central Server Issues

### Central server shows wrong vote counts

```bash
# Get block-by-block breakdown
curl http://localhost:8000/api/all_blocks | python -m json.tool | grep votes_count

# Recount from raw blocks
python3 -c "
import sqlite3, json
conn = sqlite3.connect('data/central_election.db')
rows = conn.execute('SELECT block_data FROM booth_blocks WHERE verified=1').fetchall()
tally = {}
for row in rows:
    block = json.loads(row[0])
    for vote in block.get('votes', []):
        cid = vote['candidate_id']
        tally[cid] = tally.get(cid, 0) + 1
print(tally)
"
```

---

### Central server rejects blocks with "Block hash mismatch"

**Cause:** The block's `block_hash` field doesn't match the server's recomputation.

This means the block was corrupted in transit or the hash was computed differently.

```bash
# Verify computation manually
python3 -c "
import json
from core.crypto import sha256
block = {...}  # paste block JSON here
canonical = {k: block[k] for k in ['index','votes','previous_hash','timestamp','sealed_by','merkle_root']}
print(sha256(json.dumps(canonical, sort_keys=True)))
print('vs stored:', block['block_hash'])
"
```

---

## 7. Smart Contract Issues

### "Not an authorized sealer" revert

**Cause:** The calling Ethereum address is not registered as the sealer for the given booth in `ElectionRegistry`.

```javascript
// Check registration
const boothId = await registry.getBoothIdForSealer(sealerAddress);
console.log("Booth for sealer:", boothId);
```

**Fix:** Register the sealer address for the booth before the election starts:

```javascript
await registry.registerBooth("BOOTH_1", "City Hall", "Mumbai", sealerAddress, edPubKey);
```

---

### "Open disputes exist" blocks result declaration

```javascript
// Check how many disputes are open
const count = await electionAudit.getOpenDisputeCount();
console.log("Open disputes:", count);

// List all disputes
const total = await electionAudit.getTotalDisputeCount();
for (let i = 0; i < total; i++) {
    const d = await electionAudit.getDispute(i);
    if (d.status === 0n) {  // OPEN
        console.log(`Dispute ${i}:`, d.description);
    }
}
```

**Fix:** Commission must resolve or dismiss each open dispute.

---

### "Challenge window not yet closed" blocks finalization

```javascript
const windowEnd = await orchestrator.getChallengeWindowEnd();
const now = Math.floor(Date.now() / 1000);
const remaining = Number(windowEnd) - now;
console.log(`${Math.floor(remaining / 3600)} hours remaining`);
```

Wait until the 48-hour window expires, then call `finalizeResults()`.

---

### Contract deployment fails — "Out of gas"

```javascript
// Increase gas limit in deploy script or hardhat.config.js
module.exports = {
    networks: {
        localhost: {
            gas: 6000000,
        }
    }
};
```

---

## 8. Database Issues

### "database is locked" error

**Cause:** Multiple processes accessing the same SQLite file simultaneously.

```bash
# Find what's holding the lock
fuser data/blockchain_BOOTH_1.db
lsof data/blockchain_BOOTH_1.db

# As a last resort, clear the WAL file
ls data/*.db-wal data/*.db-shm
rm -f data/blockchain_BOOTH_1.db-wal data/blockchain_BOOTH_1.db-shm
```

**Fix:** Ensure only one process uses each database file. The local server is the only process that should access `blockchain_*.db` and `voter_auth_*.db`.

---

### SQLite database corrupted

```bash
# Check integrity
sqlite3 data/blockchain_BOOTH_1.db "PRAGMA integrity_check;"
# Should return: ok

# Recover from WAL if partially written
sqlite3 data/blockchain_BOOTH_1.db "PRAGMA wal_checkpoint(FULL);"

# If corrupted beyond repair, restore from backup
cp backup/blockchain_BOOTH_1.db data/
```

---

### "no such table" error after schema change

The system uses `CREATE TABLE IF NOT EXISTS` — it does not run migrations. If a schema change is made:

```bash
# Delete the old database (data is lost — only do this before election day)
rm data/blockchain_BOOTH_1.db
# Restart server — tables are recreated automatically
```

---

## 9. Key and Cryptography Issues

### "Invalid signature" errors for all votes

**Cause:** Machine's private key was regenerated but the old public key is registered.

```bash
# Check current machine key
python -c "
from core.crypto import load_or_generate_private_key, public_key_to_hex
priv = load_or_generate_private_key('keys/machine_MACHINE_1A.pem')
print(public_key_to_hex(priv.public_key()))
"

# Check registered key in DB
sqlite3 data/blockchain_BOOTH_1.db \
  "SELECT machine_id, pubkey_hex FROM trusted_machines;"
```

If they differ, re-register the machine.

---

### Lost officer private key

**Symptom:** Officer terminal shows "key not found" or signature verification fails.

If the key file was accidentally deleted and no backup exists:
1. A new keypair is generated automatically when the officer terminal starts
2. Register the new public key via admin API
3. Old tokens (signed by the lost key) will fail verification on consumption — those voters need new tokens
4. Document the incident

---

### "PanicException: Python API call failed" on import

```
pyo3_runtime.PanicException: Python API call failed
ModuleNotFoundError: No module named '_cffi_backend'
```

```bash
pip install cffi
```

---

### Private key file has wrong permissions

```bash
# Fix permissions
chmod 600 keys/*.pem

# Verify
ls -la keys/
# Should show: -rw------- (not readable by group/other)
```

---

## 10. Python and Dependency Issues

### ImportError for flask, cryptography, etc.

```bash
# Reinstall all dependencies
pip install -r requirements.txt

# If on Raspberry Pi, some packages may need system libraries
sudo apt install -y libssl-dev python3-dev build-essential
```

---

### Port 5000 conflict with Airplay (macOS)

On macOS Monterey and later, port 5000 is used by Airplay. Change the local server port:

```python
# config.py
LOCAL_SERVER_PORT = 5001
```

---

### eventlet compatibility warning with Python 3.11+

Some versions of eventlet have issues with Python 3.11+. If WebSocket events don't work:

```bash
pip install "eventlet>=0.35.1"
# or switch to gevent:
pip install gevent flask-socketio[gevent]
# and update async_mode in local_node.py: async_mode="gevent"
```

---

## 11. Diagnostic Commands Reference

### Quick Health Check

```bash
#!/bin/bash
echo "=== Local Server ==="
curl -s http://localhost:5000/api/results | python -m json.tool

echo "=== Sync Status ==="
curl -s http://localhost:5000/api/sync_status | python -m json.tool

echo "=== Chain Validity ==="
curl -s http://localhost:5000/api/admin/validate_chain \
  -H "X-Admin-Secret: $ADMIN_SECRET" | python -m json.tool

echo "=== Central Reachable ==="
curl -s http://localhost:8000/api/national_results | python -m json.tool
```

### Database Inspection

```bash
# Count blocks per booth
sqlite3 data/blockchain_BOOTH_1.db \
  "SELECT COUNT(*) as blocks FROM blocks;"

# Count used voter hashes
sqlite3 data/blockchain_BOOTH_1.db \
  "SELECT COUNT(*) as voted FROM used_voters;"

# Count pending sync queue
sqlite3 data/sync_BOOTH_1.db \
  "SELECT COUNT(*) as pending FROM sync_queue WHERE synced=0;"

# Check voter auth stats
sqlite3 data/voter_auth_BOOTH_1.db \
  "SELECT
     (SELECT COUNT(*) FROM registered_voters) as voters,
     (SELECT COUNT(*) FROM voter_tokens) as issued,
     (SELECT COUNT(*) FROM voter_tokens WHERE used=1) as used;"
```

### Chain Integrity from CLI

```python
import sys; sys.path.insert(0, '.')
from core.crypto import load_or_generate_private_key, public_key_to_hex
from core.blockchain import ElectionBlockchain
from config import Config

priv = load_or_generate_private_key(Config.LOCAL_SEALER_KEY_PATH)
bc = ElectionBlockchain(
    sealer_id=Config.BOOTH_ID,
    sealer_private_key=priv,
    sealer_pubkey_hex=public_key_to_hex(priv.public_key()),
    db_path=Config.get_blockchain_db(),
)
result = bc.is_chain_valid()
print(result)
```

### Force Full Chain Resync

```bash
# Push full chain to central server
python -c "
import sys; sys.path.insert(0, '.')
from core.crypto import load_or_generate_private_key, public_key_to_hex
from core.blockchain import ElectionBlockchain
from local_server.sync_queue import SyncQueue
from local_server.sync_manager import SyncManager
from config import Config

priv = load_or_generate_private_key(Config.LOCAL_SEALER_KEY_PATH)
bc = ElectionBlockchain(Config.BOOTH_ID, priv, public_key_to_hex(priv.public_key()), Config.get_blockchain_db())
sq = SyncQueue(Config.get_sync_db())
sm = SyncManager(Config.CENTRAL_SERVER_URL, Config.BOOTH_ID, Config.BOOTH_TOKEN, sq)

chain = bc.to_dict()['blocks']
result = sm.push_full_chain(chain)
print('Full chain push:', result)
"
```
