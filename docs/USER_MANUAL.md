# SecureVote — User Manual

**Version 1.0.0 | All Stakeholder Roles**

---

## Table of Contents

1. [Introduction](#1-introduction)
2. [Voter Guide](#2-voter-guide)
3. [Poll Officer Guide](#3-poll-officer-guide)
4. [Voting Machine Operator Guide](#4-voting-machine-operator-guide)
5. [Candidate Representative Guide](#5-candidate-representative-guide)
6. [Booth Operator Guide](#6-booth-operator-guide)
7. [Frequently Asked Questions](#7-frequently-asked-questions)

---

## 1. Introduction

SecureVote is a tamper-resistant election system that records every vote on a local blockchain and syncs it to a national server and public Ethereum blockchain. Every vote is cryptographically signed, grouped into sealed blocks, and independently verifiable by candidate representatives.

### How It Works — At a Glance

```
1. Poll Officer issues a one-time token to verified voter
2. Voter brings token to the voting machine
3. Machine verifies token, voter selects candidate
4. Machine digitally signs the vote and submits to local server
5. Local server verifies everything and adds vote to pending pool
6. Every 5 votes → sealed into a cryptographic block
7. Block synced to central server and public blockchain
8. Voter receives an 8-character receipt to verify their vote
```

### Key Guarantees

| Guarantee | How It Is Enforced |
|---|---|
| One person, one vote | One-time token burned on use; voter hash stored in global registry |
| Secret ballot | Voter IDs are never stored — only SHA-256 hashes |
| Tamper detection | Every block has a hash chain, Merkle tree, and digital signature |
| Independent audit | Representatives hold full copies and can verify every vote |
| Offline resilience | System runs fully without internet; syncs when connection restores |

---

## 2. Voter Guide

### What You Need

- Your official **Voter ID** (presented to the Poll Officer at the check-in desk)
- Nothing else — no app, no phone required

### Step-by-Step Voting Process

#### Step 1 — Check In at the Officer Desk

Approach the Poll Officer desk and present your Voter ID. The officer will verify your identity against the electoral roll and issue a **one-time token**.

The token looks like:

```
Token: a3f8b2c1d4e5f6a7b8c9d0e1f2a3b4c5
```

It may also be printed as a QR code on a receipt.

> **Important:** The token is valid for **30 minutes only**. Use it promptly.

#### Step 2 — Go to the Voting Machine

Take your token to any available voting machine in the booth. The machine will ask you to:

1. Enter or scan your token
2. Review the list of candidates on screen
3. Select your candidate by touching their name
4. Confirm your choice on the confirmation screen

#### Step 3 — Confirm Your Vote

A confirmation screen will show:
- The candidate you selected
- A prompt to confirm or go back

Once you confirm, your vote is **final and cannot be changed**.

#### Step 4 — Collect Your Receipt

After voting, the machine prints or displays your receipt:

```
Receipt: A3F8B2C1-D4E5F6A7
```

This is your **8-character vote receipt**. Keep it — you can use it to verify your vote was recorded correctly.

> **Privacy note:** The receipt is derived from a one-way hash of your voter ID. Nobody can determine your identity from the receipt, and the receipt does not reveal who you voted for.

### How to Verify Your Vote

You can verify your vote was recorded at any time after the election using:

1. **The booth's public terminal** — enter your receipt and it shows which block your vote is in
2. **The national results website** — search your receipt
3. **Ask any candidate representative** — they hold full copies and can look up your receipt

A valid receipt verification shows:
- ✅ Vote found in block #N
- ✅ Block hash: `abc123...`
- ✅ Merkle proof: VERIFIED

### If Something Goes Wrong

| Problem | What to Do |
|---|---|
| Token says "already used" | Report immediately to the Poll Officer — possible fraud |
| Token says "expired" | Return to the Officer desk for a replacement (identity re-verified) |
| Machine is unresponsive | Inform the Booth Operator; use a different machine |
| Receipt not found after election | File a query with the Election Commission |

---

## 3. Poll Officer Guide

### Your Role

As a Poll Officer, you are responsible for:
- Verifying voter identity against the electoral roll
- Issuing one-time voting tokens (signed with your Ed25519 key)
- Ensuring no voter receives more than one token

Your **Ed25519 private key** is your unique credential. Every token you issue carries your cryptographic signature, creating an auditable chain of custody.

### Starting the Officer Terminal

```bash
# On your officer tablet/laptop
cd /path/to/securevote
python officer_app/officer_terminal.py
```

Or if you have a specific Officer ID:

```bash
OFFICER_ID="OFF_STATION_A" python officer_app/officer_terminal.py
```

The terminal shows your Officer ID and public key on startup.

### Issuing a Voter Token

```
[1] Issue Voter Token
[2] Show Officer Info
[Q] Quit

Choice: 1
Enter Voter ID: EL-2024-00123456
Issuing token for voter EL-***456...

==================================================
  VOTER TOKEN
  Voter: EL-***456
  Token: a3f8b2c1d4e5f6a7b8c9d0e1f2a3b4c5
==================================================
[QR code displayed here]

Token issued successfully.
```

The terminal will:
1. Verify the voter is in the electoral roll
2. Check they have not already received a token
3. Generate a cryptographically random 32-character token
4. Sign the token with your private key
5. Display the token as text and QR code
6. Print to thermal printer (if connected)

### Important Rules

- **Do not issue tokens to unregistered voters.** The system will reject them.
- **Do not issue a second token** if a voter claims they lost theirs — report to the Booth Operator.
- **Never share your private key file** (`keys/officer_YOURID.pem`). If compromised, report immediately.
- Tokens are valid for **30 minutes**. If a voter is delayed, they must return to your desk.

### Monitoring Turnout

At any time, you can check turnout statistics via the local server:

```
GET http://localhost:5000/api/results
```

Or ask the Booth Operator to display the current stats.

---

## 4. Voting Machine Operator Guide

### Starting a Voting Machine

```bash
# Normal operation
python voting_machine/voting_app.py

# First-time: register machine with local server
python voting_machine/voting_app.py --register
```

During `--register`, enter the Admin Secret when prompted. This registers the machine's public key with the local booth server.

### Normal Voting Session

The terminal displays the voting menu automatically:

```
==================================================
  SecureVote — Booth: BOOTH_1
  Machine: MACHINE_1A
==================================================

[1] Cast Vote
[2] Show Machine Info
[Q] Quit
```

Assist voters in:
1. Entering their token
2. Selecting their candidate
3. Confirming their selection
4. Collecting their printed receipt

### Machine Environment Variables

| Variable | Default | Purpose |
|---|---|---|
| `MACHINE_ID` | `MACHINE_1A` | Unique machine identifier |

Set for each machine:

```bash
MACHINE_ID="MACHINE_STATION_3" python voting_machine/voting_app.py
```

### Hardware (Raspberry Pi)

When running on a Raspberry Pi with hardware enabled, the machine additionally:
- Reads NFC voter cards (if `nfc_enabled: True`)
- Verifies fingerprints (if `fingerprint_enabled: True`)
- Prints physical receipts (if `printer_enabled: True`)

Hardware is configured in `config.py → HARDWARE` dict.

### If the Machine Loses Connection

The local server connection is only needed for:
1. Token verification
2. Vote submission

If the local server is unreachable, voting **cannot proceed**. The machine will display an error. Notify the Booth Operator.

---

## 5. Candidate Representative Guide

### Your Role

As a representative for a candidate, you hold a **full independent copy** of the election blockchain. You can:
- Audit every block for tampering
- Verify any voter's receipt independently
- Raise formal disputes on-chain
- Export a cryptographic evidence file for legal proceedings

You trust **no one's word** — your local copy is your ground truth.

### Starting the Representative Node

```bash
# Set your representative ID
REP_ID="REP_PARTY_A_001" python representative/rep_node.py
```

On startup, the node:
1. Connects to the local booth server (and central server if available)
2. Downloads the full chain
3. Opens the interactive menu

### Menu Options

```
==================================================
  SecureVote — Representative Node
  Rep ID: REP_001
==================================================

[1] View Results (from my copy)
[2] Run Full Audit (tamper detection)
[3] Verify Vote Receipt + Merkle Proof
[4] Export Evidence JSON
[5] Stats
[Q] Quit
```

#### [1] View Results

Tallies votes from **your local copy only** — zero server trust.

```
Results (from local copy):
  Alice Johnson: 342 votes
  Bob Smith:     289 votes
  Carol Davis:   201 votes
  Total:         832 votes
```

#### [2] Run Full Audit

Checks every block in your copy for:
- **Hash integrity** — block_hash matches recomputed canonical JSON
- **Chain linkage** — each block's previous_hash matches the prior block's hash
- **Merkle root** — recomputed from individual votes matches stored root
- **Sealer signature** — Ed25519 signature from the booth sealer

```
Running full audit...

  Booth BOOTH_1: VALID
  Blocks checked: 167

  Booth BOOTH_2: TAMPERED!
  ! Block 43: hash mismatch
  ! Block 43: Merkle root mismatch
```

If tampering is detected, immediately **raise a dispute** (see below).

#### [3] Verify Vote Receipt + Merkle Proof

Enter a receipt code to cryptographically verify a specific vote:

```
Enter receipt (XXXXXXXX-YYYYYYYY): A3F8B2C1-D4E5F6A7

  Receipt: FOUND
  Candidate: C001
  Booth: BOOTH_1
  Block: #34
  Merkle Proof: VERIFIED
```

A `VERIFIED` Merkle proof means:
- The vote is in the Merkle tree of block #34
- The tree root matches the block's stored `merkle_root`
- The block is part of the sealed chain

#### [4] Export Evidence JSON

Exports your full audit report as a JSON file suitable for legal proceedings:

```json
{
  "exported_at": 1710000000.0,
  "rep_id": "REP_PARTY_A_001",
  "results": { "tally": {...}, "total_votes": 832 },
  "audit_report": {
    "BOOTH_1": { "valid": true, "blocks_checked": 167, "issues": [] }
  },
  "blocks_stored": 167,
  "votes_stored": 832
}
```

### Raising a Formal Dispute (On-Chain)

If your audit finds tampering, raise a dispute on the public Ethereum blockchain:

```bash
# Using web3 Python console or the bridge
python blockchain_bridge/web3_bridge.py
```

Or submit directly via the Hardhat console:

```javascript
await electionAudit.raiseDispute(
    "Block 43 hash mismatch — Merkle root tampered",
    "BOOTH_2",
    43
);
```

Open disputes **block result declaration** until the commission resolves them.

### Real-Time Sync

Your node automatically stays in sync via WebSocket:
- Receives `BLOCK_SEALED` events from the local server
- Fetches and verifies each new block immediately
- Falls back to polling every 60 seconds if WebSocket disconnects

---

## 6. Booth Operator Guide

### Your Responsibilities

- Start and maintain the **local booth server**
- Monitor booth status (LED panel, TFT display, logs)
- Coordinate with Poll Officers and machine operators
- Close the election when voting time ends
- Ensure sync to the central server

### Starting the Booth Server

```bash
python local_server/local_node.py
```

The server starts on `0.0.0.0:5000` by default.

### Status Indicators (LED Panel)

| LED | Color | Meaning |
|---|---|---|
| `server_online` | Green ON | Flask server running |
| `chain_valid` | Green ON | Last block sealed successfully |
| `central_sync` | Blue ON | Connected to central server |
| `vote_in_progress` | Yellow ON | Vote being processed |
| `error` | Red ON | An error occurred — check logs |

### Admin Operations

All admin endpoints require the `X-Admin-Secret` header.

#### Registering a New Voting Machine

```bash
curl -X POST http://localhost:5000/api/admin/register_machine \
  -H "X-Admin-Secret: your_admin_secret" \
  -H "Content-Type: application/json" \
  -d '{"machine_id": "MACHINE_2B", "pubkey_hex": "..."}'
```

#### Registering a Poll Officer

```bash
curl -X POST http://localhost:5000/api/admin/register_officer \
  -H "X-Admin-Secret: your_admin_secret" \
  -d '{"officer_id": "OFF002", "pubkey_hex": "...", "name": "Jane Smith"}'
```

#### Loading the Voter Roll

```bash
curl -X POST http://localhost:5000/api/admin/register_voters \
  -H "X-Admin-Secret: your_admin_secret" \
  -d '{"voter_ids": ["EL-001", "EL-002", "EL-003"]}'
```

#### Closing the Election

```bash
curl -X POST http://localhost:5000/api/admin/close_election \
  -H "X-Admin-Secret: your_admin_secret"
```

This:
1. Seals any remaining pending votes into a final block
2. Broadcasts `ELECTION_CLOSED` to all connected clients
3. Rejects any further vote submissions

#### Forcing a Manual Sync

```bash
curl -X POST http://localhost:5000/api/admin/force_sync \
  -H "X-Admin-Secret: your_admin_secret"
```

#### Validating the Chain

```bash
curl http://localhost:5000/api/admin/validate_chain \
  -H "X-Admin-Secret: your_admin_secret"
```

### Monitoring the Booth

```bash
# Sync status
curl http://localhost:5000/api/sync_status

# Current results
curl http://localhost:5000/api/results

# Full chain
curl http://localhost:5000/api/chain
```

---

## 7. Frequently Asked Questions

### For Voters

**Q: Can someone find out who I voted for?**
A: No. Your voter ID is never stored — only a one-way SHA-256 hash (which cannot be reversed). The receipt code is derived from that hash and doesn't indicate who you voted for.

**Q: What if I make a mistake selecting my candidate?**
A: Before confirming, you can go back and change your selection. Once confirmed, the vote is final.

**Q: Can I vote more than once?**
A: No. The token is consumed the moment you cast your vote. Any attempt to reuse it is rejected. A national registry of voter hashes also prevents cross-booth duplicate voting.

**Q: My receipt says "not found" — does that mean my vote wasn't counted?**
A: If the election is still in progress, your vote may be in the pending pool (not yet sealed into a block). Wait until a block is sealed (every 5 votes) and try again. If the election is closed and your receipt is still not found, contact the Election Commission.

---

### For Officers and Operators

**Q: What happens if the internet goes down during voting?**
A: Nothing changes for voters. The booth runs entirely on the local LAN. Votes are stored locally and automatically synced to the central server when connectivity is restored.

**Q: What if the booth server crashes mid-election?**
A: Restart it — `python local_server/local_node.py`. All sealed blocks are persisted in SQLite and reload automatically. Pending votes (not yet in a block) are lost, but those voters can re-vote with new tokens.

**Q: A voter claims they were given a "token already used" error but they haven't voted yet.**
A: This is a serious incident. The token was either used fraudulently or there is a system error. Document the incident, note the voter's ID and timestamp, and report to the Election Commission immediately.

**Q: Can a voting machine be swapped mid-election?**
A: Yes — register the replacement machine with the admin API. The old machine's public key remains registered (past votes remain valid); the new machine gets added alongside it.

---

### For Representatives

**Q: My audit shows a "hash mismatch" on one block. Is this definitely tampering?**
A: Not necessarily — it could also be a software bug or hardware fault. Document it, raise a formal on-chain dispute, and the Election Commission is required to investigate and resolve it before results can be declared.

**Q: The central server shows different results than my local copy.**
A: Your local copy is your independent ground truth. Export your evidence JSON and compare block-by-block with the central server's public chain. Raise a dispute for any discrepancy.

**Q: How do I verify a receipt for a voter who is not from my candidate's booth?**
A: The representative node syncs blocks from all booths via the central server. Your `verify_vote_by_receipt` function searches your entire local database regardless of booth origin.
