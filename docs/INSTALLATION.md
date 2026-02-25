# SecureVote — Installation Guide

**For: Developers, system administrators, and booth technicians setting up SecureVote**

---

## Table of Contents

1. [Prerequisites](#1-prerequisites)
2. [Platform Support](#2-platform-support)
3. [Quick Install (Development)](#3-quick-install-development)
4. [Detailed Installation Steps](#4-detailed-installation-steps)
5. [Smart Contract Setup](#5-smart-contract-setup)
6. [Configuration](#6-configuration)
7. [Starting Services](#7-starting-services)
8. [Verification & Testing](#8-verification--testing)
9. [Production Installation](#9-production-installation)
10. [Hardware Setup (Raspberry Pi)](#10-hardware-setup-raspberry-pi)
11. [Troubleshooting Installation](#11-troubleshooting-installation)
12. [Uninstallation](#12-uninstallation)

---

## 1. Prerequisites

### Required Software

| Software | Minimum Version | Recommended | Check Command |
|----------|-----------------|-------------|---------------|
| Python | 3.11+ | 3.12+ | `python3 --version` |
| Node.js | 18.0+ | 20.0+ | `node --version` |
| npm | 9.0+ | 10.0+ | `npm --version` |
| Git | 2.30+ | Latest | `git --version` |
| OpenSSL | 1.1+ | 3.0+ | `openssl version` |
| SQLite3 | 3.35+ | Latest | `sqlite3 --version` |

### System Requirements

#### Development Machine

| Resource | Minimum | Recommended |
|----------|---------|-------------|
| CPU | 2 cores | 4+ cores |
| RAM | 4 GB | 8+ GB |
| Storage | 5 GB free | 20 GB free |
| OS | Ubuntu 20.04 / macOS 12 / Windows 10 | Ubuntu 22.04 / macOS 14 |

#### Production Server (Central)

| Resource | Minimum | Recommended |
|----------|---------|-------------|
| CPU | 4 cores | 8+ cores |
| RAM | 8 GB | 16+ GB |
| Storage | 100 GB SSD | 500 GB SSD |
| Network | 100 Mbps | 1 Gbps |
| OS | Ubuntu 22.04 LTS | Ubuntu 22.04 LTS |

---

## 2. Platform Support

| Platform | Development | Production | Notes |
|----------|-------------|------------|-------|
| Ubuntu 22.04 LTS | ✅ Full | ✅ Full | Recommended for all deployments |
| Ubuntu 20.04 LTS | ✅ Full | ✅ Full | Requires Python 3.11+ via PPA |
| Debian 12 | ✅ Full | ✅ Full | |
| macOS 12+ (Intel) | ✅ Full | ⚠️ Dev only | Hardware features unavailable |
| macOS 12+ (Apple Silicon) | ✅ Full | ⚠️ Dev only | Hardware features unavailable |
| Windows 10/11 + WSL2 | ✅ Full | ⚠️ Dev only | Use Ubuntu WSL |
| Raspberry Pi OS (64-bit) | ✅ Full | ✅ Full | Required for hardware features |
| Raspberry Pi OS (32-bit) | ⚠️ Limited | ⚠️ Limited | Some dependencies may fail |

---

## 3. Quick Install (Development)

For experienced developers who want to get started quickly:

```bash
# Clone repository
git clone <repository-url> securevote
cd securevote

# Python environment
python3 -m venv venv
source venv/bin/activate  # Windows: venv\Scripts\activate
pip install -r requirements.txt

# Node.js dependencies
npm install

# Generate certificates and keys
bash scripts/gen_certs.sh
python scripts/setup.py

# Compile smart contracts
npm run compile

# Run tests to verify installation
pytest test/
npm test

# Start development servers (each in separate terminal)
python central_server/central_node.py      # Terminal 1
python local_server/local_node.py          # Terminal 2
python voting_machine/voting_app.py        # Terminal 3
```

---

## 4. Detailed Installation Steps

### Step 1: Clone the Repository

```bash
git clone <repository-url> securevote
cd securevote
```

Or download and extract the release archive:

```bash
wget https://example.com/securevote-v1.0.0.tar.gz
tar -xzf securevote-v1.0.0.tar.gz
cd securevote
```

### Step 2: Install System Dependencies

#### Ubuntu / Debian

```bash
# Update package list
sudo apt update

# Install Python and build tools
sudo apt install -y python3 python3-pip python3-venv python3-dev

# Install Node.js (via NodeSource)
curl -fsSL https://deb.nodesource.com/setup_20.x | sudo -E bash -
sudo apt install -y nodejs

# Install OpenSSL and SQLite
sudo apt install -y openssl libssl-dev sqlite3 libsqlite3-dev

# Install build essentials (for native modules)
sudo apt install -y build-essential

# (Optional) Install GPIO libraries for Raspberry Pi
sudo apt install -y python3-rpi.gpio python3-spidev
```

#### macOS

```bash
# Install Homebrew (if not installed)
/bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"

# Install dependencies
brew install python@3.12 node openssl sqlite3

# Add Python to PATH (if needed)
echo 'export PATH="/opt/homebrew/opt/python@3.12/bin:$PATH"' >> ~/.zshrc
source ~/.zshrc
```

#### Windows (WSL2)

```powershell
# Install WSL2 with Ubuntu (run in PowerShell as Admin)
wsl --install -d Ubuntu-22.04

# After restart, open Ubuntu terminal and follow Ubuntu instructions above
```

### Step 3: Create Python Virtual Environment

```bash
# Create virtual environment
python3 -m venv venv

# Activate virtual environment
# Linux/macOS:
source venv/bin/activate

# Windows (PowerShell):
.\venv\Scripts\Activate.ps1

# Windows (CMD):
venv\Scripts\activate.bat

# Verify activation (should show venv path)
which python
```

### Step 4: Install Python Dependencies

```bash
# Upgrade pip
pip install --upgrade pip

# Install all dependencies
pip install -r requirements.txt

# Verify installation
python -c "import flask; import cryptography; import web3; print('Python dependencies OK')"
```

**Dependencies installed:**

| Package | Version | Purpose |
|---------|---------|---------|
| flask | 3.0.0 | Web framework |
| flask-socketio | 5.3.6 | WebSocket support |
| python-socketio | 5.10.0 | Socket.IO client |
| eventlet | 0.35.1 | Async networking |
| cryptography | 42.0.0 | Ed25519, encryption |
| requests | 2.31.0 | HTTP client |
| web3 | 6.15.0 | Ethereum integration |
| Pillow | 10.2.0 | Image processing |
| qrcode | 7.4.2 | QR code generation |
| pytest | 8.0.0 | Testing framework |
| pytest-mock | 3.12.0 | Mock fixtures |

### Step 5: Install Node.js Dependencies

```bash
# Install dependencies
npm install

# Verify installation
npx hardhat --version
```

**Dependencies installed:**

| Package | Version | Purpose |
|---------|---------|---------|
| hardhat | ^2.20.0 | Smart contract development |
| @nomicfoundation/hardhat-toolbox | ^4.0.0 | Testing, compilation |
| @openzeppelin/contracts | ^5.0.0 | Audited contract libraries |

### Step 6: Generate TLS Certificates

```bash
# Generate self-signed certificates for development
bash scripts/gen_certs.sh

# Verify certificates created
ls -la certs/
# Expected output:
#   server.crt
#   server.key
```

For production, obtain certificates from a trusted CA or use Let's Encrypt:

```bash
# Let's Encrypt (production only)
sudo apt install certbot
sudo certbot certonly --standalone -d your-domain.com

# Copy certificates
sudo cp /etc/letsencrypt/live/your-domain.com/fullchain.pem certs/server.crt
sudo cp /etc/letsencrypt/live/your-domain.com/privkey.pem certs/server.key
sudo chown $USER:$USER certs/*
```

### Step 7: Generate Cryptographic Keys

```bash
# Run setup script to generate Ed25519 keypairs
python scripts/setup.py

# Verify keys created
ls -la keys/
# Expected output:
#   local_sealer.pem
#   machine.pem
#   officer.pem
```

**Keys generated:**

| Key File | Purpose | Security Level |
|----------|---------|----------------|
| `local_sealer.pem` | Signs all blocks at this booth | Critical — protect access |
| `machine.pem` | Signs individual votes | High — per voting machine |
| `officer.pem` | Signs voter tokens | High — per poll officer |

---

## 5. Smart Contract Setup

> **Development vs. Production blockchain:** The steps below use Hardhat's built-in node, which is ephemeral (state is lost on restart). For a persistent private chain suitable for staging or live elections, follow the [Private Geth Chain Setup Guide](PRIVATE_GETH_CHAIN.md) instead, then return here for contract deployment.

### Step 1: Compile Contracts

```bash
# Compile all Solidity contracts
npm run compile

# Verify compilation
ls -la artifacts/contracts/
# Should show: ElectionRegistry.sol/, VoterTokenManager.sol/, etc.
```

### Step 2: Start Local Blockchain (Development)

```bash
# Start Hardhat local node (keep running in separate terminal)
npx hardhat node

# Output shows:
#   Started HTTP and WebSocket JSON-RPC server at http://127.0.0.1:8545/
#   Account #0: 0xf39F... (10000 ETH)
#   ...
```

### Step 3: Deploy Contracts

```bash
# Deploy to local Hardhat node
npx hardhat run scripts/deploy.js --network localhost

# Output shows deployed addresses:
#   ElectionRegistry deployed to: 0x5FbDB2315678afecb367f032d93F642f64180aa3
#   VoterTokenManager deployed to: 0xe7f1725E7734CE288F8367e1Bb143E90bb3F0512
#   VoteLedger deployed to: 0x9fE46736679d2D9a65F0992F2272dE9f3c7fa6e0
#   ElectionAudit deployed to: 0xCf7Ed3AccA5a467e9e704C703E8D87F634fB0Fc9
#   ElectionOrchestrator deployed to: 0xDc64a140Aa3E981100a9becA4E685f962f0cF6C9
```

### Step 4: Update Configuration

Copy the deployed addresses to `config.py`:

```python
CONTRACT_ADDRESSES = {
    "registry": "0x5FbDB2315678afecb367f032d93F642f64180aa3",
    "tokenManager": "0xe7f1725E7734CE288F8367e1Bb143E90bb3F0512",
    "voteLedger": "0x9fE46736679d2D9a65F0992F2272dE9f3c7fa6e0",
    "electionAudit": "0xCf7Ed3AccA5a467e9e704C703E8D87F634fB0Fc9",
    "orchestrator": "0xDc64a140Aa3E981100a9becA4E685f962f0cF6C9",
}
```

### Step 5: Export ABIs (Optional)

```bash
# Extract contract ABIs for external integration
node scripts/export_abis.js

# ABIs saved to data/abis/
```

---

## 6. Configuration

### Primary Configuration File

Edit `config.py` with your deployment-specific values:

```python
# =============================================================================
# IDENTITY
# =============================================================================
BOOTH_ID = "BOOTH_1"              # Unique identifier for this booth
BOOTH_TOKEN = "your_secure_token" # Auth token for central server

# =============================================================================
# NETWORK
# =============================================================================
LOCAL_SERVER_HOST = "0.0.0.0"     # Bind address (0.0.0.0 = all interfaces)
LOCAL_SERVER_PORT = 5000          # Local booth server port
CENTRAL_SERVER_URL = "http://central.example.com:8000"  # Central server URL
CENTRAL_PORT = 8000               # Central server port

# =============================================================================
# SECURITY (CHANGE ALL IN PRODUCTION!)
# =============================================================================
SECRET_KEY = "generate_with_secrets_token_hex_32"    # Flask session secret
ADMIN_SECRET = "generate_with_secrets_token_hex_32"  # Admin API auth
VOTE_SALT = "generate_with_secrets_token_hex_32"     # Voter ID hashing

# =============================================================================
# ELECTION DATA
# =============================================================================
CANDIDATES = {
    "C001": "Alice Johnson",
    "C002": "Bob Smith",
    "C003": "Carol Davis",
}

BOOTHS = {
    "BOOTH_1": {
        "token": "booth1_token",
        "name": "City Hall Booth",
        "location": "Mumbai",
    },
    "BOOTH_2": {
        "token": "booth2_token",
        "name": "Community Center",
        "location": "Delhi",
    },
}

# =============================================================================
# BLOCKCHAIN
# =============================================================================
VOTES_PER_BLOCK = 5               # Votes per block (adjust for throughput)
ETH_RPC_URL = "http://127.0.0.1:8545"  # Ethereum RPC endpoint
ETH_ENABLED = False               # Set True to submit to Ethereum

CONTRACT_ADDRESSES = {
    "registry": "",
    "tokenManager": "",
    "voteLedger": "",
    "electionAudit": "",
    "orchestrator": "",
}

# =============================================================================
# HARDWARE (Raspberry Pi only)
# =============================================================================
HARDWARE = {
    "fingerprint_enabled": False,  # AS608 fingerprint scanner
    "nfc_enabled": False,          # MFRC522 NFC reader
    "printer_enabled": False,      # Thermal receipt printer
    "leds_enabled": False,         # WS2812B status LEDs
    "tft_enabled": False,          # ST7735 TFT display
}
```

### Generate Production Secrets

```bash
# Generate secure secrets (run in secure environment)
python3 -c "import secrets; print('SECRET_KEY:', secrets.token_hex(32))"
python3 -c "import secrets; print('ADMIN_SECRET:', secrets.token_hex(32))"
python3 -c "import secrets; print('VOTE_SALT:', secrets.token_hex(32))"
python3 -c "import secrets; print('BOOTH_TOKEN:', secrets.token_hex(32))"
```

### Environment Variables (Alternative)

Instead of hardcoding in `config.py`, you can use environment variables:

```bash
# Create .env file (never commit to git!)
cat > .env << 'EOF'
BOOTH_ID=BOOTH_1
BOOTH_TOKEN=your_secure_token_here
SECRET_KEY=your_secret_key_here
ADMIN_SECRET=your_admin_secret_here
VOTE_SALT=your_vote_salt_here
CENTRAL_SERVER_URL=http://central.example.com:8000
ETH_RPC_URL=http://127.0.0.1:8545
EOF

# Load in shell
export $(cat .env | xargs)
```

---

## 7. Starting Services

### Development Mode (All on One Machine)

Open four terminal windows:

**Terminal 1 — Hardhat Node (if using Ethereum)**
```bash
cd securevote
npx hardhat node
```

**Terminal 2 — Central Server**
```bash
cd securevote
source venv/bin/activate
python central_server/central_node.py
# Output: Central server running on http://0.0.0.0:8000
```

**Terminal 3 — Local Booth Server**
```bash
cd securevote
source venv/bin/activate
python local_server/local_node.py
# Output: Local booth server running on http://0.0.0.0:5000
```

**Terminal 4 — Voting Machine**
```bash
cd securevote
source venv/bin/activate
python voting_machine/voting_app.py
# Output: Voting machine ready
```

**Terminal 5 — Officer Terminal (Optional)**
```bash
cd securevote
source venv/bin/activate
python officer_app/officer_terminal.py
# Output: Officer terminal ready
```

### Using Process Manager (Production)

#### systemd (Recommended for Linux)

Create service files:

```bash
# /etc/systemd/system/securevote-central.service
sudo tee /etc/systemd/system/securevote-central.service << 'EOF'
[Unit]
Description=SecureVote Central Server
After=network.target

[Service]
Type=simple
User=securevote
WorkingDirectory=/opt/securevote
Environment=PATH=/opt/securevote/venv/bin
ExecStart=/opt/securevote/venv/bin/python central_server/central_node.py
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF

# Enable and start
sudo systemctl daemon-reload
sudo systemctl enable securevote-central
sudo systemctl start securevote-central
sudo systemctl status securevote-central
```

#### PM2 (Alternative)

```bash
# Install PM2
npm install -g pm2

# Start services
pm2 start central_server/central_node.py --name central --interpreter python3
pm2 start local_server/local_node.py --name booth --interpreter python3

# Save and enable startup
pm2 save
pm2 startup
```

---

## 8. Verification & Testing

### Run All Tests

```bash
# Activate virtual environment
source venv/bin/activate

# Python unit tests
pytest test/test_crypto.py -v
pytest test/test_merkle.py -v
pytest test/test_blockchain.py -v
pytest test/test_voter_auth.py -v

# Python integration tests
pytest test/test_integration.py -v

# All Python tests
pytest test/ -v

# Smart contract tests
npm test
```

### Expected Test Results

```
==================== test session starts ====================
test/test_crypto.py ....                                [25%]
test/test_merkle.py ....                                [50%]
test/test_blockchain.py ....                            [75%]
test/test_voter_auth.py ....                            [100%]
==================== 16 passed in 2.34s =====================
```

### Verify Services

```bash
# Check central server
curl http://localhost:8000/api/health
# Expected: {"status": "ok", "service": "central"}

# Check local server
curl http://localhost:5000/api/health
# Expected: {"status": "ok", "service": "local", "booth_id": "BOOTH_1"}

# Check database files created
ls -la data/
# Expected: blockchain_BOOTH_1.db, voter_auth_BOOTH_1.db, etc.
```

### Manual Verification Checklist

- [ ] All Python tests pass (`pytest test/`)
- [ ] All Solidity tests pass (`npm test`)
- [ ] Central server responds on port 8000
- [ ] Local server responds on port 5000
- [ ] Keys generated in `keys/` directory
- [ ] Certificates generated in `certs/` directory
- [ ] Database files created in `data/` directory
- [ ] Smart contracts deployed (if using Ethereum)

---

## 9. Production Installation

### Security Hardening

```bash
# Create dedicated user
sudo useradd -r -s /bin/false securevote

# Set ownership
sudo chown -R securevote:securevote /opt/securevote

# Restrict key file permissions
chmod 600 keys/*.pem
chmod 600 certs/server.key
chmod 600 .env

# Restrict config file
chmod 600 config.py
```

### Firewall Configuration

```bash
# UFW (Ubuntu)
sudo ufw allow 8000/tcp  # Central server
sudo ufw allow 5000/tcp  # Local server (internal only)
sudo ufw enable

# iptables (advanced)
sudo iptables -A INPUT -p tcp --dport 8000 -j ACCEPT
sudo iptables -A INPUT -p tcp --dport 5000 -s 192.168.1.0/24 -j ACCEPT
```

### Database Backup

```bash
# Create backup directory
mkdir -p /backup/securevote

# Backup script
cat > /opt/securevote/backup.sh << 'EOF'
#!/bin/bash
BACKUP_DIR=/backup/securevote
DATE=$(date +%Y%m%d_%H%M%S)
sqlite3 data/central_election.db ".backup ${BACKUP_DIR}/central_${DATE}.db"
sqlite3 data/blockchain_BOOTH_1.db ".backup ${BACKUP_DIR}/blockchain_${DATE}.db"
# Keep last 30 days
find ${BACKUP_DIR} -name "*.db" -mtime +30 -delete
EOF
chmod +x /opt/securevote/backup.sh

# Add to cron (every hour)
echo "0 * * * * /opt/securevote/backup.sh" | sudo crontab -
```

### Log Management

```bash
# Configure logging directory
mkdir -p /var/log/securevote
chown securevote:securevote /var/log/securevote

# Logrotate configuration
sudo tee /etc/logrotate.d/securevote << 'EOF'
/var/log/securevote/*.log {
    daily
    rotate 30
    compress
    delaycompress
    missingok
    notifempty
    create 0640 securevote securevote
}
EOF
```

---

## 10. Hardware Setup (Raspberry Pi)

For full hardware setup, see [HARDWARE_SETUP.md](HARDWARE_SETUP.md).

### Quick Hardware Install

```bash
# Enable interfaces
sudo raspi-config
# Enable: SPI, I2C, Serial Port

# Install hardware dependencies
sudo apt install -y python3-rpi.gpio python3-spidev

# Install Python hardware libraries
pip install spidev RPi.GPIO adafruit-circuitpython-neopixel

# Enable hardware in config.py
HARDWARE = {
    "fingerprint_enabled": True,
    "nfc_enabled": True,
    "printer_enabled": True,
    "leds_enabled": True,
    "tft_enabled": True,
}
```

### GPIO Pin Reference

| Component | GPIO Pins | Interface |
|-----------|-----------|-----------|
| AS608 Fingerprint | TX→GPIO15, RX→GPIO14 | UART |
| MFRC522 NFC | MOSI→10, MISO→9, SCK→11, CS→8 | SPI |
| WS2812B LEDs | GPIO18 | PWM |
| ST7735 Display | DC→24, RST→25, CS→8 | SPI |
| Thermal Printer | TX→GPIO14, RX→GPIO15 | UART |

---

## 11. Troubleshooting Installation

### Python Issues

**Problem:** `ModuleNotFoundError: No module named 'flask'`
```bash
# Solution: Activate virtual environment
source venv/bin/activate
pip install -r requirements.txt
```

**Problem:** `cryptography` fails to install
```bash
# Solution: Install build dependencies
sudo apt install -y build-essential libssl-dev libffi-dev python3-dev
pip install cryptography
```

**Problem:** Python version too old
```bash
# Solution: Install Python 3.11+ via deadsnakes PPA
sudo add-apt-repository ppa:deadsnakes/ppa
sudo apt update
sudo apt install python3.11 python3.11-venv
python3.11 -m venv venv
```

### Node.js Issues

**Problem:** `npm install` fails with permission errors
```bash
# Solution: Fix npm permissions
mkdir -p ~/.npm-global
npm config set prefix '~/.npm-global'
echo 'export PATH=~/.npm-global/bin:$PATH' >> ~/.bashrc
source ~/.bashrc
```

**Problem:** Hardhat compilation fails
```bash
# Solution: Clear cache and reinstall
rm -rf node_modules artifacts cache
npm install
npm run compile
```

### Network Issues

**Problem:** Services can't connect to each other
```bash
# Check ports are open
sudo ss -tlnp | grep -E '5000|8000'

# Check firewall
sudo ufw status

# Test connectivity
curl -v http://localhost:5000/api/health
```

**Problem:** Central server unreachable from booth
```bash
# Check CENTRAL_SERVER_URL in config.py
# Ensure network connectivity
ping central-server-ip
curl http://central-server-ip:8000/api/health
```

### Database Issues

**Problem:** `sqlite3.OperationalError: database is locked`
```bash
# Solution: Ensure only one process writes at a time
# Check for hung processes
ps aux | grep python
kill <hung_process_pid>
```

**Problem:** Corrupt database
```bash
# Solution: Restore from backup or recreate
# WARNING: This deletes all data
rm data/blockchain_BOOTH_1.db
python scripts/setup.py
```

### Certificate Issues

**Problem:** SSL certificate errors
```bash
# Regenerate certificates
rm -rf certs/*
bash scripts/gen_certs.sh

# For self-signed certs, add to trusted store or use --insecure for testing
```

---

## 12. Uninstallation

### Complete Removal

```bash
# Stop services
sudo systemctl stop securevote-central securevote-booth
sudo systemctl disable securevote-central securevote-booth
sudo rm /etc/systemd/system/securevote-*.service

# Remove application
sudo rm -rf /opt/securevote

# Remove user
sudo userdel securevote

# Remove logs
sudo rm -rf /var/log/securevote

# Remove backups (optional)
sudo rm -rf /backup/securevote
```

### Development Cleanup

```bash
# Remove virtual environment
rm -rf venv

# Remove node modules
rm -rf node_modules

# Remove generated files
rm -rf keys/ certs/ data/ artifacts/ cache/

# Remove Python cache
find . -type d -name __pycache__ -exec rm -rf {} +
find . -type f -name "*.pyc" -delete
```

---

## Next Steps

After successful installation:

1. **Configure election** — Edit `config.py` with candidates and booths
2. **Deploy contracts** — Follow [Smart Contract Reference](SMART_CONTRACT_REFERENCE.md)
3. **Set up hardware** — Follow [Hardware Setup Guide](HARDWARE_SETUP.md)
4. **Test end-to-end** — Follow [User Manual](USER_MANUAL.md)
5. **Production deploy** — Follow [Deployment Runbook](DEPLOYMENT_RUNBOOK.md)

---

## Support

For installation issues:

1. Check [Troubleshooting Guide](TROUBLESHOOTING.md)
2. Review logs in `/var/log/securevote/` or console output
3. Open an issue with:
   - Operating system and version
   - Python and Node.js versions
   - Full error message and stack trace
   - Steps to reproduce
