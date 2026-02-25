#!/bin/bash
# scripts/gen_certs.sh — Generate self-signed TLS certificates
#
# Usage: bash scripts/gen_certs.sh
#
# Creates certs/server.key and certs/server.crt

set -e

CERT_DIR="certs"
mkdir -p "$CERT_DIR"

echo "[gen_certs] Generating self-signed TLS certificate..."
openssl req -x509 -newkey rsa:4096 \
    -keyout "$CERT_DIR/server.key" \
    -out "$CERT_DIR/server.crt" \
    -days 365 \
    -nodes \
    -subj "/C=IN/ST=Election/L=Booth/O=SecureVote/CN=localhost" \
    -extensions v3_req \
    -addext "subjectAltName=IP:127.0.0.1,DNS:localhost"

chmod 600 "$CERT_DIR/server.key"
echo "[gen_certs] Done: $CERT_DIR/server.crt + $CERT_DIR/server.key"
