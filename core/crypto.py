"""
core/crypto.py — All cryptographic operations.

Ed25519 signing, SHA-256 hashing, key management.
Zero external side effects.
"""

import os
import json
import base64
import hashlib
from typing import Tuple, Union

from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)
from cryptography.hazmat.primitives import serialization
from cryptography.exceptions import InvalidSignature


def generate_keypair() -> Tuple[Ed25519PrivateKey, Ed25519PublicKey]:
    """Generate a new Ed25519 keypair."""
    private_key = Ed25519PrivateKey.generate()
    public_key = private_key.public_key()
    return private_key, public_key


def save_private_key(private_key: Ed25519PrivateKey, path: str) -> None:
    """Save private key as PEM file with chmod 600."""
    pem_bytes = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    os.makedirs(os.path.dirname(path) if os.path.dirname(path) else ".", exist_ok=True)
    with open(path, "wb") as f:
        f.write(pem_bytes)
    os.chmod(path, 0o600)


def load_private_key(path: str) -> Ed25519PrivateKey:
    """Load Ed25519 private key from PEM file."""
    with open(path, "rb") as f:
        pem_bytes = f.read()
    return serialization.load_pem_private_key(pem_bytes, password=None)


def load_or_generate_private_key(path: str) -> Ed25519PrivateKey:
    """Load private key if file exists, otherwise generate and save it."""
    if os.path.exists(path):
        return load_private_key(path)
    private_key, _ = generate_keypair()
    save_private_key(private_key, path)
    return private_key


def public_key_to_hex(public_key: Ed25519PublicKey) -> str:
    """Serialize public key to raw bytes as hex string."""
    raw_bytes = public_key.public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    return raw_bytes.hex()


def public_key_from_hex(hex_str: str) -> Ed25519PublicKey:
    """Deserialize public key from hex string."""
    raw_bytes = bytes.fromhex(hex_str)
    return Ed25519PublicKey.from_public_bytes(raw_bytes)


def _normalize_data(data: Union[dict, str, bytes]) -> bytes:
    """Normalize data to bytes for signing/hashing."""
    if isinstance(data, bytes):
        return data
    if isinstance(data, dict):
        return json.dumps(data, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return data.encode("utf-8")


def sign_data(private_key: Ed25519PrivateKey, data: Union[dict, str, bytes]) -> str:
    """
    Sign data with Ed25519 private key.

    Returns base64-encoded signature.
    If dict: json.dumps(sort_keys=True) before signing.
    """
    data_bytes = _normalize_data(data)
    signature = private_key.sign(data_bytes)
    return base64.b64encode(signature).decode("utf-8")


def verify_signature(
    public_key: Ed25519PublicKey,
    data: Union[dict, str, bytes],
    signature_b64: str,
) -> bool:
    """
    Verify Ed25519 signature. Returns True if valid, False on any error.
    Never raises exceptions.
    """
    try:
        data_bytes = _normalize_data(data)
        sig_bytes = base64.b64decode(signature_b64)
        public_key.verify(sig_bytes, data_bytes)
        return True
    except Exception:
        return False


def verify_signature_hex(
    public_key_hex: str,
    data: Union[dict, str, bytes],
    signature_b64: str,
) -> bool:
    """
    Verify Ed25519 signature using hex-encoded public key.
    Returns True if valid, False on any error.
    """
    try:
        public_key = public_key_from_hex(public_key_hex)
        return verify_signature(public_key, data, signature_b64)
    except Exception:
        return False


def sha256(data: Union[str, bytes, dict]) -> str:
    """Compute SHA-256 hash. Returns hex string."""
    data_bytes = _normalize_data(data)
    return hashlib.sha256(data_bytes).hexdigest()


def hash_voter_id(voter_id: str, salt: str) -> str:
    """Hash voter ID with salt. sha256(f'{salt}:{voter_id}')."""
    return sha256(f"{salt}:{voter_id}")


def generate_receipt(voter_id_hash: str) -> str:
    """
    Generate 8-char receipt code from voter hash.
    Returns 'XXXXXXXX-YYYYYYYY' (first 16 hex chars split at 8).
    """
    first_16 = voter_id_hash[:16].upper()
    return f"{first_16[:8]}-{first_16[8:]}"
