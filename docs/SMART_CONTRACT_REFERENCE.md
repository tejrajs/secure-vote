# SecureVote — Smart Contract Reference

**Solidity 0.8.20 | OpenZeppelin 5.0.0**

---

## Table of Contents

1. [Deployment Order and Addresses](#1-deployment-order-and-addresses)
2. [ElectionRegistry](#2-electionregistry)
3. [VoterTokenManager](#3-votertokenmanager)
4. [VoteLedger](#4-voteledger)
5. [ElectionAudit](#5-electionaudit)
6. [ElectionOrchestrator](#6-electionorchestrator)
7. [Events Reference](#7-events-reference)
8. [Integration Examples](#8-integration-examples)

---

## 1. Deployment Order and Addresses

Contracts must be deployed in this strict order (each depends on the previous):

```
1. ElectionRegistry(electionName, electionId)
       ↓ address passed to:
2. VoterTokenManager(registryAddress)
       ↓ both addresses passed to:
3. VoteLedger(registryAddress, tokenManagerAddress)
       ↓ registry + ledger addresses passed to:
4. ElectionAudit(registryAddress, voteLedgerAddress)
       ↓ all four addresses passed to:
5. ElectionOrchestrator(registryAddr, tokenMgrAddr, ledgerAddr, auditAddr)
```

After deployment, update `config.py`:

```python
CONTRACT_ADDRESSES = {
    "registry":     "0x...",
    "tokenManager": "0x...",
    "voteLedger":   "0x...",
    "electionAudit": "0x...",
    "orchestrator": "0x...",
}
ETH_ENABLED = True
```

---

## 2. ElectionRegistry

**File:** `contracts/ElectionRegistry.sol`
**Inherits:** `Ownable` (OpenZeppelin)

The root contract. Stores candidates, booths, and officers. Controls election lifecycle state. All other contracts reference this address.

### State Variables

| Variable | Type | Description |
|---|---|---|
| `electionCommission` | `address immutable` | Deployer — controls all commission functions |
| `electionName` | `string` | Human-readable election name |
| `electionId` | `string` | Machine-readable election identifier |
| `electionStarted` | `bool` | True after `startElection()` |
| `electionClosed` | `bool` | True after `closeElection()` |
| `startTime` | `uint256` | Unix timestamp of election start |
| `endTime` | `uint256` | Unix timestamp of election end |

### Structs

#### Candidate

```solidity
struct Candidate {
    string id;       // e.g., "C001"
    string name;     // e.g., "Alice Johnson"
    string party;    // e.g., "Party A"
    bool exists;
}
```

#### Booth

```solidity
struct Booth {
    string id;
    string name;
    string location;
    address sealerAddress;          // Ethereum address of the booth sealer
    bytes sealerPubKeyEd25519;      // Raw Ed25519 public key (32 bytes)
    bool exists;
    bool active;
}
```

#### Officer

```solidity
struct Officer {
    string id;
    string name;
    bytes pubKeyEd25519;            // Raw Ed25519 public key (32 bytes)
    bool exists;
    bool active;
}
```

### Functions

#### `registerCandidate(id, name, party)`

**Access:** `onlyCommission`, `notStarted`

Registers a candidate. Reverts if candidate ID already exists.

```javascript
await registry.registerCandidate("C001", "Alice Johnson", "Party A");
```

---

#### `registerBooth(id, name, location, sealerAddress, sealerPubKeyEd25519)`

**Access:** `onlyCommission`, `notStarted`

Registers a voting booth with its sealer's Ethereum address (for on-chain block submission auth) and Ed25519 public key (stored for reference).

```javascript
const edKey = ethers.toUtf8Bytes("32-byte-ed25519-pubkey-here...");
await registry.registerBooth("BOOTH_1", "City Hall", "Mumbai", sealer.address, edKey);
```

---

#### `registerOfficer(id, name, pubKeyEd25519)`

**Access:** `onlyCommission`, `notStarted`

Registers a poll officer.

---

#### `startElection(durationSeconds)`

**Access:** `onlyCommission`, `notStarted`

Starts the election. Requires:
- At least 2 registered candidates
- At least 1 registered booth
- `durationSeconds > 0`

```javascript
const TWENTY_FOUR_HOURS = 86400;
await registry.startElection(TWENTY_FOUR_HOURS);
```

---

#### `closeElection()`

**Access:** `onlyCommission`

Closes the election. Idempotent if already closed.

---

#### View Functions

| Function | Returns | Description |
|---|---|---|
| `getCandidateCount()` | `uint256` | Number of registered candidates |
| `getBoothCount()` | `uint256` | Number of registered booths |
| `isBoothAuthorized(address)` | `bool` | True if address is active sealer |
| `getBoothIdForSealer(address)` | `string` | Booth ID for a sealer address |
| `candidateExists(string)` | `bool` | True if candidate ID is registered |

---

## 3. VoterTokenManager

**File:** `contracts/VoterTokenManager.sol`

Manages on-chain one-time voter tokens. Tokens are stored as keccak256 hashes — the raw token string never touches the blockchain.

### Constants

| Constant | Value | Description |
|---|---|---|
| `TOKEN_EXPIRY_SECONDS` | `1800` | 30 minutes |

### Struct: Token

```solidity
struct Token {
    bytes32 tokenHash;      // keccak256 of raw token
    bytes32 voterHash;      // keccak256 of salt:voterId
    address issuedBy;       // Officer's Ethereum address
    string officerId;       // Off-chain officer ID
    uint256 issuedAt;       // Unix timestamp
    uint256 expiresAt;      // issuedAt + 1800
    bool used;              // True after consumption
    string usedAtBooth;     // Booth ID where used
    uint256 usedAt;         // When consumed
}
```

### Functions

#### `issueToken(tokenHash, voterHash)`

**Access:** Election must be active

Issues a token. Reverts if:
- Token hash already issued
- Voter already has a token

```javascript
const tokenHash = ethers.keccak256(ethers.toUtf8Bytes(rawToken));
const voterHash = ethers.keccak256(ethers.toUtf8Bytes(`${VOTE_SALT}:${voterId}`));
await tokenManager.issueToken(tokenHash, voterHash);
```

---

#### `consumeToken(tokenHash, boothId) → voterHash`

**Access:** Election must be active

Atomically burns the token and returns `voterHash`. Reverts if:
- Token not found
- Token already used
- Token expired

```javascript
const voterHash = await tokenManager.consumeToken(tokenHash, "BOOTH_1");
```

---

#### View Functions

| Function | Returns | Description |
|---|---|---|
| `isTokenValid(bytes32)` | `bool` | True if not used and not expired |
| `hasVoterToken(bytes32)` | `bool` | True if voter has any issued token |

---

## 4. VoteLedger

**File:** `contracts/VoteLedger.sol`

The main block ledger. Booths submit sealed blocks here. Enforces chain linkage and cross-booth double-vote detection.

### Struct: BlockRecord

```solidity
struct BlockRecord {
    string boothId;
    uint256 blockIndex;
    bytes32 blockHash;       // SHA-256 of canonical block JSON
    bytes32 previousHash;    // Prior block's blockHash
    bytes32 merkleRoot;      // Merkle root of all votes
    bytes sealerSigBytes;    // Ed25519 signature (stored for audit)
    uint256 submittedAt;     // On-chain timestamp
    uint256 voteCount;       // Total votes in block
}
```

### Functions

#### `submitBlock(boothId, blockIndex, blockHash, previousHash, merkleRoot, sealerSigBytes, candidateIds, candidateVotes, voterHashes)`

**Access:** `onlyAuthorizedSealer(boothId)`, election must have started

Submits a sealed block. Enforces:

1. **Sequential index** — `blockIndex == latestBlockIndex + 1`
2. **Chain linkage** — `previousHash == blocks[boothId][blockIndex-1].blockHash`
3. **Cross-booth double vote** — each `voterHash` in `voterHashes` must not exist in another booth's records

Emits `BlockSubmitted` on success.
Emits `CrossBoothDoubleVoteDetected` and reverts on cross-booth duplicate.
Emits `ChainIntegrityViolation` and reverts on chain break.

```javascript
const blockHashBytes32 = "0x" + blockHashHex;
const prevHashBytes32  = "0x" + prevHashHex;
const merkleBytes32    = "0x" + merkleRootHex;
const voterHashBytes   = voterHashes.map(h => "0x" + h);
const sigBytes         = "0x" + Buffer.from(sigBase64, 'base64').toString('hex');

await voteLedger.connect(sealer).submitBlock(
    "BOOTH_1",
    1,                          // blockIndex
    blockHashBytes32,
    prevHashBytes32,
    merkleBytes32,
    sigBytes,
    ["C001", "C002"],           // candidateIds
    [3n, 2n],                   // candidateVotes
    voterHashBytes,             // voterHashes
);
```

---

#### View Functions

| Function | Returns | Description |
|---|---|---|
| `getBlock(boothId, blockIndex)` | `BlockRecord` | Get a specific block |
| `getCandidateTally(candidateId)` | `uint256` | On-chain vote count for candidate |
| `getVoterBooth(voterHash)` | `string` | Which booth a voter voted at |

---

## 5. ElectionAudit

**File:** `contracts/ElectionAudit.sol`

Manages disputes that can block result declaration.

### Enum: DisputeStatus

```solidity
enum DisputeStatus {
    OPEN,       // 0 — active dispute
    RESOLVED,   // 1 — commission confirmed issue
    DISMISSED   // 2 — commission found no issue
}
```

### Struct: Dispute

```solidity
struct Dispute {
    uint256 id;
    address raisedBy;
    string description;
    string boothId;
    uint256 blockIndex;
    DisputeStatus status;
    uint256 raisedAt;
    uint256 resolvedAt;
    string resolution;
}
```

### Functions

#### `raiseDispute(description, boothId, blockIndex) → disputeId`

**Access:** Anyone

Creates a new dispute. Returns the dispute ID.

```javascript
const tx = await electionAudit.connect(representative)
    .raiseDispute("Block 43 Merkle root mismatch", "BOOTH_1", 43);
const receipt = await tx.wait();
// Parse DisputeRaised event for disputeId
```

---

#### `resolveDispute(disputeId, resolution)`

**Access:** `onlyCommission`

Marks dispute as `RESOLVED`. Use when a genuine issue was found and corrected.

---

#### `dismissDispute(disputeId, reason)`

**Access:** `onlyCommission`

Marks dispute as `DISMISSED`. Use when investigation finds no issue.

---

#### View Functions

| Function | Returns | Description |
|---|---|---|
| `getOpenDisputeCount()` | `uint256` | Number of OPEN disputes |
| `getDispute(id)` | `Dispute` | Full dispute record |
| `getTotalDisputeCount()` | `uint256` | All disputes ever raised |

---

## 6. ElectionOrchestrator

**File:** `contracts/ElectionOrchestrator.sol`

Manages result declaration with the 48-hour challenge window.

### Constants

| Constant | Value | Description |
|---|---|---|
| `CHALLENGE_WINDOW` | `48 hours` | How long after declaration representatives can challenge |

### Enum: ResultState

```solidity
enum ResultState {
    NONE,       // 0 — results not yet declared
    DECLARED,   // 1 — commission has declared a winner
    CHALLENGED, // 2 — a representative challenged the result
    FINALIZED   // 3 — results are permanently finalized
}
```

### Functions

#### `declareResults(winnerId)`

**Access:** `onlyCommission`

Requires:
- `registry.electionClosed() == true`
- `resultState == NONE`
- `electionAudit.getOpenDisputeCount() == 0`
- `winnerId` is a registered candidate

Starts the 48-hour challenge window.

```javascript
await orchestrator.declareResults("C001");
```

---

#### `challengeResults()`

**Access:** Anyone

Must be called within the 48-hour window. Sets `resultState = CHALLENGED`.

```javascript
await orchestrator.connect(representative).challengeResults();
```

---

#### `redeclareResults(winnerId)`

**Access:** `onlyCommission`

After resolving the challenge dispute(s), commission re-declares. Resets the challenge window.

---

#### `finalizeResults()`

**Access:** Anyone (permissionless after window closes)

Requires:
- `resultState == DECLARED`
- 48-hour window has elapsed
- No open disputes

Sets `resultsFinalized = true` permanently.

```javascript
await orchestrator.finalizeResults();
```

---

#### View Functions

| Function | Returns | Description |
|---|---|---|
| `getElectionStatus()` | `(started, closed, state, winnerId, finalized, openDisputes)` | Full status tuple |
| `getChallengeWindowEnd()` | `uint256` | Unix timestamp when window closes |
| `isChallengeWindowOpen()` | `bool` | True if currently challengeable |

```javascript
const [started, closed, state, winnerId, finalized, openDisputes] =
    await orchestrator.getElectionStatus();
```

---

## 7. Events Reference

### ElectionRegistry

| Event | Parameters | Trigger |
|---|---|---|
| `CandidateRegistered` | `candidateId, name, party` | `registerCandidate()` |
| `BoothRegistered` | `boothId, name, sealerAddress` | `registerBooth()` |
| `OfficerRegistered` | `officerId, name` | `registerOfficer()` |
| `ElectionStarted` | `startTime, endTime` | `startElection()` |
| `ElectionClosed` | `closedAt` | `closeElection()` |

### VoterTokenManager

| Event | Parameters | Trigger |
|---|---|---|
| `TokenIssued` | `tokenHash, voterHash, officerId` | `issueToken()` |
| `TokenConsumed` | `tokenHash, voterHash, boothId` | `consumeToken()` |

### VoteLedger

| Event | Parameters | Trigger |
|---|---|---|
| `BlockSubmitted` | `boothId, blockIndex, blockHash, merkleRoot, voteCount` | Successful `submitBlock()` |
| `CrossBoothDoubleVoteDetected` | `voterHash, boothIdFirst, boothIdSecond` | Before revert on duplicate |
| `ChainIntegrityViolation` | `boothId, blockIndex, reason` | Before revert on chain break |

### ElectionAudit

| Event | Parameters | Trigger |
|---|---|---|
| `DisputeRaised` | `disputeId, raisedBy, boothId, blockIndex, description` | `raiseDispute()` |
| `DisputeResolved` | `disputeId, resolution` | `resolveDispute()` |
| `DisputeDismissed` | `disputeId, reason` | `dismissDispute()` |

### ElectionOrchestrator

| Event | Parameters | Trigger |
|---|---|---|
| `ResultsDeclared` | `winnerId, declaredAt` | `declareResults()` |
| `ResultsChallenged` | `challenger, challengedAt` | `challengeResults()` |
| `ResultsFinalized` | `winnerId, finalizedAt` | `finalizeResults()` |

---

## 8. Integration Examples

### Python — Submit Block via Web3Bridge

```python
from blockchain_bridge.web3_bridge import Web3Bridge
from config import Config

bridge = Web3Bridge(
    rpc_url=Config.ETH_RPC_URL,
    private_key=Config.ETH_SEALER_PRIVATE_KEY,
    contract_addresses=Config.CONTRACT_ADDRESSES,
    enabled=Config.ETH_ENABLED,
)

block = {
    "index": 1,
    "votes": [...],
    "previous_hash": "0" * 64,
    "timestamp": 1710000000.0,
    "sealed_by": "BOOTH_1",
    "merkle_root": "abc123...",
    "block_hash": "def456...",
    "sealer_sig": "base64sig...",
}

candidate_tally = {"C001": 3, "C002": 2}

result = bridge.submit_block("BOOTH_1", block, candidate_tally)
print(result)  # {"submitted": True, "tx_hash": "0x..."}
```

### JavaScript — Listen to BlockSubmitted Events

```javascript
const filter = voteLedger.filters.BlockSubmitted();
voteLedger.on(filter, (boothId, blockIndex, blockHash, merkleRoot, voteCount) => {
    console.log(`Block ${blockIndex} from ${boothId}: ${voteCount} votes`);
    console.log(`Hash: ${blockHash}, Merkle: ${merkleRoot}`);
});
```

### JavaScript — Full Election Lifecycle Script

```javascript
const { ethers } = require("hardhat");

async function runElection() {
    const [commission, sealer, officer, voter1, voter2] = await ethers.getSigners();

    // 1. Setup (pre-election)
    await registry.registerCandidate("C001", "Alice", "Party A");
    await registry.registerCandidate("C002", "Bob",   "Party B");
    await registry.registerBooth("BOOTH_1", "Hall", "City", sealer.address, "0x" + "00".repeat(32));

    // 2. Start
    await registry.startElection(86400);

    // 3. Issue + consume token
    const rawToken = ethers.randomBytes(16);
    const tokenHash = ethers.keccak256(rawToken);
    const voterHash = ethers.keccak256(ethers.toUtf8Bytes("voter1"));
    await tokenManager.connect(officer).issueToken(tokenHash, voterHash);
    await tokenManager.connect(sealer).consumeToken(tokenHash, "BOOTH_1");

    // 4. Submit block
    const blockHash = ethers.keccak256(ethers.toUtf8Bytes("block1"));
    await voteLedger.connect(sealer).submitBlock(
        "BOOTH_1", 1, blockHash, ethers.ZeroHash,
        ethers.keccak256(ethers.toUtf8Bytes("merkle")),
        "0x", ["C001"], [1n], [voterHash]
    );

    // 5. Close + declare
    await registry.closeElection();
    await orchestrator.declareResults("C001");

    // 6. Wait 48h (in tests: time.increase)
    // 7. Finalize
    await orchestrator.finalizeResults();

    const status = await orchestrator.getElectionStatus();
    console.log("Finalized:", status[4]);  // true
}
```
