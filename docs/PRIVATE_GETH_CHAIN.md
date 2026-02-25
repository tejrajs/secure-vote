# SecureVote — Private Geth Chain Setup

**For: Election Commission infrastructure engineers deploying SecureVote on a production-grade private Ethereum (Geth) node**

> **When to use this guide:** The default development environment uses Hardhat's built-in node (`npx hardhat node`). Use this guide when you need a persistent, production-quality private chain — for staging, pre-election testing, or live election infrastructure.

---

## Table of Contents

1. [Overview](#1-overview)
2. [Prerequisites](#2-prerequisites)
3. [Install Go Ethereum (Geth)](#3-install-go-ethereum-geth)
4. [Create Sealer & Funded Accounts](#4-create-sealer--funded-accounts)
5. [Write the Genesis Block](#5-write-the-genesis-block)
6. [Initialize the Chain](#6-initialize-the-chain)
7. [Start the Geth Node](#7-start-the-geth-node)
8. [Verify the Node](#8-verify-the-node)
9. [Deploy SecureVote Contracts](#9-deploy-securevote-contracts)
10. [Connect SecureVote to Geth](#10-connect-securevote-to-geth)
11. [Multi-Node / Validator Setup](#11-multi-node--validator-setup)
12. [Production Hardening](#12-production-hardening)
13. [Systemd Service Files](#13-systemd-service-files)
14. [Monitoring & Maintenance](#14-monitoring--maintenance)
15. [Troubleshooting](#15-troubleshooting)
16. [Chain Reset Procedure](#16-chain-reset-procedure)

---

## 1. Overview

### Why a Private Geth Chain

SecureVote's on-chain layer (five Solidity contracts) requires a JSON-RPC endpoint. Two options exist:

| Option | When to Use |
|--------|-------------|
| Hardhat node (`npx hardhat node`) | Development and unit testing only — state is lost on restart |
| Private Geth (Clique PoA) | Staging, pre-election dry-run, and live election — persistent state, multi-node capable |

### Consensus: Clique Proof-of-Authority

Elections are a permissioned, time-bounded process. Clique PoA is the correct choice because:

- No mining — instant, deterministic block times (5 s recommended)
- Only whitelisted sealer accounts can produce blocks
- No token economics, no external validators, fully self-contained
- Compatible with all standard Ethereum tooling (Web3.py, Hardhat, ethers.js)

### Network Topology

```
┌─────────────────────────────────────────────────────────┐
│                  Private Ethereum Network                │
│                                                         │
│  ┌──────────────┐    ┌──────────────┐                   │
│  │  Geth Node 1 │◄──►│  Geth Node 2 │  (optional)      │
│  │  (sealer)    │    │  (sealer)    │                   │
│  └──────┬───────┘    └──────────────┘                   │
│         │ JSON-RPC (:8545)                              │
└─────────┼───────────────────────────────────────────────┘
          │
          ├── Central Server (blockchain_bridge/web3_bridge.py)
          ├── Hardhat (contract deployment)
          └── Representative Node (read-only)
```

---

## 2. Prerequisites

### Required Software

| Software | Minimum | Check |
|----------|---------|-------|
| Ubuntu | 20.04 LTS | `lsb_release -r` |
| Go Ethereum (geth) | 1.13+ | `geth version` |
| Node.js | 18+ | `node --version` |
| Python | 3.11+ | `python3 --version` |
| jq | any | `jq --version` |

### Network Ports

| Port | Protocol | Purpose |
|------|----------|---------|
| 8545 | TCP | HTTP JSON-RPC (SecureVote bridge, Hardhat deploy) |
| 8546 | TCP | WebSocket JSON-RPC (optional, for subscriptions) |
| 30303 | TCP+UDP | P2P discovery (multi-node only) |

### Directory Layout

All Geth data lives in a dedicated directory. Throughout this guide the path is `/opt/geth-election`. Adjust to suit your environment.

```
/opt/geth-election/
├── genesis.json          # Chain genesis specification
├── keystore/             # Encrypted account keys (created by geth)
├── chaindata/            # Block database (created by geth init)
├── geth.log              # Node log file
├── password.txt          # Sealer account password (mode 600)
└── node.key              # Static node P2P key (optional, multi-node)
```

---

## 3. Install Go Ethereum (Geth)

### Ubuntu / Debian (Recommended)

```bash
# Add the Ethereum PPA
sudo add-apt-repository -y ppa:ethereum/ethereum
sudo apt update

# Install geth
sudo apt install -y geth

# Verify
geth version
# Output: Geth/v1.13.x-stable-...
```

### Manual Binary Install (any Linux)

```bash
# Download latest stable release (check https://geth.ethereum.org/downloads)
GETH_VERSION="1.14.12"
wget https://gethstore.blob.core.windows.net/builds/geth-linux-amd64-${GETH_VERSION}-stable.tar.gz

tar -xzf geth-linux-amd64-${GETH_VERSION}-stable.tar.gz
sudo mv geth-linux-amd64-${GETH_VERSION}-stable/geth /usr/local/bin/geth
sudo chmod +x /usr/local/bin/geth

geth version
```

### macOS (Development Only)

```bash
brew tap ethereum/ethereum
brew install ethereum
geth version
```

---

## 4. Create Sealer & Funded Accounts

A sealer account signs every block it produces. A funded account holds ETH to pay for contract deployment and transactions.

### Step 1 — Create the Working Directory

```bash
sudo mkdir -p /opt/geth-election
sudo chown $USER:$USER /opt/geth-election
cd /opt/geth-election
```

### Step 2 — Create a Strong Password File

```bash
# Generate a random 32-byte password (store this securely!)
python3 -c "import secrets; print(secrets.token_hex(32))" > /opt/geth-election/password.txt
chmod 600 /opt/geth-election/password.txt

cat /opt/geth-election/password.txt   # Note this value — you need it later
```

### Step 3 — Create the Sealer Account

```bash
geth account new \
  --datadir /opt/geth-election \
  --password /opt/geth-election/password.txt

# Output (example):
#   Your new key was generated
#   Public address of the key: 0xABCD...1234
#   Path of the secret key file: /opt/geth-election/keystore/UTC--...

# Save the address — it becomes the initial Clique signer
SEALER_ADDRESS="0xABCD...1234"   # Replace with actual output
echo "Sealer: $SEALER_ADDRESS"
```

### Step 4 — Create a Deployer / Funded Account

This account receives pre-mined ETH in the genesis block and is used to deploy contracts.

```bash
geth account new \
  --datadir /opt/geth-election \
  --password /opt/geth-election/password.txt

# Output:
#   Public address of the key: 0xDEAD...BEEF
DEPLOYER_ADDRESS="0xDEAD...BEEF"   # Replace with actual output
echo "Deployer: $DEPLOYER_ADDRESS"
```

### Step 5 — Verify Accounts

```bash
geth account list --datadir /opt/geth-election
# Expected:
#   Account #0: {abcd...1234} keystore://...
#   Account #1: {dead...beef} keystore://...
```

> **Security:** The keystore files inside `/opt/geth-election/keystore/` are password-protected. Never commit them or the `password.txt` to version control.

---

## 5. Write the Genesis Block

The genesis block defines the chain's identity, consensus rules, and initial state. Create it at `/opt/geth-election/genesis.json`.

```bash
cat > /opt/geth-election/genesis.json << 'GENESIS'
{
  "config": {
    "chainId": 17234,
    "homesteadBlock": 0,
    "eip150Block": 0,
    "eip155Block": 0,
    "eip158Block": 0,
    "byzantiumBlock": 0,
    "constantinopleBlock": 0,
    "petersburgBlock": 0,
    "istanbulBlock": 0,
    "berlinBlock": 0,
    "londonBlock": 0,
    "clique": {
      "period": 5,
      "epoch": 30000
    }
  },
  "difficulty": "1",
  "gasLimit": "30000000",
  "extradata": "0x0000000000000000000000000000000000000000000000000000000000000000SEALER_ADDRESS_HERE0000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000",
  "alloc": {
    "DEPLOYER_ADDRESS_HERE": {
      "balance": "1000000000000000000000000"
    },
    "SEALER_ADDRESS_HERE": {
      "balance": "100000000000000000000"
    }
  }
}
GENESIS
```

### Populate the Genesis File

The `extradata` field encodes the initial list of Clique signers. It must be formatted precisely: 32 bytes of zeros + 20-byte signer address (no `0x`) + 65 bytes of zeros.

```bash
# Remove 0x prefix and lowercase the sealer address
SEALER_CLEAN=$(echo $SEALER_ADDRESS | tr '[:upper:]' '[:lower:]' | sed 's/^0x//')
DEPLOYER_CLEAN=$(echo $DEPLOYER_ADDRESS | tr '[:upper:]' '[:lower:]' | sed 's/^0x//')

# Build the extradata value
EXTRADATA="0x$(printf '0%.0s' {1..64})${SEALER_CLEAN}$(printf '0%.0s' {1..130})"

# Write the final genesis.json
cat > /opt/geth-election/genesis.json << EOF
{
  "config": {
    "chainId": 17234,
    "homesteadBlock": 0,
    "eip150Block": 0,
    "eip155Block": 0,
    "eip158Block": 0,
    "byzantiumBlock": 0,
    "constantinopleBlock": 0,
    "petersburgBlock": 0,
    "istanbulBlock": 0,
    "berlinBlock": 0,
    "londonBlock": 0,
    "clique": {
      "period": 5,
      "epoch": 30000
    }
  },
  "difficulty": "1",
  "gasLimit": "30000000",
  "extradata": "${EXTRADATA}",
  "alloc": {
    "${DEPLOYER_CLEAN}": {
      "balance": "1000000000000000000000000"
    },
    "${SEALER_CLEAN}": {
      "balance": "100000000000000000000"
    }
  }
}
EOF

echo "Genesis written. Verify extradata length:"
python3 -c "
import json
with open('/opt/geth-election/genesis.json') as f:
    g = json.load(f)
ed = g['extradata']
print(f'extradata length (hex chars): {len(ed) - 2}')
# Must be 64 + 40 + 130 = 234 hex chars (= 117 bytes)
assert len(ed) - 2 == 234, 'ERROR: extradata length is wrong'
print('extradata OK')
"
```

### Genesis Parameters Explained

| Field | Value | Purpose |
|-------|-------|---------|
| `chainId` | 17234 | Unique network ID — prevents replay attacks across chains |
| `clique.period` | 5 | Block time in seconds |
| `clique.epoch` | 30000 | Blocks between voting checkpoints |
| `gasLimit` | 30000000 | Max gas per block (30M matches Ethereum mainnet post-merge) |
| `difficulty` | 1 | Minimal — PoA ignores difficulty |
| `extradata` | encoded | Initial sealer list (32B padding + signer addresses + 65B sig padding) |
| `alloc` | deployer+sealer | Pre-funded accounts — no mining required |

> **Chain ID 17234** is used throughout this guide. Pick any unused ID for your deployment. Do not use 1 (mainnet), 5, 11155111 (Sepolia), or 31337 (Hardhat default).

---

## 6. Initialize the Chain

```bash
geth init \
  --datadir /opt/geth-election \
  /opt/geth-election/genesis.json

# Expected output:
#   INFO [...] Maximum peer count                ETH=50 LES=0 total=50
#   INFO [...] Allocated cache and file handles  ...
#   INFO [...] Writing custom genesis block
#   INFO [...] Persisted trie from memory database ...
#   INFO [...] Successfully wrote genesis state
```

Verify the chain was initialized:

```bash
ls /opt/geth-election/geth/chaindata/
# Should contain: 000002.ldb, CURRENT, LOCK, LOG, MANIFEST-...
```

---

## 7. Start the Geth Node

### Development Mode (Interactive)

Run this in a dedicated terminal to see live log output:

```bash
geth \
  --datadir /opt/geth-election \
  --networkid 17234 \
  --http \
  --http.addr "127.0.0.1" \
  --http.port 8545 \
  --http.api "eth,net,web3,personal,miner,clique,txpool,debug" \
  --http.corsdomain "*" \
  --ws \
  --ws.addr "127.0.0.1" \
  --ws.port 8546 \
  --ws.api "eth,net,web3,clique" \
  --mine \
  --miner.etherbase "$SEALER_ADDRESS" \
  --unlock "$SEALER_ADDRESS" \
  --password /opt/geth-election/password.txt \
  --allow-insecure-unlock \
  --nodiscover \
  --maxpeers 0 \
  --verbosity 3 \
  2>&1 | tee /opt/geth-election/geth.log
```

### Production Mode (Background)

```bash
nohup geth \
  --datadir /opt/geth-election \
  --networkid 17234 \
  --http \
  --http.addr "127.0.0.1" \
  --http.port 8545 \
  --http.api "eth,net,web3,personal,miner,clique,txpool" \
  --ws \
  --ws.addr "127.0.0.1" \
  --ws.port 8546 \
  --ws.api "eth,net,web3,clique" \
  --mine \
  --miner.etherbase "$SEALER_ADDRESS" \
  --unlock "$SEALER_ADDRESS" \
  --password /opt/geth-election/password.txt \
  --allow-insecure-unlock \
  --nodiscover \
  --maxpeers 0 \
  --verbosity 2 \
  >> /opt/geth-election/geth.log 2>&1 &

echo "Geth PID: $!"
echo $! > /opt/geth-election/geth.pid
```

### Flag Reference

| Flag | Value | Purpose |
|------|-------|---------|
| `--datadir` | `/opt/geth-election` | Chain data directory |
| `--networkid` | `17234` | Must match `chainId` in genesis.json |
| `--http.addr` | `127.0.0.1` | Bind RPC only to loopback (use a reverse proxy for external access) |
| `--http.api` | `eth,net,web3,...` | Enabled RPC namespaces |
| `--mine` | — | Enable block sealing |
| `--miner.etherbase` | sealer address | Coinbase for block rewards |
| `--unlock` | sealer address | Unlock account for signing |
| `--password` | path | Password file (avoids interactive prompt) |
| `--allow-insecure-unlock` | — | Required when `--http` is enabled alongside `--unlock` |
| `--nodiscover` | — | Disable P2P discovery (single-node setup) |
| `--maxpeers 0` | — | No external peers (single-node setup) |

> **Security note:** `--allow-insecure-unlock` is acceptable because we bind to `127.0.0.1` only. Never expose port 8545 directly to the internet.

---

## 8. Verify the Node

### Check Block Production

```bash
# Watch the log for sealing messages
tail -f /opt/geth-election/geth.log | grep -E "Sealed|mined|block"

# Expected every ~5 seconds:
#   INFO [...] Successfully sealed new block  number=1 sealhash=... hash=...
#   INFO [...] mined potential block           number=1 hash=...
```

### JSON-RPC Health Check

```bash
# Get current block number
curl -s -X POST http://127.0.0.1:8545 \
  -H "Content-Type: application/json" \
  -d '{"jsonrpc":"2.0","method":"eth_blockNumber","params":[],"id":1}' \
  | jq -r '.result' \
  | xargs printf "Block number: %d\n"

# Check chain ID
curl -s -X POST http://127.0.0.1:8545 \
  -H "Content-Type: application/json" \
  -d '{"jsonrpc":"2.0","method":"eth_chainId","params":[],"id":1}' \
  | jq -r '.result' \
  | xargs printf "Chain ID: %d\n"

# Check deployer balance
curl -s -X POST http://127.0.0.1:8545 \
  -H "Content-Type: application/json" \
  -d "{\"jsonrpc\":\"2.0\",\"method\":\"eth_getBalance\",\"params\":[\"$DEPLOYER_ADDRESS\",\"latest\"],\"id\":1}" \
  | jq -r '.result' \
  | python3 -c "import sys; v=int(sys.stdin.read().strip(),16); print(f'Deployer balance: {v/1e18:.2f} ETH')"
```

### Interactive Console (Optional)

```bash
geth attach http://127.0.0.1:8545

# Inside the console:
> eth.blockNumber
> eth.getBalance(eth.accounts[0])
> clique.getSigners()
> exit
```

---

## 9. Deploy SecureVote Contracts

### Step 1 — Add the Geth Network to Hardhat

Edit `hardhat.config.js` in the SecureVote project root:

```javascript
require("@nomicfoundation/hardhat-toolbox");

/** @type import('hardhat/config').HardhatUserConfig */
module.exports = {
  solidity: {
    version: "0.8.20",
    settings: {
      optimizer: { enabled: true, runs: 200 },
    },
  },
  networks: {
    hardhat: {
      chainId: 31337,
    },
    localhost: {
      url: "http://127.0.0.1:8545",
      chainId: 31337,
    },
    // ── Private Geth Chain ──────────────────────────────────────────────
    geth_election: {
      url: "http://127.0.0.1:8545",
      chainId: 17234,
      // Use the deployer account's private key
      // Export with: geth account export --datadir /opt/geth-election <address>
      accounts: [process.env.DEPLOYER_PRIVATE_KEY || ""],
      gas: "auto",
      gasPrice: "auto",
      timeout: 60000,
    },
  },
  paths: {
    sources: "./contracts",
    tests: "./test",
    cache: "./cache",
    artifacts: "./artifacts",
  },
  mocha: { timeout: 60000 },
};
```

### Step 2 — Export the Deployer Private Key

```bash
cd /opt/geth-election

# Start the Geth console
geth attach http://127.0.0.1:8545 --exec \
  "web3.eth.accounts.wallet.load('$(cat /opt/geth-election/password.txt)')"

# Or use the JavaScript console to export the key:
geth --datadir /opt/geth-election account export \
  --password /opt/geth-election/password.txt \
  $DEPLOYER_ADDRESS 2>/dev/null

# ── Alternative: use the keystore directly ──────────────────────────────
# Install eth-keystore utility
pip install eth-account

python3 << 'EOF'
import json
import glob
from eth_account import Account

# Find the deployer keystore file
keystore_dir = "/opt/geth-election/keystore"
# List files and pick the deployer's (second account created = higher timestamp)
files = sorted(glob.glob(f"{keystore_dir}/UTC--*"))
print("Keystore files:")
for i, f in enumerate(files):
    with open(f) as kf:
        ks = json.load(kf)
    print(f"  [{i}] {f}  =>  address: 0x{ks['address']}")

# Decrypt the deployer keystore (adjust index if needed)
deployer_idx = 1  # 0=sealer, 1=deployer
with open(files[deployer_idx]) as kf:
    keystore = json.load(kf)

with open("/opt/geth-election/password.txt") as pf:
    password = pf.read().strip()

account = Account.from_key(Account.decrypt(keystore, password))
print(f"\nDeployer address : {account.address}")
print(f"Deployer privkey : {account.key.hex()}")
print("\nAdd to .env:")
print(f"DEPLOYER_PRIVATE_KEY={account.key.hex()}")
EOF
```

### Step 3 — Set Environment and Deploy

```bash
cd /var/www/python/blockchain-votting  # SecureVote project root

# Set the deployer private key (from Step 2 output)
export DEPLOYER_PRIVATE_KEY="0xYOUR_PRIVATE_KEY_HERE"

# Deploy contracts to the private Geth chain
npx hardhat run scripts/deploy.js --network geth_election

# Expected output:
#   Deploying contracts with account: 0xDEAD...BEEF
#   ElectionRegistry deployed to:     0x...
#   VoterTokenManager deployed to:    0x...
#   VoteLedger deployed to:           0x...
#   ElectionAudit deployed to:        0x...
#   ElectionOrchestrator deployed to: 0x...
```

### Step 4 — Verify On-Chain Deployment

```bash
# Check that contract code exists at deployed address
REGISTRY_ADDR="0x..."   # Paste your deployed address

curl -s -X POST http://127.0.0.1:8545 \
  -H "Content-Type: application/json" \
  -d "{\"jsonrpc\":\"2.0\",\"method\":\"eth_getCode\",\"params\":[\"$REGISTRY_ADDR\",\"latest\"],\"id\":1}" \
  | jq -r '.result | length' \
  | xargs printf "Contract bytecode length (hex chars): %d\n"
# Should be > 2 (0x = empty, anything longer = deployed)
```

---

## 10. Connect SecureVote to Geth

### Update `config.py`

Edit `/var/www/python/blockchain-votting/config.py`:

```python
# =============================================================================
# BLOCKCHAIN — Private Geth Chain
# =============================================================================
ETH_RPC_URL = "http://127.0.0.1:8545"   # Geth HTTP RPC endpoint
ETH_ENABLED = True                        # Enable on-chain submission

# Sealer private key (the sealer account that signs SecureVote blocks)
# This is NOT the Geth sealer — it is the Ed25519/ETH key used by
# blockchain_bridge/web3_bridge.py to submit transactions.
# Use the deployer account's private key (or a dedicated submitter account).
ETH_SEALER_PRIVATE_KEY = "0xYOUR_DEPLOYER_PRIVATE_KEY"

CONTRACT_ADDRESSES = {
    "registry":     "0x...",   # ElectionRegistry
    "tokenManager": "0x...",   # VoterTokenManager
    "voteLedger":   "0x...",   # VoteLedger
    "electionAudit":"0x...",   # ElectionAudit
    "orchestrator": "0x...",   # ElectionOrchestrator
}
```

### Verify the Bridge Connects

```bash
cd /var/www/python/blockchain-votting
source venv/bin/activate

python3 << 'EOF'
from web3 import Web3
import config

w3 = Web3(Web3.HTTPProvider(config.ETH_RPC_URL))
print(f"Connected    : {w3.is_connected()}")
print(f"Chain ID     : {w3.eth.chain_id}")
print(f"Block number : {w3.eth.block_number}")

if config.ETH_ENABLED and config.CONTRACT_ADDRESSES.get("registry"):
    code = w3.eth.get_code(
        Web3.to_checksum_address(config.CONTRACT_ADDRESSES["registry"])
    )
    print(f"Registry code: {len(code)} bytes  ({'OK' if len(code) > 2 else 'NOT DEPLOYED'})")
EOF
```

Expected output:
```
Connected    : True
Chain ID     : 17234
Block number : 142
Registry code: 3847 bytes  (OK)
```

---

## 11. Multi-Node / Validator Setup

For fault tolerance, run two or more sealer nodes. Clique requires a majority of sealers to be online (`⌊N/2⌋ + 1`).

### Node 2 Setup

On the second server:

```bash
# Install geth (same as Section 3)
sudo apt install -y geth

# Create data directory
sudo mkdir -p /opt/geth-election-node2
sudo chown $USER:$USER /opt/geth-election-node2

# Create a second sealer account
geth account new \
  --datadir /opt/geth-election-node2 \
  --password /path/to/node2-password.txt

# Note the address: 0xNODE2_SEALER_ADDRESS
```

### Vote in Node 2 as a Signer

Before node 2 can seal blocks, the existing signer set must vote it in. From node 1's console:

```bash
geth attach http://127.0.0.1:8545

# Propose node 2 sealer (true = add)
> clique.propose("0xNODE2_SEALER_ADDRESS", true)

# After enough votes (majority), check the signer list
> clique.getSigners()
# ["0xNODE1_SEALER", "0xNODE2_SEALER"]

> exit
```

### Generate a Static Node Key for Node 1

```bash
# On node 1 — get the enode URL
geth attach http://127.0.0.1:8545 --exec "admin.nodeInfo.enode"
# Output: "enode://PUBKEY@127.0.0.1:30303"
```

### Configure Node 2 to Connect to Node 1

```bash
# Create static-nodes.json for node 2
mkdir -p /opt/geth-election-node2/geth
cat > /opt/geth-election-node2/geth/static-nodes.json << EOF
[
  "enode://NODE1_PUBKEY@NODE1_IP:30303"
]
EOF

# Initialize node 2 with the same genesis
geth init \
  --datadir /opt/geth-election-node2 \
  /path/to/genesis.json   # Same genesis.json as node 1

# Start node 2
geth \
  --datadir /opt/geth-election-node2 \
  --networkid 17234 \
  --port 30304 \
  --http \
  --http.addr "127.0.0.1" \
  --http.port 8547 \
  --http.api "eth,net,web3,clique" \
  --mine \
  --miner.etherbase "0xNODE2_SEALER_ADDRESS" \
  --unlock "0xNODE2_SEALER_ADDRESS" \
  --password /path/to/node2-password.txt \
  --allow-insecure-unlock \
  --verbosity 2 \
  >> /opt/geth-election-node2/geth.log 2>&1 &
```

### Verify Peer Connection

```bash
# On node 1:
geth attach http://127.0.0.1:8545 --exec "net.peerCount"
# Should return: 1

geth attach http://127.0.0.1:8545 --exec "admin.peers"
# Shows node 2's enode info
```

---

## 12. Production Hardening

### Bind to Loopback, Use a Reverse Proxy for External Access

Never expose Geth's RPC port directly. Use nginx as a reverse proxy with authentication:

```bash
sudo apt install -y nginx apache2-utils

# Create a basic auth user for the RPC endpoint
sudo htpasswd -c /etc/nginx/.rpc-users securevote

# Nginx config
sudo tee /etc/nginx/sites-available/geth-rpc << 'EOF'
server {
    listen 8545 ssl;
    ssl_certificate     /opt/securevote/certs/server.crt;
    ssl_certificate_key /opt/securevote/certs/server.key;

    location / {
        proxy_pass http://127.0.0.1:8545;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
        auth_basic "SecureVote RPC";
        auth_basic_user_file /etc/nginx/.rpc-users;
    }
}
EOF

sudo ln -s /etc/nginx/sites-available/geth-rpc /etc/nginx/sites-enabled/
sudo nginx -t && sudo systemctl reload nginx
```

When using HTTPS basic auth, update `config.py`:

```python
ETH_RPC_URL = "https://securevote:PASSWORD@your-host:8545"
```

### Restrict RPC API Surface

In production, only expose the namespaces the bridge actually uses:

```bash
# Replace --http.api with the minimal required set
--http.api "eth,net,web3"
# Remove: personal, miner, clique, debug (not needed by SecureVote bridge)
```

### File Permissions

```bash
sudo chmod 600 /opt/geth-election/password.txt
sudo chmod 700 /opt/geth-election/keystore
sudo chmod 600 /opt/geth-election/keystore/*
sudo chown -R securevote:securevote /opt/geth-election
```

### Firewall

```bash
# Allow only the application server to reach Geth RPC
sudo ufw deny 8545        # Block public access
sudo ufw deny 8546

# If central server is on a different host, allow from its IP only
sudo ufw allow from 10.0.0.5 to any port 8545 proto tcp

# P2P only if running multi-node
sudo ufw allow 30303/tcp
sudo ufw allow 30303/udp
```

---

## 13. Systemd Service Files

### Geth Node Service

```bash
sudo tee /etc/systemd/system/geth-election.service << EOF
[Unit]
Description=SecureVote Private Geth Node
After=network.target
Wants=network-online.target

[Service]
Type=simple
User=securevote
Group=securevote
WorkingDirectory=/opt/geth-election

ExecStart=/usr/bin/geth \\
  --datadir /opt/geth-election \\
  --networkid 17234 \\
  --http \\
  --http.addr 127.0.0.1 \\
  --http.port 8545 \\
  --http.api eth,net,web3,clique \\
  --ws \\
  --ws.addr 127.0.0.1 \\
  --ws.port 8546 \\
  --ws.api eth,net,web3 \\
  --mine \\
  --miner.etherbase ${SEALER_ADDRESS} \\
  --unlock ${SEALER_ADDRESS} \\
  --password /opt/geth-election/password.txt \\
  --allow-insecure-unlock \\
  --nodiscover \\
  --maxpeers 0 \\
  --verbosity 2

Restart=always
RestartSec=10
StandardOutput=append:/opt/geth-election/geth.log
StandardError=append:/opt/geth-election/geth.log

# Resource limits
LimitNOFILE=65536
MemoryMax=4G

[Install]
WantedBy=multi-user.target
EOF

sudo systemctl daemon-reload
sudo systemctl enable geth-election
sudo systemctl start geth-election
sudo systemctl status geth-election
```

> **Note:** Replace `${SEALER_ADDRESS}` in the service file with the literal address string (e.g., `0xABCD...1234`) before running `systemctl daemon-reload`.

### Check Service Logs

```bash
# Live log stream
sudo journalctl -u geth-election -f

# Last 100 lines
sudo journalctl -u geth-election -n 100 --no-pager

# Or from the log file directly
tail -f /opt/geth-election/geth.log
```

---

## 14. Monitoring & Maintenance

### Block Health Monitor Script

Save as `/opt/geth-election/healthcheck.sh`:

```bash
#!/bin/bash
# Quick health check — returns exit code 0 if healthy, 1 if unhealthy

RPC="http://127.0.0.1:8545"
MAX_BLOCK_AGE=30   # Seconds — alert if latest block is older than this

get_block_number() {
    curl -s -X POST "$RPC" \
      -H "Content-Type: application/json" \
      -d '{"jsonrpc":"2.0","method":"eth_blockNumber","params":[],"id":1}' \
      | python3 -c "import sys,json; print(int(json.load(sys.stdin)['result'],16))"
}

get_block_timestamp() {
    local BLOCK_HEX=$(printf '0x%x' $1)
    curl -s -X POST "$RPC" \
      -H "Content-Type: application/json" \
      -d "{\"jsonrpc\":\"2.0\",\"method\":\"eth_getBlockByNumber\",\"params\":[\"$BLOCK_HEX\",false],\"id\":1}" \
      | python3 -c "import sys,json; print(int(json.load(sys.stdin)['result']['timestamp'],16))"
}

BLOCK=$(get_block_number)
if [ -z "$BLOCK" ]; then
    echo "CRITICAL: Geth RPC not responding"
    exit 1
fi

TIMESTAMP=$(get_block_timestamp $BLOCK)
NOW=$(date +%s)
AGE=$((NOW - TIMESTAMP))

if [ $AGE -gt $MAX_BLOCK_AGE ]; then
    echo "WARNING: Last block is ${AGE}s old (block #${BLOCK}). Node may have stopped sealing."
    exit 1
fi

echo "OK: Block #${BLOCK}, age ${AGE}s"
exit 0
```

```bash
chmod +x /opt/geth-election/healthcheck.sh

# Add to cron for periodic alerting
echo "*/5 * * * * /opt/geth-election/healthcheck.sh >> /var/log/geth-health.log 2>&1" | sudo crontab -
```

### Check Pending Transactions

```bash
# If transactions are piling up, the sealer may have stopped
curl -s -X POST http://127.0.0.1:8545 \
  -H "Content-Type: application/json" \
  -d '{"jsonrpc":"2.0","method":"txpool_status","params":[],"id":1}' \
  | jq '{pending: .result.pending, queued: .result.queued}'
```

### Chain Data Size

```bash
du -sh /opt/geth-election/geth/chaindata/
# Typical election duration: grows ~1-5 MB/hour depending on transaction volume
```

### Prune Old State (Post-Election)

```bash
# Stop the node first
sudo systemctl stop geth-election

# Offline state pruning (reclaims disk space)
geth snapshot prune-state --datadir /opt/geth-election

# Restart
sudo systemctl start geth-election
```

---

## 15. Troubleshooting

### Node Starts but No Blocks Are Produced

**Symptoms:** Block number stays at 0, no `Successfully sealed` log lines.

**Checks:**

```bash
# 1. Is the sealer account unlocked?
geth attach http://127.0.0.1:8545 --exec "eth.accounts"
geth attach http://127.0.0.1:8545 --exec "clique.getSigners()"

# 2. Does the sealer address in geth match the one in genesis extradata?
geth attach http://127.0.0.1:8545 --exec "clique.getSigners()[0] == eth.coinbase"
# Must return: true

# 3. Restart with higher verbosity
sudo systemctl stop geth-election
geth --datadir /opt/geth-election --networkid 17234 \
  --mine --miner.etherbase $SEALER_ADDRESS \
  --unlock $SEALER_ADDRESS --password /opt/geth-election/password.txt \
  --allow-insecure-unlock --nodiscover --verbosity 5 \
  2>&1 | grep -E "seal|clique|error|ERROR"
```

### `Error: account is locked` on RPC

```bash
# The node lost its unlock state (e.g., after restart without --unlock flag)
# Re-unlock via console (temporary):
geth attach http://127.0.0.1:8545 \
  --exec "personal.unlockAccount('$SEALER_ADDRESS', '$(cat /opt/geth-election/password.txt)', 0)"

# Permanent fix: ensure --unlock and --allow-insecure-unlock are in the start command
```

### Contract Deployment Fails: `invalid sender` or `chain ID mismatch`

```bash
# Verify hardhat.config.js chainId matches genesis.json
node -e "const c=require('./hardhat.config.js'); console.log('Hardhat chainId:', c.networks.geth_election.chainId)"
curl -s -X POST http://127.0.0.1:8545 \
  -H "Content-Type: application/json" \
  -d '{"jsonrpc":"2.0","method":"eth_chainId","params":[],"id":1}' \
  | python3 -c "import sys,json; print('Geth chainId:', int(json.load(sys.stdin)['result'],16))"
# Both must be 17234
```

### `insufficient funds` During Deployment

```bash
# Check deployer balance
python3 << 'EOF'
from web3 import Web3
w3 = Web3(Web3.HTTPProvider("http://127.0.0.1:8545"))
addr = "0xDEPLOYER_ADDRESS"
bal = w3.eth.get_balance(Web3.to_checksum_address(addr))
print(f"Balance: {w3.from_wei(bal, 'ether')} ETH")
EOF

# If 0, the genesis alloc address didn't match
# Verify: lowercase address in alloc must equal (no 0x) the account address
geth account list --datadir /opt/geth-election
```

### Web3.py `ConnectionRefusedError`

```bash
# Geth is not running or RPC is not bound correctly
sudo systemctl status geth-election
ss -tlnp | grep 8545

# If process is running but port not open:
# Check --http.addr — must be 0.0.0.0 if connecting from another host,
# or 127.0.0.1 if connecting locally
```

### `extradata` / Genesis Invalid Error on `geth init`

```bash
# Validate the extradata field length
python3 << 'EOF'
import json
with open("/opt/geth-election/genesis.json") as f:
    g = json.load(f)
ed = g["extradata"]
print(f"extradata: {ed}")
print(f"length (hex chars, excl. 0x): {len(ed)-2}")
# Correct: 234 hex chars = 117 bytes
# = 32 bytes zero padding
# + 20 bytes sealer address
# + 65 bytes signature padding
assert len(ed) - 2 == 234, f"WRONG: expected 234, got {len(ed)-2}"
print("OK")
EOF
```

### Geth Crashes Immediately After Startup

```bash
# Check for leftover lock file from previous run
ls /opt/geth-election/geth/LOCK

# If the node didn't shut down cleanly:
sudo systemctl stop geth-election
rm /opt/geth-election/geth/LOCK
sudo systemctl start geth-election
```

---

## 16. Chain Reset Procedure

Use this only when you need to start fresh (e.g., between election dry-runs).

> **Warning:** This permanently deletes all on-chain data. All deployed contracts, transactions, and blocks will be lost. Back up any important data first.

```bash
# 1. Stop the node
sudo systemctl stop geth-election

# 2. Remove chain data (preserve keystore and genesis)
rm -rf /opt/geth-election/geth/chaindata
rm -rf /opt/geth-election/geth/lightchaindata
rm -rf /opt/geth-election/geth/triecache
rm -rf /opt/geth-election/geth/ancient
rm -f  /opt/geth-election/geth/LOCK
rm -f  /opt/geth-election/geth/nodekey

# 3. Re-initialize from genesis
geth init \
  --datadir /opt/geth-election \
  /opt/geth-election/genesis.json

# 4. Restart
sudo systemctl start geth-election

# 5. Re-deploy contracts (the chain is now empty)
cd /var/www/python/blockchain-votting
export DEPLOYER_PRIVATE_KEY="0x..."
npx hardhat run scripts/deploy.js --network geth_election

# 6. Update CONTRACT_ADDRESSES in config.py with new addresses
```

---

## Summary: Quick-Start Checklist

```
[ ] Install geth (Section 3)
[ ] Create /opt/geth-election directory
[ ] Create password.txt (chmod 600)
[ ] geth account new (sealer)
[ ] geth account new (deployer)
[ ] Write genesis.json with correct extradata and alloc
[ ] geth init --datadir /opt/geth-election genesis.json
[ ] Start geth with --mine --unlock --allow-insecure-unlock
[ ] Verify: block number incrementing, deployer balance > 0
[ ] Add geth_election network to hardhat.config.js (chainId: 17234)
[ ] Export deployer private key → set DEPLOYER_PRIVATE_KEY
[ ] npx hardhat run scripts/deploy.js --network geth_election
[ ] Copy contract addresses to config.py
[ ] Set ETH_RPC_URL = "http://127.0.0.1:8545" in config.py
[ ] Set ETH_ENABLED = True in config.py
[ ] Run verification: python3 -c "from web3 import Web3; ..."
[ ] (Production) Install systemd service file
[ ] (Production) Set up nginx reverse proxy
[ ] (Production) Configure firewall rules
```

---

## Related Documentation

- [INSTALLATION.md](INSTALLATION.md) — Full Python, Node.js, and system setup
- [SMART_CONTRACT_REFERENCE.md](SMART_CONTRACT_REFERENCE.md) — Contract functions and deployment details
- [DEPLOYMENT_RUNBOOK.md](DEPLOYMENT_RUNBOOK.md) — End-to-end production election deployment
- [TROUBLESHOOTING.md](TROUBLESHOOTING.md) — General system diagnostics
- [SECURITY_MODEL.md](SECURITY_MODEL.md) — Threat model and cryptographic design
