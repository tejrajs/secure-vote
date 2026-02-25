# SecureVote — Security Model

**Audience: Security Auditors, Election Observers, Technical Reviewers**

---

## Table of Contents

1. [Threat Model](#1-threat-model)
2. [Cryptographic Primitives](#2-cryptographic-primitives)
3. [Key Hierarchy](#3-key-hierarchy)
4. [Vote Privacy Architecture](#4-vote-privacy-architecture)
5. [Vote Integrity Chain](#5-vote-integrity-chain)
6. [Double Vote Prevention — Three Layers](#6-double-vote-prevention--three-layers)
7. [Tamper Detection](#7-tamper-detection)
8. [Access Control Matrix](#8-access-control-matrix)
9. [Trust Assumptions](#9-trust-assumptions)
10. [Known Limitations](#10-known-limitations)
11. [Security Configuration Checklist](#11-security-configuration-checklist)

---

## 1. Threat Model

### Assets to Protect

| Asset | Consequence of Compromise |
|---|---|
| Vote secrecy | Voter coercion, targeted harassment |
| Vote integrity | Election result manipulation |
| Voter eligibility | Ballot stuffing |
| Result authenticity | Disputed elections, loss of public trust |

### Threat Actors Considered

| Actor | Capability | Mitigations |
|---|---|---|
| Rogue Voting Machine | Submits fake votes, replays votes | Machine Ed25519 signature required; machine must be pre-registered |
| Rogue Poll Officer | Issues multiple tokens to one voter, issues tokens without identity verification | Token issued only once per voter hash; officer signs every token (audit trail) |
| Rogue Booth Operator | Tampers with blockchain database, replaces sealed blocks | Block hash chain; sealer Ed25519 signature; representative holds full copy |
| Man-in-the-Middle on LAN | Intercepts votes in transit | HTTPS between all nodes (TLS); request signing |
| Compromised Central Server | Returns falsified national results | Sealer Ed25519 signatures verified independently; representatives have independent copies |
| Nation-State Attacker | Compromises Ethereum nodes | Multiple nodes; public verifiability; 48h challenge window |
| Insider (Election Commission) | Declares wrong winner | On-chain immutability; 48h public challenge; open disputes block finalization |

### Out of Scope

- Physical ballot box stuffing (system is electronic only)
- Voter coercion by third parties (social problem, not technical)
- Side-channel attacks on Raspberry Pi hardware
- Attacks against the underlying Ethereum consensus

---

## 2. Cryptographic Primitives

| Primitive | Algorithm | Purpose | Justification |
|---|---|---|---|
| Asymmetric signing | **Ed25519** | Machine vote signing, block sealing, officer token signing | Deterministic, no nonce needed, 64-byte signatures, constant-time |
| Hash function | **SHA-256** | Block hashes, voter ID hashing, Merkle tree | Standard, widely audited |
| Token generation | `secrets.token_hex(16)` | One-time voter tokens | Cryptographically secure PRNG (OS-backed) |
| Key format | **PKCS8 PEM** | Key storage on disk | Standard format, compatible with `cryptography` library |
| Key permissions | `chmod 600` | Private key files | OS-level access restriction |

### What Is NOT Used

| Algorithm | Reason Excluded |
|---|---|
| RSA | Slow, large keys, padding oracle risks |
| ECDSA | Non-deterministic (requires random nonce), more complex |
| SHA-1 / MD5 | Broken for collision resistance |
| `random` module | Not cryptographically secure |
| Symmetric encryption for votes | Votes must be publicly auditable |

---

## 3. Key Hierarchy

```
Election Commission
│
└── Sealer Keypair (per booth)
    ├── Private key: keys/local_sealer.pem  [Ed25519, chmod 600]
    │   Used to: seal blocks (sign block_hash)
    └── Public key: hex string
        Registered with: Central server, on-chain (Ethereum)
        Distributed to: All representative nodes

Poll Officer
│
└── Officer Keypair (per officer)
    ├── Private key: keys/officer_{OFFICER_ID}.pem  [Ed25519, chmod 600]
    │   Used to: sign every token issuance
    └── Public key: hex string
        Registered with: Booth local server, voter_auth DB

Voting Machine
│
└── Machine Keypair (per machine)
    ├── Private key: keys/machine_{MACHINE_ID}.pem  [Ed25519, chmod 600]
    │   Used to: sign every vote submitted
    └── Public key: hex string
        Registered with: Booth local server, blockchain DB
```

### Key Storage Rules

1. **Private keys** are PEM files with `chmod 600` (owner-readable only)
2. **Private keys are never transmitted** — only public keys are shared
3. **Public keys** are stored as 64-character hex strings in SQLite
4. **Backup**: Private keys must be backed up to offline encrypted storage
5. **Rotation**: Keys are generated once per election; rotation requires re-registration

---

## 4. Vote Privacy Architecture

### Voter Identity Isolation

The system is designed so that **voter identities are isolated at each layer**:

```
Voter ID (e.g., "EL-2024-00123456")
    │
    ↓  SHA-256(VOTE_SALT + ":" + voter_id)
    │
Voter Hash (64-char hex)  ← only this is ever stored or transmitted
    │
    ↓  First 16 chars → split at 8
    │
Receipt (e.g., "A3F8B2C1-D4E5F6A7")  ← given to voter
```

| Layer | What is stored |
|---|---|
| Officer desk | Voter ID (checked against electoral roll; not written to blockchain DB) |
| Voter auth DB | Voter ID in `registered_voters` table (plaintext — treat as PII) |
| Token record | Voter hash only |
| Blockchain | Voter hash only |
| Central server | Voter hash only |
| Ethereum | Voter hash (as bytes32) only |
| Receipt | Prefix of voter hash (16 hex chars) |

### VOTE_SALT Security

The `VOTE_SALT` is a secret value in `config.py`. Its properties:

- Without it, voter hashes cannot be computed from voter IDs → **voter identity protection**
- With it, any hash can be verified against a voter ID → **audit capability**
- Loss of the salt makes **receipts unverifiable** — protect it as sensitive material

**Never commit VOTE_SALT to version control.**

### Vote Contents Are Public

Individual votes (voter_hash, candidate_id, booth_id, machine_id, timestamp) are **publicly visible** in sealed blocks. This is intentional for auditability. The privacy guarantee is:

> The voter_hash cannot be traced back to a voter ID without the VOTE_SALT.

---

## 5. Vote Integrity Chain

Every vote passes through a chain of cryptographic attestations:

### Step 1 — Officer Token Signature

When an officer issues a token, they sign:

```json
{
    "voter_hash": "sha256hex...",
    "token":      "32hexchars...",
    "officer_id": "OFF001",
    "issued_at":  1710000000.0
}
```

with their Ed25519 private key. This signature is stored alongside the token and **verified on consumption**. An officer cannot deny issuing a token, and a token cannot be forged without the officer's private key.

### Step 2 — Machine Vote Signature

When a machine casts a vote, it signs:

```json
{
    "voter_hash":   "sha256hex...",
    "candidate_id": "C001",
    "booth_id":     "BOOTH_1",
    "machine_id":   "MACHINE_1A",
    "timestamp":    1710000000.123
}
```

with its Ed25519 private key. The local server **verifies this signature** before accepting the vote. An unregistered machine or a forged signature is rejected.

### Step 3 — Block Merkle Tree

When 5 votes accumulate, a Merkle tree is built from their canonical JSON representations. The Merkle root is a cryptographic commitment to all votes in the block — changing any vote changes the root.

```
                    Root
                  /       \
            H(AB)           H(CC)         ← odd count: C duplicated
           /     \         /
         H(A)   H(B)     H(C)
          │       │       │
       vote A   vote B  vote C
```

### Step 4 — Block Sealer Signature

The sealer signs the SHA-256 hash of the block's canonical JSON with its Ed25519 key:

```
block_hash = SHA-256(canonical_block_json)
sealer_sig = Ed25519.sign(sealer_private_key, block_hash)
```

This creates an unforgeable attestation that the booth operator sealed this specific block.

### Step 5 — Block Hash Chain (PoA Blockchain)

Each block's `previous_hash` field contains the prior block's `block_hash`. This creates a tamper-evident chain: modifying any historical block invalidates all subsequent hashes.

```
Genesis [hash=0x0000...] ← Block 1 [prev=0x0000..., hash=abc123...] ← Block 2 [prev=abc123..., hash=def456...]
```

---

## 6. Double Vote Prevention — Three Layers

The system enforces three **independent** layers of double-vote prevention. All three must be bypassed for a double vote to succeed.

### Layer 1 — Token Burn (Local, Atomic)

```python
# In voter_auth.py — consume_token()
updated = conn.execute(
    "UPDATE voter_tokens SET used=1 WHERE token=? AND used=0",
    (token,)
).rowcount
if updated == 0:
    return {"valid": False, "reason": "Token already used (race condition)"}
```

The token is burned **atomically** in SQLite with a conditional update (`WHERE used=0`). A concurrent second request gets `rowcount=0` and is rejected. This prevents replay attacks and race conditions.

### Layer 2 — Voter Hash Set (Local, In-Memory + Persistent)

```python
# In blockchain.py — add_vote()
if vote.voter_hash in self._used_voter_hashes:
    return {"success": False, "error": "Voter has already voted"}
self._used_voter_hashes.add(vote.voter_hash)
```

The voter hash set is maintained in memory for fast O(1) lookup and persisted to `used_voters` SQLite table. This prevents a voter from obtaining two tokens via different officers and voting twice at the same booth.

### Layer 3 — National Voter Hash Registry (Central, Cross-Booth)

```python
# In central_node.py — validate_and_store_block()
for vote in votes:
    voter_hash = vote.get("voter_hash")
    existing = conn.execute(
        "SELECT booth_id FROM national_voters WHERE voter_hash=?", (voter_hash,)
    ).fetchone()
    if existing and existing["booth_id"] != booth_id:
        issues.append(f"Cross-booth double vote: {voter_hash[:8]}...")
```

When blocks sync to the central server, every voter hash is checked against the global `national_voters` table. A voter who has voted in Booth 1 cannot also vote in Booth 2 — their hash is already in the table with a different booth_id.

**On the Ethereum smart contract**, this is also enforced:

```solidity
if (bytes(existingBooth).length > 0 &&
    keccak256(bytes(existingBooth)) != keccak256(bytes(boothId))) {
    emit CrossBoothDoubleVoteDetected(vh, existingBooth, boothId);
    revert("Cross-booth double vote detected");
}
```

---

## 7. Tamper Detection

### Local Chain Validation

```python
blockchain.is_chain_valid({BOOTH_ID: sealer_pubkey_hex})
```

Checks per block:
1. `block_hash == SHA-256(canonical_block_json)` — detects any content change
2. `block.previous_hash == chain[i-1].block_hash` — detects chain insertion/deletion
3. `Ed25519.verify(sealer_pubkey, block_hash, sealer_sig)` — detects unauthorized sealing
4. `compute_merkle_root(votes) == block.merkle_root` — detects vote tampering within block

### Representative Independent Audit

Representatives run `full_audit()` on their independent local copy, which performs the same checks. Since they received the chain directly via WebSocket or polling, they independently detect:

- Any modification to sealed blocks after broadcast
- Any block substitution
- Any vote modification within a block

The representative's copy is received in real time as blocks are sealed — an attacker would need to tamper **before** the block is broadcast to all representative nodes simultaneously.

### On-Chain Immutability

Blocks submitted to `VoteLedger.sol` are:
- Stored by `(boothId, blockIndex)` — overwriting is rejected (no UPDATE path)
- The chain linkage check (`previousHash` must match last block) prevents insertion
- The Ethereum consensus layer makes historical records immutable

---

## 8. Access Control Matrix

| Action | Token | Machine Sig | Officer Sig | Admin Secret | Booth Token | On-Chain Role |
|---|---|---|---|---|---|---|
| Cast a vote | ✅ Required | ✅ Required | | | | |
| Issue a token | | | ✅ Required | | | |
| Register machine | | | | ✅ Required | | |
| Register officer | | | | ✅ Required | | |
| Load voter roll | | | | ✅ Required | | |
| Close election | | | | ✅ Required | | |
| Validate chain | | | | ✅ Required | | |
| Submit block (central) | | | | | ✅ Required | |
| Submit block (on-chain) | | | | | | Sealer address |
| Declare results (on-chain) | | | | | | Commission only |
| Challenge results | | | | | | Any address |

---

## 9. Trust Assumptions

The security model requires the following to be true:

| Assumption | If Violated |
|---|---|
| Sealer private key is secret | Attacker can forge block signatures |
| Officer private keys are secret | Attacker can issue arbitrary tokens |
| Machine private keys are secret | Attacker can submit votes bypassing token check (but voter hash must still be valid) |
| VOTE_SALT is secret | Voter IDs can be reverse-engineered from hashes |
| At least one honest representative node exists | Tampered blocks may go undetected on-chain |
| SQLite files are not accessible to adversaries | Voter auth DB exposes voter IDs in plaintext |
| Booth token (X-Booth-Token) is secret | Attacker can submit arbitrary blocks to central server |

### What Honest Minority Guarantees

Even if the Election Commission, all booth operators, and all machine operators collude:
- **Representatives** with independent chain copies can detect any tampering
- On-chain disputes block result declaration
- The public Ethereum record is immutable once written

---

## 10. Known Limitations

### No Coercion Resistance

The receipt allows voters to prove which candidate they voted for (to a coercer). This is an inherent trade-off between verifiability and coercion resistance. Blind signature schemes or zero-knowledge proofs could address this but are significantly more complex.

### Timing Side Channels

The 5-vote block seal creates a timing side channel — an observer at the booth can associate the timing of the `BLOCK_SEALED` event with individual voters. In small precincts with few voters, this could narrow down who voted for whom. Mitigation: add artificial delay or use larger block sizes.

### Offline Voter Roll Security

The `registered_voters` table in the voter auth SQLite DB stores **plaintext voter IDs**. Physical access to this file exposes PII. Encrypt the database at rest using SQLCipher or filesystem encryption.

### Token Window

The 30-minute token validity window means a compromised officer could issue a token and pass it to a third party within that window. This is an operational security constraint.

### Partial Sync Loss

If the central server is never reachable (total network isolation), cross-booth double vote detection only happens on-chain (post-election). If ETH is also disabled, cross-booth double voting is theoretically possible if an attacker obtains two valid tokens at different booths.

---

## 11. Security Configuration Checklist

Before election day:

```bash
# Generate VOTE_SALT — do this once, never regenerate
python -c "import secrets; print(secrets.token_hex(32))"
# Store offline. Update config.py → VOTE_SALT

# Generate ADMIN_SECRET
python -c "import secrets; print(secrets.token_hex(32))"
# Update config.py → ADMIN_SECRET

# Generate BOOTH_TOKEN per booth
python -c "import secrets; print(secrets.token_hex(32))"
# Update config.py → BOOTHS[booth_id]["token"]

# Generate TLS certificates
bash scripts/gen_certs.sh

# Verify key permissions
ls -la keys/
# Must show: -rw------- (600) for all .pem files

# Verify VOTE_SALT is not the default
python -c "from config import Config; assert Config.VOTE_SALT != 'ELECTION_SALT_2024_CHANGE', 'Change VOTE_SALT!'"

# Run chain validation after test votes
curl http://localhost:5000/api/admin/validate_chain -H "X-Admin-Secret: $ADMIN_SECRET"
# Must return: {"valid": true, ...}
```
