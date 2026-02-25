# Docker Deployment — SecureVote Election Blockchain System

## Overview

The Docker setup packages every software component of the SecureVote system
into isolated containers that can be started with a single command.

```
                    ┌─────────────────────────────────────────┐
                    │          Docker network: securevote      │
                    │                                          │
  Host :8000 ──────►  central-server   (Flask/SocketIO)       │
  Host :5000 ──────►  booth-server     (Flask/SocketIO)       │
  Host :8545 ──────►  hardhat-node     (Ethereum RPC, --eth)  │
                    └─────────────────────────────────────────┘
```

## Files

| File | Purpose |
|------|---------|
| `Dockerfile` | Python image for central-server, booth-server, setup, rep-node |
| `Dockerfile.hardhat` | Node.js image for the local Ethereum chain |
| `docker-compose.yml` | Orchestrates all services |
| `.env.docker` | Environment variable template (copy and fill before use) |
| `docker/hardhat-entrypoint.sh` | Starts Hardhat node then deploys contracts |

## Prerequisites

- Docker Engine 24+ and Docker Compose v2.20+
- Ports `5000`, `8000`, and (optionally) `8545` free on the host

## Quick Start

### 1. Prepare environment variables

```bash
cp .env.docker.example .env.docker   # already present; edit secrets
```

Open `.env.docker` and replace every `change_in_production` value with a
secure random string, e.g.:

```bash
python3 -c "import secrets; print(secrets.token_hex(32))"
```

### 2. Create local data directories

The containers write SQLite databases and cryptographic keys to bind-mounted
directories on the host.

```bash
mkdir -p data keys certs
```

### 3. Start the default stack

```bash
docker compose up --build
```

This starts **central-server** (port 8000) and **booth-server** (port 5000).
Ethereum integration is disabled by default (`ETH_ENABLED=false`).

Wait for the health checks to pass:

```
securevote-central-server-1  | [CentralNode] Listening on 0.0.0.0:8000
securevote-booth-server-1    | [LocalNode] Starting booth BOOTH_1 on 0.0.0.0:5000
```

### 4. Verify services are up

```bash
curl http://localhost:8000/api/ping
curl http://localhost:5000/api/candidates
```

---

## Service Profiles

### Default profile (no flag)

Starts `central-server` + `booth-server`.

```bash
docker compose up
```

### `eth` profile — Local Ethereum blockchain

Adds a Hardhat node that auto-deploys the five Solidity contracts on startup.
The ABIs are exported to a shared Docker volume consumed by the Python
services.

```bash
docker compose --profile eth up
```

Update `.env.docker` before using this profile:

```env
ETH_ENABLED=true
ETH_RPC_URL=http://hardhat-node:8545
ETH_SEALER_PRIVATE_KEY=0x<your_sealer_private_key>
```

> **Note:** The Hardhat node is ephemeral. All on-chain state is lost when
> the container stops. For persistent state use an external Ethereum node
> and update `ETH_RPC_URL` accordingly.

### `tools` profile — Interactive CLI utilities

Run the key-generation wizard or the representative auditor CLI:

```bash
# Interactive key + officer setup
docker compose run --rm setup

# Auditor / representative node CLI
docker compose run --rm rep-node
```

---

## Key Generation

Cryptographic keys (`keys/*.pem`) are generated the first time `setup` runs.
They are stored in the `./keys` bind mount and persist across container
restarts.

To generate keys while the booth server is running (so officers and machines
can be registered immediately):

```bash
# Start the stack first
docker compose up -d

# Then run setup interactively
docker compose --profile tools run --rm setup
```

The setup script will prompt for the Admin Secret (set in `.env.docker` as
`ADMIN_SECRET`).

---

## Architecture Details

### Service startup order

```
hardhat-node (eth)
      │ healthy
      ▼
(ABIs exported to abi_data volume)

central-server
      │ healthy (/api/ping)
      ▼
booth-server
```

`booth-server` waits for `central-server` to pass its health check before
starting. Without the `eth` profile, `central-server` starts immediately.

### Volumes and bind mounts

| Mount | Type | Purpose |
|-------|------|---------|
| `./data` | bind | SQLite databases, deployed contract addresses |
| `./keys` | bind | Ed25519 PEM key files (sensitive) |
| `./certs` | bind | TLS certificates |
| `abi_data` | named | Contract ABIs shared between hardhat and Python |

### Networking

All containers share a user-defined bridge network named `securevote`.
Services reference each other by **service name** (e.g.
`http://central-server:8000`), configured via `CENTRAL_SERVER_URL` in
`.env.docker`.

---

## Common Operations

### View logs

```bash
docker compose logs -f central-server
docker compose logs -f booth-server
docker compose logs -f hardhat-node
```

### Restart a single service

```bash
docker compose restart booth-server
```

### Stop and remove containers (keep volumes)

```bash
docker compose down
```

### Full teardown (removes named volumes too)

```bash
docker compose down -v
```

### Rebuild images after code changes

```bash
docker compose build
docker compose up
```

### Run tests inside the container

```bash
docker compose run --rm booth-server pytest
```

---

## Multiple Booths

To simulate multiple booths on one host, override `BOOTH_ID` and port:

```bash
BOOTH_ID=BOOTH_2 docker compose run --rm \
  -e BOOTH_ID=BOOTH_2 \
  -p 5001:5000 \
  booth-server python local_server/local_node.py
```

Or add a `booth-server-2` service in `docker-compose.yml` that duplicates
`booth-server` with different environment variables and port mappings.

---

## Security Hardening for Production

1. **Never use the Hardhat node in production** — use a real Ethereum node
   (Geth, Nethermind, etc.) or a managed provider.
2. **Rotate all secrets** in `.env.docker` before deploying.
3. **Restrict port exposure** — only expose ports required by external clients;
   inter-service communication stays on the `securevote` bridge network.
4. **Use TLS** — place TLS certificates in `./certs/` and enable them in
   `config.py`.
5. **Read-only key mounts** — consider mounting `./keys` as read-only
   (`:ro`) after key generation.
6. **Non-root user** — extend `Dockerfile` with a `USER` directive:
   ```dockerfile
   RUN useradd -m appuser
   USER appuser
   ```

---

## Troubleshooting

| Symptom | Cause | Fix |
|---------|-------|-----|
| `booth-server` keeps restarting | `central-server` not healthy yet | Check `docker compose logs central-server` |
| `central-server` returns 500 | Missing or wrong `SECRET_KEY` | Update `.env.docker` and recreate containers |
| Hardhat node exits immediately | Port 8545 already in use | `lsof -i :8545` and stop the occupying process |
| `ETH_ENABLED=true` but no chain data | Hardhat node restarted (ephemeral) | Restart with `--profile eth`; contracts are re-deployed automatically |
| `keys/local_sealer.pem` not found | Setup not run yet | `docker compose --profile tools run --rm setup` |
| `Permission denied` on `./data` | Directory owned by root | `sudo chown -R $USER:$USER data keys certs` |
