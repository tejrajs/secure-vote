"""
test/test_crypto.py — Unit tests for core/crypto.py
"""

import pytest
import os
import tempfile

from core.crypto import (
    generate_keypair,
    save_private_key,
    load_private_key,
    load_or_generate_private_key,
    public_key_to_hex,
    public_key_from_hex,
    sign_data,
    verify_signature,
    verify_signature_hex,
    sha256,
    hash_voter_id,
    generate_receipt,
)


class TestKeypairGeneration:
    def test_generate_keypair_returns_pair(self):
        priv, pub = generate_keypair()
        assert priv is not None
        assert pub is not None

    def test_keypair_different_each_time(self):
        _, pub1 = generate_keypair()
        _, pub2 = generate_keypair()
        assert public_key_to_hex(pub1) != public_key_to_hex(pub2)

    def test_save_and_load_private_key(self, tmp_path):
        priv, _ = generate_keypair()
        key_path = str(tmp_path / "test.pem")
        save_private_key(priv, key_path)

        # File must exist with correct permissions
        assert os.path.exists(key_path)
        assert oct(os.stat(key_path).st_mode & 0o777) == oct(0o600)

        loaded = load_private_key(key_path)
        # Confirm same key by comparing derived public keys
        orig_pub = public_key_to_hex(priv.public_key())
        loaded_pub = public_key_to_hex(loaded.public_key())
        assert orig_pub == loaded_pub

    def test_load_or_generate_creates_file(self, tmp_path):
        key_path = str(tmp_path / "auto.pem")
        assert not os.path.exists(key_path)
        priv = load_or_generate_private_key(key_path)
        assert os.path.exists(key_path)
        assert priv is not None

    def test_load_or_generate_returns_same_key_on_reload(self, tmp_path):
        key_path = str(tmp_path / "stable.pem")
        priv1 = load_or_generate_private_key(key_path)
        priv2 = load_or_generate_private_key(key_path)
        pub1 = public_key_to_hex(priv1.public_key())
        pub2 = public_key_to_hex(priv2.public_key())
        assert pub1 == pub2

    def test_public_key_hex_roundtrip(self):
        _, pub = generate_keypair()
        hex_str = public_key_to_hex(pub)
        restored = public_key_from_hex(hex_str)
        assert public_key_to_hex(restored) == hex_str

    def test_public_key_hex_is_64_chars(self):
        _, pub = generate_keypair()
        hex_str = public_key_to_hex(pub)
        assert len(hex_str) == 64  # 32 bytes = 64 hex chars


class TestSignAndVerify:
    def setup_method(self):
        self.priv, self.pub = generate_keypair()

    def test_sign_and_verify_bytes(self):
        data = b"hello world"
        sig = sign_data(self.priv, data)
        assert verify_signature(self.pub, data, sig) is True

    def test_sign_and_verify_string(self):
        data = "election data"
        sig = sign_data(self.priv, data)
        assert verify_signature(self.pub, data, sig) is True

    def test_sign_and_verify_dict(self):
        data = {"voter_hash": "abc123", "candidate_id": "C001", "booth_id": "B1"}
        sig = sign_data(self.priv, data)
        assert verify_signature(self.pub, data, sig) is True

    def test_verify_rejects_wrong_data(self):
        data = "correct data"
        sig = sign_data(self.priv, data)
        assert verify_signature(self.pub, "wrong data", sig) is False

    def test_verify_rejects_wrong_key(self):
        _, other_pub = generate_keypair()
        data = "some data"
        sig = sign_data(self.priv, data)
        assert verify_signature(other_pub, data, sig) is False

    def test_verify_rejects_tampered_sig(self):
        data = "tampered test"
        sig = sign_data(self.priv, data)
        # Tamper the signature
        tampered = sig[:-4] + "AAAA"
        assert verify_signature(self.pub, tampered, data) is False

    def test_verify_returns_false_never_raises(self):
        # Should never raise even with garbage input
        _, pub = generate_keypair()
        result = verify_signature(pub, "data", "not_valid_base64!!!")
        assert result is False

    def test_verify_signature_hex(self):
        data = {"key": "value"}
        sig = sign_data(self.priv, data)
        pub_hex = public_key_to_hex(self.pub)
        assert verify_signature_hex(pub_hex, data, sig) is True

    def test_verify_signature_hex_wrong_key(self):
        other_priv, _ = generate_keypair()
        data = "test"
        sig = sign_data(other_priv, data)
        pub_hex = public_key_to_hex(self.pub)
        assert verify_signature_hex(pub_hex, data, sig) is False

    def test_dict_signing_is_deterministic(self):
        data = {"b": 2, "a": 1, "c": 3}
        sig1 = sign_data(self.priv, data)
        sig2 = sign_data(self.priv, data)
        # Ed25519 is deterministic
        assert sig1 == sig2

    def test_dict_key_order_does_not_matter(self):
        data1 = {"b": 2, "a": 1}
        data2 = {"a": 1, "b": 2}
        sig = sign_data(self.priv, data1)
        # Both orderings should verify against same signature
        assert verify_signature(self.pub, data2, sig) is True


