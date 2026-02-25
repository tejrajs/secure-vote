#!/bin/sh
set -e

echo "[Hardhat] Starting node on 0.0.0.0:8545 ..."
npx hardhat node --hostname 0.0.0.0 &
HARDHAT_PID=$!

# Wait until the JSON-RPC endpoint responds
echo "[Hardhat] Waiting for node to become ready..."
until curl -sf -X POST http://localhost:8545 \
      -H "Content-Type: application/json" \
      -d '{"jsonrpc":"2.0","method":"eth_blockNumber","params":[],"id":1}' \
      > /dev/null 2>&1; do
  sleep 1
done
echo "[Hardhat] Node is ready."

# Deploy contracts
echo "[Hardhat] Deploying contracts..."
npx hardhat run scripts/deploy.js --network localhost

# Export ABIs to shared volume path
echo "[Hardhat] Exporting ABIs..."
node scripts/export_abis.js

echo "[Hardhat] Bootstrap complete. Node PID=$HARDHAT_PID running."

# Keep node alive; exit with its exit code when it stops
wait $HARDHAT_PID
