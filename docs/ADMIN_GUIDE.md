# SecureVote — Administrator Guide

**Audience: Election Commission and System Administrators**

---

## Table of Contents

1. [Pre-Election Checklist](#1-pre-election-checklist)
2. [System Initialization](#2-system-initialization)
3. [Candidate and Booth Registration](#3-candidate-and-booth-registration)
4. [Officer and Machine Registration](#4-officer-and-machine-registration)
5. [Voter Roll Management](#5-voter-roll-management)
6. [Election Lifecycle Management](#6-election-lifecycle-management)
7. [Monitoring and Observability](#7-monitoring-and-observability)
8. [Declaring Results On-Chain](#8-declaring-results-on-chain)
9. [Post-Election Procedures](#9-post-election-procedures)
10. [Emergency Procedures](#10-emergency-procedures)

---

## 1. Pre-Election Checklist

Complete each item **at least 48 hours before election day**:

### Infrastructure

- [ ] Central server deployed and reachable from all booths
- [ ] Each booth's local server tested with `python local_server/local_node.py`
- [ ] All voting machines registered with their local servers
- [ ] TLS certificates generated: `bash scripts/gen_certs.sh`
- [ ] Network firewall rules set: booths → central on port 8000, machines → local on port 5000

### Cryptographic Setup

- [ ] Sealer keypair generated per booth (`keys/local_sealer.pem`)
- [ ] Officer keypairs generated and registered
- [ ] Machine keypairs generated and registered
- [ ] `VOTE_SALT` in `config.py` set to a secret random value — **write it down and store offline**
- [ ] `ADMIN_SECRET` and `BOOTH_TOKEN` set to strong random values
- [ ] `SECRET_KEY` set for Flask session signing

### Blockchain (if ETH_ENABLED)

- [ ] Smart contracts deployed in correct order (see [Deployment Runbook](DEPLOYMENT_RUNBOOK.md))
- [ ] Contract addresses populated in `config.py → CONTRACT_ADDRESSES`
- [ ] Sealer Ethereum addresses funded with enough gas
- [ ] ABIs exported: `node scripts/export_abis.js`

### Data

- [ ] Candidate list finalized and entered in `config.py → CANDIDATES`
- [ ] Voter roll loaded into each booth's local server
- [ ] Test vote submitted and verified end-to-end (staging environment)

### Backups

- [ ] `data/` directory backup scheduled (SQLite databases)
- [ ] `keys/` directory backed up to **offline encrypted storage only**
- [ ] `config.py` backed up (contains VOTE_SALT — critical for receipt verification)

---

## 2. System Initialization

### 2.1 Central Server

Run on your central aggregation machine:

```bash
# Create required directories
mkdir -p data keys certs

# Start the central server
python central_server/central_node.py
```

The central server auto-registers booths from `config.py → BOOTHS`. Verify:

```bash
curl http://localhost:8000/api/booth_status
# Should show all configured booths
```

### 2.2 Local Booth Servers

On each booth machine:

```bash
# Set booth-specific config (or edit config.py per booth)
export BOOTH_ID="BOOTH_CITY_HALL"

python local_server/local_node.py
```

### 2.3 Run the Setup Script

After all servers are running, execute the automated setup:

```bash
python scripts/setup.py
# Prompts for admin secret
# Generates sealer key
# Registers default officer and machine
# Loads voter roll if data/voter_roll.csv exists
```

---

## 3. Candidate and Booth Registration

### 3.1 Adding Candidates

Edit `config.py` **before starting any server**:

```python
CANDIDATES = {
    "C001": "Alice Johnson",
    "C002": "Bob Smith",
    "C003": "Carol Davis",
}
```

> **Note:** Candidate IDs are used in all vote records and on-chain. They cannot be changed after the election begins.

If Ethereum is enabled, also register candidates on-chain before calling `startElection()`:

```javascript
await registry.registerCandidate("C001", "Alice Johnson", "Party A");
await registry.registerCandidate("C002", "Bob Smith", "Party B");
```

### 3.2 Adding Booths

Edit `config.py → BOOTHS`:

```python
BOOTHS = {
    "BOOTH_1": {
        "token": "generate_a_strong_random_token",
        "name": "City Hall Booth",
        "location": "Mumbai, Ward 12",
    },
    "BOOTH_2": {
        "token": "another_strong_random_token",
        "name": "Library Booth",
        "location": "Pune, Ward 7",
    },
}
```

Each booth needs a **unique token** — this is how the central server authenticates incoming blocks. Generate with:

```bash
python -c "import secrets; print(secrets.token_hex(32))"
```

---

## 4. Officer and Machine Registration

### 4.1 Register a Poll Officer

```bash
# Generate officer keypair and register
curl -X POST http://localhost:5000/api/admin/register_officer \
  -H "X-Admin-Secret: $ADMIN_SECRET" \
  -H "Content-Type: application/json" \
  -d '{
    "officer_id": "OFF_WARD12_A",
    "pubkey_hex": "<64-char hex public key>",
    "name": "Jane Smith — Ward 12"
  }'
```

To get the officer's public key hex:

```bash
OFFICER_ID="OFF_WARD12_A" python officer_app/officer_terminal.py
# Select [2] Show Officer Info — displays pubkey_hex
```

Or generate and print it directly:

```python
from core.crypto import load_or_generate_private_key, public_key_to_hex
key = load_or_generate_private_key("keys/officer_OFF_WARD12_A.pem")
print(public_key_to_hex(key.public_key()))
```

### 4.2 Register a Voting Machine

On each machine, first run in registration mode:

```bash
MACHINE_ID="MACHINE_HALL_1" python voting_machine/voting_app.py --register
# Prompts for Admin Secret
# Reads machine pubkey from keys/machine_MACHINE_HALL_1.pem
# Registers with local server
```

Or manually via API:

```bash
curl -X POST http://localhost:5000/api/admin/register_machine \
  -H "X-Admin-Secret: $ADMIN_SECRET" \
  -d '{"machine_id": "MACHINE_HALL_1", "pubkey_hex": "<pubkey>"}'
```

---

## 5. Voter Roll Management

### 5.1 Bulk Load from CSV

Create `data/voter_roll.csv` with one voter ID per line:

```
EL-2024-00000001
EL-2024-00000002
EL-2024-00000003
```

Load via API:

```bash
# Read file and POST
python -c "
import json, requests
ids = open('data/voter_roll.csv').read().splitlines()
r = requests.post(
    'http://localhost:5000/api/admin/register_voters',
    json={'voter_ids': ids},
    headers={'X-Admin-Secret': 'your_secret'}
)
print(r.json())
"
```

Or use the setup script which handles this automatically.

### 5.2 Voter Roll Security

- Voter IDs in the roll are stored **in plaintext** in the voter auth SQLite DB (only for eligibility checking)
- When a voter casts a vote, **only the SHA-256 hash** of `{VOTE_SALT}:{voter_id}` is recorded
- The plaintext voter IDs are never written to the blockchain database or any synced record
- Protect `data/voter_auth_*.db` as sensitive PII

### 5.3 Checking Registration Stats

```bash
# Via voter auth stats endpoint
curl http://localhost:5000/api/results
# Returns: total_votes, blocks_sealed

# Check turnout
curl http://localhost:5000/api/sync_status
```

---

## 6. Election Lifecycle Management

### 6.1 Starting the Election

The election begins when:
1. All servers are running
2. Officers, machines, and voters are registered
3. The first token is issued

There is no explicit "start election" API call at the booth level — the system accepts votes as soon as everything is registered.

For the on-chain contract (Ethereum):

```javascript
// Requires 2+ candidates and 1+ booth registered
await registry.startElection(86400); // 24-hour election
```

### 6.2 During the Election

Monitor via:

```bash
# Booth results every minute
watch -n 60 'curl -s http://localhost:5000/api/results | python -m json.tool'

# National results (central server)
curl http://localhost:8000/api/national_results

# Booth-by-booth status
curl http://localhost:8000/api/booth_status
```

### 6.3 Closing the Election

**Step 1 — Close at each booth:**

```bash
curl -X POST http://localhost:5000/api/admin/close_election \
  -H "X-Admin-Secret: $ADMIN_SECRET"
```

This:
- Seals any remaining pending votes into a final block
- Broadcasts `ELECTION_CLOSED` WebSocket event
- Rejects all further vote submissions

**Step 2 — Force final sync:**

```bash
curl -X POST http://localhost:5000/api/admin/force_sync \
  -H "X-Admin-Secret: $ADMIN_SECRET"
```

**Step 3 — Close on-chain (Ethereum):**

```javascript
await registry.closeElection();
```

**Step 4 — Validate all chains:**

```bash
# Per booth
curl http://localhost:5000/api/admin/validate_chain \
  -H "X-Admin-Secret: $ADMIN_SECRET"

# Expected output:
# {"valid": true, "blocks_checked": N, "issues": []}
```

### 6.4 The 48-Hour Challenge Window

After the Election Commission declares results on-chain, a **48-hour challenge window** opens during which any registered representative can challenge the results by calling `orchestrator.challengeResults()`.

During this window:
- Representatives run full audits on their local copies
- Any disputes raised on `ElectionAudit` contract block finalization
- The Commission must resolve all disputes before finalizing

After 48 hours with no open disputes, anyone can call `finalizeResults()`.

---

## 7. Monitoring and Observability

### 7.1 Key Metrics to Monitor

| Metric | Endpoint | Alert If |
|---|---|---|
| Votes pending (not in block) | `GET /api/results` | > 10 for > 2 minutes |
| Sync queue depth | `GET /api/sync_status` | `pending_blocks` > 5 |
| Central server reachable | `GET /api/sync_status` | `online: false` for > 5 min |
| Chain validity | `GET /api/admin/validate_chain` | `valid: false` |
| Block seal rate | Central audit log | No new blocks when voting active |

### 7.2 Log Files

```bash
# Local server logs (stdout/stderr)
python local_server/local_node.py 2>&1 | tee logs/local_server.log

# Central server logs
python central_server/central_node.py 2>&1 | tee logs/central.log
```

### 7.3 Audit Log (Central Server)

```bash
curl http://localhost:8000/api/audit_log \
  -H "X-Admin-Secret: $ADMIN_SECRET"
```

Returns entries with severity `INFO`, `WARNING`, `ERROR`.

Severity meanings:
- `INFO` — Normal operations (block received, booth synced)
- `WARNING` — Non-critical anomalies (hash resubmitted, retry)
- `ERROR` — Serious incidents (cross-booth double vote detected, signature invalid)

### 7.4 WebSocket Monitoring

Connect to local or central server WebSocket to receive real-time events:

```python
import socketio
sio = socketio.Client()

@sio.on("election_event")
def on_event(data):
    print(f"[Event] {data['event']} — votes: {data['total']}")

sio.connect("http://localhost:5000")
sio.wait()
```

Events: `VOTE_CAST`, `BLOCK_SEALED`, `ELECTION_CLOSED`

---

## 8. Declaring Results On-Chain

### 8.1 Determine the Winner

From national results:

```bash
curl http://localhost:8000/api/national_results
```

```json
{
  "tally": {"C001": 15234, "C002": 12100, "C003": 8901},
  "total_votes": 36235,
  "results": [
    {"id": "C001", "name": "Alice Johnson", "votes": 15234},
    {"id": "C002", "name": "Bob Smith", "votes": 12100},
    {"id": "C003", "name": "Carol Davis", "votes": 8901}
  ]
}
```

### 8.2 Verify No Open Disputes

```javascript
const count = await electionAudit.getOpenDisputeCount();
console.log("Open disputes:", count); // Must be 0
```

### 8.3 Declare Results

```javascript
// Commission declares Alice Johnson (C001) as winner
await orchestrator.declareResults("C001");
```

### 8.4 Monitor the Challenge Window

```javascript
const windowEnd = await orchestrator.getChallengeWindowEnd();
const now = Math.floor(Date.now() / 1000);
const hoursLeft = (Number(windowEnd) - now) / 3600;
console.log(`Challenge window closes in ${hoursLeft.toFixed(1)} hours`);
```

### 8.5 Finalize (after 48 hours)

```javascript
await orchestrator.finalizeResults();
// Results are now immutable on-chain
```

---

## 9. Post-Election Procedures

### 9.1 Data Archival

```bash
# Archive all SQLite databases
tar czf election_archive_$(date +%Y%m%d).tar.gz data/

# Archive audit logs
tar czf logs_archive_$(date +%Y%m%d).tar.gz logs/

# Verify archive integrity
tar tzf election_archive_$(date +%Y%m%d).tar.gz
```

### 9.2 Key Destruction

After results are finalized and the legal challenge period has passed:

1. Securely delete booth sealer private keys:
   ```bash
   shred -vzu keys/local_sealer.pem
   ```

2. Retain officer and machine public keys (pubkey_hex) in the archive for future audit
3. **Do not delete** the `VOTE_SALT` — it is needed to verify receipts in future audits

### 9.3 Evidence Package for Legal Records

Have each representative export their evidence file:

```
# From each rep node
[4] Export Evidence JSON
Export path: evidence_rep_PARTY_A.json
```

Collect:
- All representative evidence JSONs
- Central server audit log
- All booth blockchain databases
- Smart contract event logs from the Ethereum chain

### 9.4 Publishing Results

The public may independently verify results by:
1. Reading on-chain tally via `voteLedger.getCandidateTally("C001")`
2. Accessing the national results API: `GET /api/national_results`
3. Looking up any voter receipt: `GET /api/verify_receipt/{receipt}`

---

## 10. Emergency Procedures

### 10.1 Power Failure During Voting

**Local booth power loss:**
- UPS should maintain operation for 30+ minutes
- When power is restored, restart: `python local_server/local_node.py`
- All sealed blocks reload from SQLite automatically
- Pending (unsealed) votes are lost — affected voters can re-vote with new tokens

**Central server power loss:**
- Booth local servers continue operating independently
- When central comes back, force sync from each booth:
  ```bash
  curl -X POST http://localhost:5000/api/admin/force_sync \
    -H "X-Admin-Secret: $ADMIN_SECRET"
  ```

### 10.2 Suspected Ballot Tampering

1. **Immediately halt the affected booth** — do not close the election yet
2. **Run chain validation**:
   ```bash
   curl http://localhost:5000/api/admin/validate_chain -H "X-Admin-Secret: $SECRET"
   ```
3. **Collect representative audit results** — they provide independent verification
4. **Raise a dispute on-chain** if a specific block is implicated
5. Contact the Election Commission legal team

### 10.3 Lost Admin Secret

The Admin Secret is required to register new machines/officers and close the election.

- If `config.py` is accessible on the server, the value is in `ADMIN_SECRET`
- If the config file was lost, you must restart the server with a new config and re-register all entities
- **Prevention:** Store `ADMIN_SECRET` in a secure offline key management system

### 10.4 Officer Key Compromise

If an officer's private key is suspected to be compromised:

1. Deactivate the officer in the database:
   ```sql
   UPDATE registered_officers SET active = 0 WHERE officer_id = 'OFF001';
   ```
2. All existing tokens signed by that officer remain valid (the officer's pubkey is embedded in each token record and verified on consumption)
3. Issue a replacement officer key and register it under a new officer ID
4. Investigate which tokens were issued — query `voter_tokens WHERE officer_id = 'OFF001'`

### 10.5 Full Chain Recovery

If a booth's SQLite database is corrupted:

1. Check if the central server has all blocks:
   ```bash
   curl http://localhost:8000/api/all_blocks | python -m json.tool
   ```

2. Restore from a representative node's copy by requesting their export:
   ```bash
   # Rep node: export_json("evidence.json")
   # Extract blocks and reimport
   ```

3. Submit missing blocks to central via recovery sync:
   ```bash
   curl -X POST http://localhost:5000/api/admin/force_sync \
     -H "X-Admin-Secret: $ADMIN_SECRET"
   ```