class TestSha256:
    def test_sha256_string(self):
        result = sha256("hello")
        assert len(result) == 64
        assert result == "2cf24dba5fb0a30e26e83b2ac5b9e29e1b161e5c1fa7425e73043362938b9824"

    def test_sha256_bytes(self):
        result = sha256(b"hello")
        assert result == "2cf24dba5fb0a30e26e83b2ac5b9e29e1b161e5c1fa7425e73043362938b9824"

    def test_sha256_dict(self):
        data = {"a": 1, "b": 2}
        result = sha256(data)
        assert len(result) == 64
        # Dict hashing uses sort_keys=True
        data_reversed = {"b": 2, "a": 1}
        assert sha256(data) == sha256(data_reversed)

    def test_sha256_different_data(self):
        assert sha256("hello") != sha256("world")

    def test_sha256_is_hex(self):
        result = sha256("test")
        int(result, 16)  # Should not raise


class TestVoterHash:
    def test_voter_hash_deterministic(self):
        h1 = hash_voter_id("VOTER123", "SALT_2024")
        h2 = hash_voter_id("VOTER123", "SALT_2024")
        assert h1 == h2

    def test_voter_hash_different_ids(self):
        h1 = hash_voter_id("VOTER123", "SALT")
        h2 = hash_voter_id("VOTER456", "SALT")
        assert h1 != h2

    def test_voter_hash_different_salts(self):
        h1 = hash_voter_id("VOTER123", "SALT1")
        h2 = hash_voter_id("VOTER123", "SALT2")
        assert h1 != h2

    def test_voter_hash_is_sha256_of_salt_colon_id(self):
        voter_id = "VOTER123"
        salt = "TEST_SALT"
        expected = sha256(f"{salt}:{voter_id}")
        assert hash_voter_id(voter_id, salt) == expected


class TestGenerateReceipt:
    def test_receipt_format(self):
        voter_hash = "abcdef1234567890" + "a" * 48
        receipt = generate_receipt(voter_hash)
        assert len(receipt) == 17  # 8 + hyphen + 8
        assert receipt[8] == "-"

    def test_receipt_correct_chars(self):
        voter_hash = "abcdef1234567890abcdef1234567890abcdef1234567890abcdef1234567890"
        receipt = generate_receipt(voter_hash)
        # First 16 hex chars, uppercase, split at 8
        assert receipt == "ABCDEF12-34567890"

    def test_receipt_deterministic(self):
        voter_hash = "aabbccddeeff00112233445566778899aabbccddeeff00112233445566778899"
        r1 = generate_receipt(voter_hash)
        r2 = generate_receipt(voter_hash)
        assert r1 == r2
