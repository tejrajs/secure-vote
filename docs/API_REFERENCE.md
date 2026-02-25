# SecureVote — API Reference

**Version 1.0.0**

---

## Table of Contents

1. [Authentication](#1-authentication)
2. [Local Booth Server API](#2-local-booth-server-api)
3. [Central Server API](#3-central-server-api)
4. [WebSocket Events](#4-websocket-events)
5. [Data Models](#5-data-models)
6. [Error Codes](#6-error-codes)

---

## 1. Authentication

### Booth Authentication (Central Server)

Booth-to-central requests must include:

```http
X-Booth-ID: BOOTH_1
X-Booth-Token: booth1_token_here
```

### Admin Authentication (Local Server)

Administrative endpoints require:

```http
X-Admin-Secret: your_admin_secret
```

### No Authentication

Public endpoints (results, chain, candidates) require no authentication.

---

## 2. Local Booth Server API

**Base URL:** `http://<booth-ip>:5000`

---

### POST /api/submit_vote

Submit a digitally-signed vote from a voting machine.

**Request Body:**

```json
{
    "token":       "a3f8b2c1d4e5f6a7b8c9d0e1f2a3b4c5",
    "machine_id":  "MACHINE_1A",
    "candidate_id": "C001",
    "timestamp":   1710000000.123,
    "machine_sig": "base64EncodedEd25519Signature=="
}
```

| Field | Type | Description |
|---|---|---|
| `token` | string | 32-char hex one-time voter token |
| `machine_id` | string | Voting machine identifier |
| `candidate_id` | string | Must exist in CANDIDATES config |
| `timestamp` | float | Unix timestamp from the machine |
| `machine_sig` | string | Base64 Ed25519 signature over vote payload |

**Machine signature payload** (what the machine signs, JSON with sort_keys=True):

```json
{
    "booth_id":     "BOOTH_1",
    "candidate_id": "C001",
    "machine_id":   "MACHINE_1A",
    "timestamp":    1710000000.123,
    "voter_hash":   ""
}
```

**Response 200 — Vote accepted (block not yet sealed):**

```json
{
    "success":      true,
    "receipt":      "A3F8B2C1-D4E5F6A7",
    "pending":      3,
    "block_sealed": false
}
```

**Response 200 — Vote accepted (block sealed):**

```json
{
    "success":      true,
    "receipt":      "A3F8B2C1-D4E5F6A7",
    "pending":      0,
    "block_sealed": true,
    "block_index":  4,
    "block_hash":   "sha256hex...",
    "merkle_root":  "sha256hex..."
}
```

**Error Responses:**

| Status | Condition |
|---|---|
| 400 | Missing required fields |
| 400 | Invalid candidate ID |
| 403 | Token invalid / expired / already used |
| 403 | Election is closed |
| 409 | Double vote detected (voter hash already used) |

---

### POST /api/issue_token

Issue a one-time voter token (called from officer terminal or directly).

**Request Body:**

```json
{
    "voter_id":  "EL-2024-00123456",
    "officer_id": "OFF001"
}
```

**Response 200:**

```json
{
    "success":    true,
    "token":      "a3f8b2c1d4e5f6a7b8c9d0e1f2a3b4c5",
    "voter_hash": "sha256hex...",
    "expires_at": 1710001800.0,
    "officer_id": "OFF001"
}
```

**Error Responses:**

| Status | Body |
|---|---|
| 400 | `{"success": false, "error": "Voter not registered"}` |
| 400 | `{"success": false, "error": "Token already issued for this voter"}` |
| 403 | `{"error": "Officer key not found"}` |

---

### GET /api/block/{index}

Get a single block by its index.

**Parameters:**

| Param | Type | Description |
|---|---|---|
| `index` | integer | Block index (0 = genesis) |

**Response 200:** See [Block Object](#block-object).

**Response 404:** `{"error": "Block not found"}`

---

### GET /api/chain

Get the full chain as a serializable dictionary.

**Response 200:**

```json
{
    "sealer_id":       "BOOTH_1",
    "sealer_pubkey_hex": "64hexchars...",
    "chain_length":    42,
    "pending_votes":   2,
    "blocks": [ ...array of Block Objects... ]
}
```

---

### GET /api/candidates

List all election candidates.

**Response 200:**

```json
{
    "candidates": {
        "C001": "Alice Johnson",
        "C002": "Bob Smith",
        "C003": "Carol Davis"
    }
}
```

---

### GET /api/sealer_pubkey

Return the booth's sealer Ed25519 public key.

**Response 200:**

```json
{
    "booth_id":         "BOOTH_1",
    "sealer_pubkey_hex": "64hexchars..."
}
```

---

### GET /api/merkle_proof/{voter_hash}

Get the Merkle proof for a voter's vote in the sealed chain.

**Parameters:**

| Param | Type | Description |
|---|---|---|
| `voter_hash` | string | 64-char SHA-256 hex of the voter |

**Response 200:**

```json
{
    "block_index":  4,
    "block_hash":   "sha256hex...",
    "merkle_root":  "sha256hex...",
    "vote_index":   2,
    "vote_json":    "{\"voter_hash\":\"...\",\"candidate_id\":\"C001\",...}",
    "merkle_proof": [
        {"hash": "sha256hex...", "position": "right"},
        {"hash": "sha256hex...", "position": "left"}
    ]
}
```

**Response 404:** `{"error": "Voter hash not found in any sealed block"}`

---

### GET /api/verify_receipt/{receipt}

Verify a voter receipt code.

**Parameters:**

| Param | Type | Description |
|---|---|---|
| `receipt` | string | Format: `XXXXXXXX-YYYYYYYY` (16 hex chars, split at 8) |

**Response 200 — Found:**

```json
{
    "valid":        true,
    "block_index":  4,
    "block_hash":   "sha256hex...",
    "candidate_id": "C001",
    "booth_id":     "BOOTH_1"
}
```

**Response 404 — Not found:**

```json
{"valid": false, "reason": "Receipt not found"}
```

---

### GET /api/results

Return the current vote tally from sealed blocks.

**Response 200:**

```json
{
    "tally":         {"C001": 342, "C002": 289, "C003": 201},
    "total_votes":   832,
    "blocks_sealed": 166
}
```

---

### GET /api/sync_status

Return the sync manager's status.

**Response 200:**

```json
{
    "online":         true,
    "pending_blocks": 0,
    "central_url":    "http://10.0.0.1:8000",
    "booth_id":       "BOOTH_1"
}
```

---

### Admin Endpoints

All admin endpoints require `X-Admin-Secret` header.

---

#### POST /api/admin/register_machine

Register a voting machine.

**Request Body:**

```json
{"machine_id": "MACHINE_2B", "pubkey_hex": "64hexchars..."}
```

**Response 200:**

```json
{"success": true, "machine_id": "MACHINE_2B"}
```

---

#### POST /api/admin/register_officer

Register a poll officer.

**Request Body:**

```json
{
    "officer_id": "OFF002",
    "pubkey_hex": "64hexchars...",
    "name":       "Jane Smith"
}
```

**Response 200:**

```json
{"success": true, "officer_id": "OFF002"}
```

---

#### POST /api/admin/register_voters

Bulk-register voter IDs from the electoral roll.

**Request Body:**

```json
{"voter_ids": ["EL-001", "EL-002", "EL-003"]}
```

**Response 200:**

```json
{"success": true, "registered": 3}
```

---

#### POST /api/admin/close_election

Force-seal pending votes and close the election.

**Response 200:**

```json
{
    "success":          true,
    "election_closed":  true,
    "results":          {"tally": {...}, "total_votes": 832, "blocks_sealed": 167},
    "final_block": {
        "index": 167,
        "hash":  "sha256hex...",
        "votes": 2
    }
}
```

---

#### POST /api/admin/force_sync

Manually push pending blocks to the central server.

**Response 200:**

```json
{"synced": 3, "failed": 0}
```

---

#### GET /api/admin/validate_chain

Run full chain integrity validation.

**Response 200:**

```json
{
    "valid":          true,
    "blocks_checked": 167,
    "issues":         []
}
```

**Response 200 — Tamper detected:**

```json
{
    "valid":          false,
    "blocks_checked": 167,
    "issues": [
        "Block 43: hash mismatch (expected abc12345...)",
        "Block 43: Merkle root mismatch"
    ]
}
```

---

## 3. Central Server API

**Base URL:** `http://<central-server>:8000`

---

### GET /api/ping

Connectivity check for booth sync managers.

**Required Headers:** `X-Booth-ID`, `X-Booth-Token`

**Response 200:**

```json
{"status": "ok", "booth_id": "BOOTH_1"}
```

---

### POST /api/receive_block

Accept a sealed block from a booth.

**Required Headers:** `X-Booth-ID`, `X-Booth-Token`

**Request Body:**

```json
{
    "booth_id":      "BOOTH_1",
    "sealer_pubkey": "64hexchars...",
    "block":         { ...Block Object... }
}
```

**Response 200 — Accepted:**

```json
{"accepted": true, "issues": []}
```

**Response 422 — Rejected:**

```json
{
    "accepted": false,
    "issues":   ["Block hash mismatch", "Merkle root mismatch"]
}
```

---

### POST /api/receive_full_chain

Accept a full chain for recovery sync.

**Required Headers:** `X-Booth-ID`, `X-Booth-Token`

**Request Body:**

```json
{
    "booth_id": "BOOTH_1",
    "chain":    [ ...array of Block Objects... ]
}
```

**Response 200:**

```json
{"accepted": true, "blocks_stored": 167}
```

---

### POST /api/register_sealer

Register or update a booth's Ed25519 sealer public key.

**Required Headers:** `X-Booth-ID`, `X-Booth-Token`

**Request Body:**

```json
{"sealer_pubkey_hex": "64hexchars..."}
```

**Response 200:** `{"success": true}`

---

### GET /api/national_results

National vote tally aggregated across all booths.

**Response 200:**

```json
{
    "tally": {"C001": 15234, "C002": 12100, "C003": 8901},
    "results": [
        {"id": "C001", "name": "Alice Johnson", "votes": 15234},
        {"id": "C002", "name": "Bob Smith",     "votes": 12100},
        {"id": "C003", "name": "Carol Davis",   "votes": 8901}
    ],
    "total_votes":     36235,
    "candidate_names": {"C001": "Alice Johnson", ...}
}
```

---

### GET /api/booth_status

Per-booth sync and vote count status.

**Response 200:**

```json
{
    "booths": [
        {
            "booth_id":        "BOOTH_1",
            "name":            "City Hall Booth",
            "location":        "Mumbai",
            "last_seen":       1710000000.0,
            "blocks_received": 167,
            "votes_received":  832
        }
    ]
}
```

---

### GET /api/all_blocks

All blocks grouped by booth.

**Response 200:**

```json
{
    "BOOTH_1": [ ...Block Objects... ],
    "BOOTH_2": [ ...Block Objects... ]
}
```

---

### GET /api/block/{booth_id}/{index}

Get a specific block from the central server.

**Response 200:** Block Object.

**Response 404:** `{"error": "Block not found"}`

---

### GET /api/verify_receipt/{receipt}

National receipt lookup.

**Response 200 — Found:**

```json
{
    "valid":       true,
    "booth_id":    "BOOTH_1",
    "block_index": 34,
    "candidate_id": "C001"
}
```

---

### GET /api/trusted_sealers

All registered sealer public keys.

**Response 200:**

```json
{
    "BOOTH_1": "64hexchars...",
    "BOOTH_2": "64hexchars..."
}
```

---

### GET /api/audit_log

Audit log entries (admin only).

**Required Headers:** `X-Admin-Secret`

**Response 200:**

```json
[
    {
        "id":         1,
        "booth_id":   "BOOTH_1",
        "event":      "BLOCK_RECEIVED",
        "detail":     "Block 1 stored",
        "severity":   "INFO",
        "created_at": 1710000000.0
    }
]
```

---

## 4. WebSocket Events

Both servers emit events via Socket.IO.

### Local Server Events

**Namespace:** `/` (default)
**Event name:** `election_event`

```json
{
    "event":      "VOTE_CAST",
    "booth":      "BOOTH_1",
    "receipt":    "A3F8B2C1-D4E5F6A7",
    "total":      342,
    "pending":    3,
    "chain_len":  69
}
```

| `event` value | Trigger |
|---|---|
| `VOTE_CAST` | A vote was accepted (block not yet sealed) |
| `BLOCK_SEALED` | A block was sealed; includes `block_index`, `block_hash` |
| `ELECTION_CLOSED` | Election was closed via admin endpoint |

### Central Server Events

**Event name:** `central_event`

```json
{
    "event":       "BLOCK_RECEIVED",
    "booth_id":    "BOOTH_1",
    "block_index": 34,
    "block_hash":  "sha256hex..."
}
```

| `event` value | Trigger |
|---|---|
| `BLOCK_RECEIVED` | A valid block was accepted from a booth |
| `FULL_CHAIN_RECEIVED` | A full chain recovery sync was completed |

### Subscribing (Python client example)

```python
import socketio

sio = socketio.Client()

@sio.on("election_event")
def on_vote(data):
    if data["event"] == "BLOCK_SEALED":
        print(f"Block #{data['block_index']} sealed — total votes: {data['total']}")

sio.connect("http://localhost:5000")
sio.wait()
```

---

## 5. Data Models

### Block Object

```json
{
    "index":         1,
    "votes":         [ ...Vote Objects... ],
    "previous_hash": "64hexchars...",
    "timestamp":     1710000000.0,
    "sealed_by":     "BOOTH_1",
    "merkle_root":   "64hexchars...",
    "block_hash":    "64hexchars...",
    "sealer_sig":    "base64Ed25519sig..."
}
```

**Block hash computation** (canonical JSON, sorted keys):

```python
sha256(json.dumps({
    "index":         block.index,
    "votes":         block.votes,
    "previous_hash": block.previous_hash,
    "timestamp":     block.timestamp,
    "sealed_by":     block.sealed_by,
    "merkle_root":   block.merkle_root,
}, sort_keys=True))
```

### Vote Object

```json
{
    "voter_hash":   "64hexchars...",
    "candidate_id": "C001",
    "booth_id":     "BOOTH_1",
    "machine_id":   "MACHINE_1A",
    "timestamp":    1710000000.123,
    "machine_sig":  "base64Ed25519sig..."
}
```

### Merkle Proof Object

```json
[
    {"hash": "64hexchars...", "position": "right"},
    {"hash": "64hexchars...", "position": "left"},
    {"hash": "64hexchars...", "position": "right"}
]
```

**Verification algorithm:**

```python
current = sha256(vote_json)
for step in proof:
    sibling = step["hash"]
    if step["position"] == "right":
        current = sha256(current + sibling)
    else:
        current = sha256(sibling + current)
assert current == merkle_root
```

---

## 6. Error Codes

| HTTP Status | Meaning |
|---|---|
| 200 | Success |
| 400 | Bad request — missing or invalid fields |
| 403 | Authentication failure or election closed |
| 404 | Resource not found |
| 409 | Conflict — double vote detected |
| 422 | Unprocessable — block validation failed |
| 500 | Server error |

### Common Error Bodies

```json
{"error": "Unauthorized"}
{"error": "Missing required fields"}
{"error": "Invalid candidate 'CXXX'"}
{"error": "Token not found"}
{"error": "Token already used"}
{"error": "Token expired"}
{"error": "Voter has already voted"}
{"error": "Machine 'MACHINE_X' not registered"}
{"error": "Invalid machine signature"}
{"error": "Election is closed"}
{"error": "Block not found"}
{"error": "Unauthorized booth"}
```
