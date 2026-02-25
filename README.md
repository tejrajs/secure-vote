# SecureVote — Election Blockchain System

A tamper-resistant election system that runs on a local LAN network during voting and syncs to a central server and public blockchain after each block is sealed.

## Documentation

| Document | Audience | Description |
|---|---|---|
| [Installation Guide](docs/INSTALLATION.md) | Developers, Admins | Complete installation instructions for all platforms |
| [User Manual](docs/USER_MANUAL.md) | All stakeholders | Voter, officer, machine operator, representative, and booth operator guides |
| [Administrator Guide](docs/ADMIN_GUIDE.md) | Election Commission | Full admin lifecycle: setup, monitoring, closing, and declaring results |
| [Hardware Setup Guide](docs/HARDWARE_SETUP.md) | Booth Technicians | Raspberry Pi wiring, hardware drivers, GPIO pinout, and testing |
| [API Reference](docs/API_REFERENCE.md) | Developers | Complete REST API and WebSocket event reference |
| [Security Model](docs/SECURITY_MODEL.md) | Security Auditors | Threat model, cryptographic primitives, key hierarchy, and trust assumptions |
| [Smart Contract Reference](docs/SMART_CONTRACT_REFERENCE.md) | Blockchain Developers | All contract functions, events, structs, and integration examples |
| [Deployment Runbook](docs/DEPLOYMENT_RUNBOOK.md) | System Administrators | Step-by-step production deployment, election day procedures, rollback |
| [Troubleshooting Guide](docs/TROUBLESHOOTING.md) | All technical staff | Common errors, diagnostic commands, database inspection |
| [Private Geth Chain](docs/PRIVATE_GETH_CHAIN.md) | Infrastructure Engineers | Full setup of a private Clique PoA Geth node for staging and production |

## Architecture

```
LAYER 4 — PUBLIC BLOCKCHAIN (Ethereum / Private Geth chain)
LAYER 3 — CENTRAL SERVER (National aggregation)
LAYER 2 — LOCAL BOOTH LAN (Per-booth, offline-first)
LAYER 1 — HARDWARE (Raspberry Pi, Fingerprint, NFC, LEDs)
```

## Security Model

- **Ed25519** signatures on every vote (by machine) and every block (by sealer)
- **Merkle tree** per block enables per-vote proof without revealing all votes
- **One-time tokens** signed by officers — voter ID never stored
- **Three-layer double vote prevention**: token burn → local voter set → central national registry
- **Zero trust**: no single party can tamper without detection

## Quick Start

### Python Setup

```bash
# Create and activate a virtual environment (required)
python3 -m venv venv
source venv/bin/activate      # On Windows: venv\Scripts\activate

pip install -r requirements.txt

# Generate TLS certs (production)
bash scripts/gen_certs.sh

# Start central server
python central_server/central_node.py

# Start local booth server
python local_server/local_node.py

# Pre-election setup (keys + registration)
python scripts/setup.py

# Start voting machine
python voting_machine/voting_app.py

# Officer token issuance
python officer_app/officer_terminal.py

# Representative node (independent audit)
python representative/rep_node.py
```

### Solidity / Hardhat Setup

```bash
npm install
npx hardhat compile
node scripts/export_abis.js
npx hardhat node
npx hardhat run scripts/deploy.js --network localhost
npx hardhat test
```

### Running Tests

```bash
# Python unit tests
pytest test/test_crypto.py test/test_merkle.py test/test_voter_auth.py test/test_blockchain.py

# Integration tests
pytest test/test_integration.py

# Solidity tests
npx hardhat test
```

## Project Structure

```
securevote/
├── core/               # Shared cryptographic core (crypto, merkle, blockchain, voter_auth)
├── local_server/       # Booth LAN server (Flask + SocketIO)
├── central_server/     # National aggregation server
├── voting_machine/     # Physical voting terminal + hardware drivers
├── officer_app/        # Poll officer token issuance
├── representative/     # Independent auditor node
├── contracts/          # Solidity smart contracts
├── blockchain_bridge/  # Python ↔ Ethereum bridge
├── scripts/            # Setup, deployment, and tooling scripts
└── test/               # Unit, integration, and Solidity tests
```

## Configuration

All configuration lives in `config.py`. Key settings:

- `BOOTH_ID` — Unique booth identifier
- `BOOTH_TOKEN` — Authentication token for central server
- `VOTE_SALT` — Salt for voter ID hashing (never expose)
- `ADMIN_SECRET` — Admin API authentication
- `CANDIDATES` — Dict of candidate IDs and names
- `HARDWARE` — Feature flags for physical hardware

## Hardware (Raspberry Pi)

Set hardware flags in `config.py`:

```python
HARDWARE = {
    'fingerprint_enabled': True,   # AS608 on /dev/ttyAMA0
    'nfc_enabled': True,           # MFRC522 on SPI
    'printer_enabled': True,       # Thermal printer on UART
    'leds_enabled': True,          # WS2812B status LEDs
    'tft_enabled': True,           # ST7735 160x128 display
}
```

## Smart Contracts

Deployment order (strict dependency chain):

1. `ElectionRegistry` — candidates, booths, officers
2. `VoterTokenManager` — on-chain one-time tokens
3. `VoteLedger` — block submission, national tally
4. `ElectionAudit` — disputes, audit log
5. `ElectionOrchestrator` — results declaration, 48h challenge window

## Key Design Decisions

| Decision | Reason |
|---|---|
| Ed25519 over ECDSA | Faster, smaller sigs, no random nonce |
| PoA over PoW | Elections are permissioned |
| Merkle tree per block | Per-vote proof without revealing all votes |
| SQLite | No external DB server, works offline |
| One-time tokens | Voter ID never reaches voting machine |
| Officer signs tokens | Chain of custody: officer → token → vote → block |
| 48h challenge window | Legally meaningful time for parties to review |
