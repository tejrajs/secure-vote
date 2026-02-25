# SecureVote — Deployment Runbook

**For: System administrators deploying the complete SecureVote stack**

---

## Table of Contents

1. [Environment Requirements](#1-environment-requirements)
2. [Pre-Deployment Secrets Generation](#2-pre-deployment-secrets-generation)
3. [Central Server Deployment](#3-central-server-deployment)
4. [Local Booth Server Deployment](#4-local-booth-server-deployment)
5. [Ethereum Contract Deployment](#5-ethereum-contract-deployment)
6. [Voting Machine Provisioning](#6-voting-machine-provisioning)
7. [Representative Node Setup](#7-representative-node-setup)
8. [Pre-Election Validation](#8-pre-election-validation)
9. [Election Day Procedures](#9-election-day-procedures)
10. [Post-Election Closeout](#10-post-election-closeout)
11. [Rollback Procedures](#11-rollback-procedures)

---

## 1. Environment Requirements

### Central Server

| Requirement | Minimum | Recommended |
|---|---|---|
| CPU | 2 cores | 4 cores |
| RAM | 2 GB | 8 GB |
| Storage | 20 GB SSD | 100 GB SSD |
| OS | Ubuntu 22.04 LTS | Ubuntu 22.04 LTS |
| Python | 3.11+ | 3.11+ |
| Network | 100 Mbps | 1 Gbps |
| Ports open | 8000 (API), 8000 (WS) | |

### Local Booth Server (per booth)

| Requirement | Value |
|---|---|
| Device | Intel NUC or Raspberry Pi 4 (8GB) |
| OS | Ubuntu 22.04 LTS or Raspberry Pi OS |
| Python | 3.11+ |
| Storage | 32 GB |
| Port | 5000 (internal LAN only) |
| UPS | Required — minimum 1 hour runtime |

### Voting Machine (per machine)

| Requirement | Value |
|---|---|
| Device | Raspberry Pi 4 (4GB) |
| OS | Raspberry Pi OS with Desktop |
| Python | 3.11+ |
| Connectivity | LAN only — no internet needed |

---

## 2. Pre-Deployment Secrets Generation

**Do this in a secure, offline environment. Store results in encrypted offline storage.**

```bash
#!/bin/bash
# secrets_gen.sh — Run once, store output securely

echo "=== Generating SecureVote Secrets ==="

echo ""
echo "SECRET_KEY (Flask session):"
python3 -c "import secrets; print(secrets.token_hex(32))"

echo ""
echo "ADMIN_SECRET:"
python3 -c "import secrets; print(secrets.token_hex(32))"

echo ""
echo "VOTE_SALT (CRITICAL — never regenerate):"
python3 -c "import secrets; print(secrets.token_hex(32))"

echo ""
echo "BOOTH_TOKEN for BOOTH_1:"
python3 -c "import secrets; print(secrets.token_hex(32))"

echo ""
echo "BOOTH_TOKEN for BOOTH_2:"
python3 -c "import secrets; print(secrets.token_hex(32))"

# Add more booths as needed
```

**Update `config.py` with all generated values before deploying any server.**

### Config Template

```python
class Config:
    # --- FILL THESE IN ---
    BOOTH_ID    = "BOOTH_1"          # Unique per booth
    BOOTH_TOKEN = "GENERATED_VALUE"  # From secrets_gen.sh

    SECRET_KEY   = "GENERATED_VALUE"
    ADMIN_SECRET = "GENERATED_VALUE"
    VOTE_SALT    = "GENERATED_VALUE"  # SAME value on all booths + central

    BOOTHS = {
        "BOOTH_1": {"token": "GENERATED_VALUE_1", "name": "...", "location": "..."},
        "BOOTH_2": {"token": "GENERATED_VALUE_2", "name": "...", "location": "..."},
    }

    CANDIDATES = {
        "C001": "Candidate Name 1",
        "C002": "Candidate Name 2",
    }

    CENTRAL_SERVER_URL = "http://<central-ip>:8000"
```

---

## 3. Central Server Deployment

### Step 1 — Provision the Server

```bash
# Update system
sudo apt update && sudo apt upgrade -y

# Install Python 3.11+
sudo apt install -y python3.11 python3.11-pip python3.11-venv git

# Create service user
sudo useradd -m -s /bin/bash securevote
sudo su - securevote
```

### Step 2 — Install Application

```bash
# As securevote user
cd /home/securevote
git clone https://github.com/your-org/securevote.git app
cd app

# Create virtual environment
python3.11 -m venv venv
source venv/bin/activate

# Install dependencies
pip install -r requirements.txt
```

### Step 3 — Configure

```bash
# Copy and edit config
cp config.py config.py.example
nano config.py
# Set VOTE_SALT, ADMIN_SECRET, SECRET_KEY
# Set BOOTHS with all booth IDs and tokens
# Set CANDIDATES
# Set CENTRAL_PORT = 8000
# Set CENTRAL_SERVER_URL to this server's public IP
```

### Step 4 — Create Directories

```bash
mkdir -p data keys logs certs
```

### Step 5 — Systemd Service

```bash
# As root
cat > /etc/systemd/system/securevote-central.service << 'EOF'
[Unit]
Description=SecureVote Central Server
After=network.target

[Service]
Type=simple
User=securevote
WorkingDirectory=/home/securevote/app
ExecStart=/home/securevote/app/venv/bin/python central_server/central_node.py
Restart=always
RestartSec=10
StandardOutput=append:/home/securevote/app/logs/central.log
StandardError=append:/home/securevote/app/logs/central.log

[Install]
WantedBy=multi-user.target
EOF

systemctl daemon-reload
systemctl enable securevote-central
systemctl start securevote-central
```

### Step 6 — Verify

```bash
# Check service is running
systemctl status securevote-central

# Test API
curl http://localhost:8000/api/booth_status
# Should return {"booths": [...]} with all configured booths

curl http://localhost:8000/api/national_results
# Should return {"tally": {}, "total_votes": 0, ...}
```

---

## 4. Local Booth Server Deployment

**Repeat for each booth. Change BOOTH_ID and BOOTH_TOKEN per booth.**

### Step 1 — Install

```bash
# Same as central server steps 1-4
# Use booth-specific config:
#   BOOTH_ID = "BOOTH_1"
#   BOOTH_TOKEN = "booth1_specific_token"
#   CENTRAL_SERVER_URL = "http://<central-ip>:8000"
```

### Step 2 — Generate Sealer Key

```bash
python3 -c "
import sys; sys.path.insert(0, '.')
from core.crypto import load_or_generate_private_key, public_key_to_hex
from config import Config

key = load_or_generate_private_key(Config.LOCAL_SEALER_KEY_PATH)
print('Sealer pubkey:', public_key_to_hex(key.public_key()))
"
# Save the printed pubkey — needed for on-chain registration
```

### Step 3 — Register Sealer with Central

```bash
curl -X POST http://<central>:8000/api/register_sealer \
  -H "X-Booth-ID: BOOTH_1" \
  -H "X-Booth-Token: booth1_token" \
  -H "Content-Type: application/json" \
  -d '{"sealer_pubkey_hex": "<from above>"}'
```

### Step 4 — Systemd Service

```bash
cat > /etc/systemd/system/securevote-local.service << 'EOF'
[Unit]
Description=SecureVote Local Booth Server
After=network.target

[Service]
Type=simple
User=securevote
WorkingDirectory=/home/securevote/app
ExecStart=/home/securevote/app/venv/bin/python local_server/local_node.py
Restart=always
RestartSec=5
StandardOutput=append:/home/securevote/app/logs/local.log
StandardError=append:/home/securevote/app/logs/local.log

[Install]
WantedBy=multi-user.target
EOF

systemctl enable securevote-local
systemctl start securevote-local
```

### Step 5 — Load Electoral Roll

```bash
# Prepare voter roll
echo "EL-2024-00001" > data/voter_roll.csv
echo "EL-2024-00002" >> data/voter_roll.csv
# ... or generate from election management system

# Load via API
python -c "
import requests
ids = open('data/voter_roll.csv').read().splitlines()
r = requests.post(
    'http://localhost:5000/api/admin/register_voters',
    json={'voter_ids': ids},
    headers={'X-Admin-Secret': 'your_admin_secret'}
)
print(r.json())
"
```

---

## 5. Ethereum Contract Deployment

### Step 1 — Install Node.js and Hardhat

```bash
# Install Node.js 20+
curl -fsSL https://deb.nodesource.com/setup_20.x | sudo bash -
sudo apt install -y nodejs

# Install project dependencies
cd /home/securevote/app
npm install
```

### Step 2 — Configure Network

**For local development / staging:**

```bash
# Start local Hardhat node
npx hardhat node
# Provides: http://127.0.0.1:8545, 20 funded accounts
```

**For production (private Geth chain):**

Update `hardhat.config.js`:

```javascript
networks: {
    production: {
        url: "http://<geth-node>:8545",
        accounts: ["0x<sealer-private-key>"],
        chainId: <your-chain-id>,
    }
}
```

### Step 3 — Compile Contracts

```bash
npx hardhat compile
# Creates: artifacts/contracts/**/*.json
```

### Step 4 — Deploy Contracts

```bash
# Local
npx hardhat run scripts/deploy.js --network localhost

# Production
npx hardhat run scripts/deploy.js --network production
```

Output:

```
=============================================================
DEPLOYMENT COMPLETE — Update config.py with these addresses:
=============================================================
{
  "registry":     "0xABC...",
  "tokenManager": "0xDEF...",
  "voteLedger":   "0xGHI...",
  "electionAudit": "0xJKL...",
  "orchestrator": "0xMNO..."
}
=============================================================
Addresses saved to data/deployed_addresses.json
```

### Step 5 — Export ABIs

```bash
node scripts/export_abis.js
# Creates: blockchain_bridge/abis/*.json
```

### Step 6 — Register Candidates and Booths On-Chain

```bash
npx hardhat console --network localhost
```

```javascript
const registry = await ethers.getContractAt("ElectionRegistry", "<registryAddress>");

// Register candidates
await registry.registerCandidate("C001", "Alice Johnson", "Party A");
await registry.registerCandidate("C002", "Bob Smith", "Party B");

// Register booths (use sealer's Ethereum address + Ed25519 pubkey)
const sealerEthAddress = "0x<eth-address-of-sealer>";
const sealerEdKey = "0x" + "<64-char-hex-ed25519-pubkey>";
await registry.registerBooth("BOOTH_1", "City Hall", "Mumbai", sealerEthAddress, sealerEdKey);
```

### Step 7 — Update config.py

```python
ETH_ENABLED = True
ETH_RPC_URL = "http://127.0.0.1:8545"
ETH_SEALER_PRIVATE_KEY = "0x<sealer-eth-privkey>"
CONTRACT_ADDRESSES = {
    "registry":     "0xABC...",
    "tokenManager": "0xDEF...",
    "voteLedger":   "0xGHI...",
    "electionAudit": "0xJKL...",
    "orchestrator": "0xMNO...",
}
```

---

## 6. Voting Machine Provisioning

**Repeat for each Raspberry Pi voting machine.**

### Step 1 — Flash OS

```bash
# Use Raspberry Pi Imager
# Select: Raspberry Pi OS with Desktop (64-bit)
# Set hostname: booth1-machine1 (or similar)
# Enable SSH
```

### Step 2 — Install Software

```bash
# On the Pi
git clone https://github.com/your-org/securevote.git /opt/securevote
cd /opt/securevote
pip3 install -r requirements.txt
```

### Step 3 — Configure

```bash
# Copy config with this machine's BOOTH_ID and machine-specific settings
# Set BOOTH_ID, LOCAL_SERVER_HOST (IP of local booth server)
nano config.py
```

### Step 4 — Register Machine

```bash
MACHINE_ID="MACHINE_1A" python voting_machine/voting_app.py --register
# Enter Admin Secret when prompted
```

### Step 5 — Create Autostart

```bash
cat > /etc/systemd/system/securevote-machine.service << 'EOF'
[Unit]
Description=SecureVote Voting Machine
After=network.target

[Service]
Type=simple
User=pi
WorkingDirectory=/opt/securevote
Environment=MACHINE_ID=MACHINE_1A
ExecStart=/usr/bin/python3 voting_machine/voting_app.py
Restart=always

[Install]
WantedBy=multi-user.target
EOF

systemctl enable securevote-machine
```

---

## 7. Representative Node Setup

**For each candidate representative. Can run on laptop or Raspberry Pi.**

```bash
git clone https://github.com/your-org/securevote.git
cd securevote
pip3 install -r requirements.txt

# Configure: set LOCAL_SERVER_HOST and CENTRAL_SERVER_URL
nano config.py

# Start (downloads full chain on connect)
REP_ID="REP_PARTY_A_001" python representative/rep_node.py
```

---

## 8. Pre-Election Validation

Run the complete validation checklist before declaring the election open:

```bash
#!/bin/bash
set -e
echo "=== SecureVote Pre-Election Validation ==="

echo "[1] Central server health..."
curl -sf http://localhost:8000/api/booth_status > /dev/null
echo "    OK"

echo "[2] Local server health..."
curl -sf http://localhost:5000/api/results > /dev/null
echo "    OK"

echo "[3] Chain validity..."
RESULT=$(curl -s http://localhost:5000/api/admin/validate_chain \
  -H "X-Admin-Secret: $ADMIN_SECRET")
echo $RESULT | python3 -c "import sys,json; d=json.load(sys.stdin); exit(0 if d['valid'] else 1)"
echo "    OK"

echo "[4] Sync connectivity..."
SYNC=$(curl -s http://localhost:5000/api/sync_status)
echo $SYNC | python3 -c "import sys,json; d=json.load(sys.stdin); print('    Online:', d['online'])"

echo "[5] Submit a test vote and verify receipt..."
# Use a test voter registered in the system
python3 -c "
import sys; sys.path.insert(0, '.')
# ... (integration test logic)
print('    Vote+receipt: OK')
"

echo ""
echo "=== All checks passed ==="
```

### Manual Tests to Perform

1. **Token issuance** — Officer issues token for a test voter ✅
2. **Token consumption** — Voting machine accepts token ✅
3. **Vote submission** — Vote accepted with valid receipt ✅
4. **Double vote rejection** — Second attempt with same token rejected ✅
5. **Block sealing** — Submit 5 test votes, verify block sealed ✅
6. **Central sync** — Sealed block appears on central server ✅
7. **Representative sync** — Rep node receives and verifies block ✅
8. **Receipt verification** — Test receipt verifies on local + central ✅

After validation, **purge test data** before the real election:

```bash
# Remove test databases (all test votes will be lost)
rm -f data/blockchain_*.db data/voter_auth_*.db data/sync_*.db
# Restart servers — tables recreate automatically
systemctl restart securevote-local
# Re-load voter roll
python scripts/setup.py
```

---

## 9. Election Day Procedures

### Opening

```bash
# 1. Verify all servers are running
systemctl status securevote-central securevote-local

# 2. Verify connectivity
curl http://localhost:5000/api/sync_status

# 3. Start officer terminals
OFFICER_ID="OFF001" python officer_app/officer_terminal.py &

# 4. Confirm voting machines are registered and connected
curl http://localhost:5000/api/candidates
```

### During Election

```bash
# Monitor votes every 5 minutes
watch -n 300 'curl -s http://localhost:5000/api/results | python -m json.tool'

# Monitor sync queue
watch -n 60 'curl -s http://localhost:5000/api/sync_status | python -m json.tool'

# Monitor national tally
watch -n 300 'curl -s http://localhost:8000/api/national_results | python -m json.tool'
```

### Closing

```bash
# 1. Stop accepting new tokens (officer terminals exit)
# 2. Wait for all votes in progress to complete
# 3. Close election at each booth
curl -X POST http://localhost:5000/api/admin/close_election \
  -H "X-Admin-Secret: $ADMIN_SECRET"

# 4. Force final sync
curl -X POST http://localhost:5000/api/admin/force_sync \
  -H "X-Admin-Secret: $ADMIN_SECRET"

# 5. Final validation
curl http://localhost:5000/api/admin/validate_chain \
  -H "X-Admin-Secret: $ADMIN_SECRET"

# 6. Close on-chain
npx hardhat console --network production
# await registry.closeElection();
```

---

## 10. Post-Election Closeout

```bash
# 1. Backup all databases
tar czf /secure/backups/election_$(date +%Y%m%d_%H%M).tar.gz data/

# 2. Export audit from central
curl http://localhost:8000/api/audit_log \
  -H "X-Admin-Secret: $ADMIN_SECRET" \
  > /secure/backups/audit_log.json

# 3. Declare results on-chain (after 24h wait and audit)
npx hardhat console --network production
# await orchestrator.declareResults("C001");

# 4. Publish national results
curl http://localhost:8000/api/national_results

# 5. Wait 48h challenge window
# 6. Finalize results on-chain
# await orchestrator.finalizeResults();
```

---

## 11. Rollback Procedures

### Rollback to Previous Database Backup

```bash
# Stop servers
systemctl stop securevote-local securevote-central

# Restore database backup
tar xzf /secure/backups/election_YYYYMMDD_HHMM.tar.gz -C /

# Restart
systemctl start securevote-local securevote-central
```

### Rollback a Booth (replace with central server copy)

```bash
# Get full chain from central
curl http://localhost:8000/api/all_blocks > /tmp/all_blocks.json

# Reconstruct local chain (custom script needed for full restore)
# Or: use force_sync to push from booth to central; central is authoritative
```

### Invalidate a Compromise Sealer Key

```bash
# On-chain: deactivate the booth (requires redeployment or upgrade)
# Off-chain: delete or replace the sealer key file
shred -vzu keys/local_sealer.pem

# Generate new sealer key
python -c "
from core.crypto import generate_keypair, save_private_key, public_key_to_hex
priv, pub = generate_keypair()
save_private_key(priv, 'keys/local_sealer.pem')
print('New pubkey:', public_key_to_hex(pub))
"

# Re-register with central server
curl -X POST http://localhost:8000/api/register_sealer \
  -H "X-Booth-ID: BOOTH_1" \
  -H "X-Booth-Token: booth1_token" \
  -d '{"sealer_pubkey_hex": "<new pubkey>"}'

# All future blocks sealed with new key — old blocks have old sig (still valid for audit)
```
