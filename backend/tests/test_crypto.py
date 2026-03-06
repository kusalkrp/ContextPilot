"""Tests for the AES-256-GCM sync crypto layer."""

import os
import secrets

import pytest

from src.sync.crypto import decrypt, encrypt, get_or_create_sync_key, _KEY_SIZE


class TestEncryptDecrypt:
    def test_roundtrip(self):
        key = secrets.token_bytes(_KEY_SIZE)
        plaintext = b"Hello, ContextPilot!"
        ciphertext = encrypt(plaintext, key)
        assert decrypt(ciphertext, key) == plaintext

    def test_nonce_prepended(self):
        key = secrets.token_bytes(_KEY_SIZE)
        ciphertext = encrypt(b"test", key)
        # First 12 bytes are the nonce
        assert len(ciphertext) > 12

    def test_different_nonce_each_call(self):
        key = secrets.token_bytes(_KEY_SIZE)
        c1 = encrypt(b"same plaintext", key)
        c2 = encrypt(b"same plaintext", key)
        # Nonces should be different (random)
        assert c1[:12] != c2[:12]
        # But both should decrypt to the same value
        assert decrypt(c1, key) == decrypt(c2, key)

    def test_wrong_key_raises(self):
        key1 = secrets.token_bytes(_KEY_SIZE)
        key2 = secrets.token_bytes(_KEY_SIZE)
        ciphertext = encrypt(b"secret", key1)
        with pytest.raises(Exception):  # cryptography raises InvalidTag
            decrypt(ciphertext, key2)

    def test_tampered_ciphertext_raises(self):
        key = secrets.token_bytes(_KEY_SIZE)
        ciphertext = bytearray(encrypt(b"secret", key))
        ciphertext[-1] ^= 0xFF  # flip last byte
        with pytest.raises(Exception):
            decrypt(bytes(ciphertext), key)

    def test_large_payload(self):
        key = secrets.token_bytes(_KEY_SIZE)
        plaintext = os.urandom(1024 * 1024)  # 1MB
        ciphertext = encrypt(plaintext, key)
        assert decrypt(ciphertext, key) == plaintext


class TestSyncKey:
    def test_key_is_32_bytes(self, tmp_path, monkeypatch):
        key_file = tmp_path / "sync_key"
        monkeypatch.setattr("src.sync.crypto._SYNC_KEY_FILE", key_file)
        key = get_or_create_sync_key()
        assert len(key) == _KEY_SIZE

    def test_key_stable_across_calls(self, tmp_path, monkeypatch):
        key_file = tmp_path / "sync_key"
        monkeypatch.setattr("src.sync.crypto._SYNC_KEY_FILE", key_file)
        key1 = get_or_create_sync_key()
        key2 = get_or_create_sync_key()
        assert key1 == key2

    def test_file_permissions_are_600(self, tmp_path, monkeypatch):
        key_file = tmp_path / "sync_key"
        monkeypatch.setattr("src.sync.crypto._SYNC_KEY_FILE", key_file)
        get_or_create_sync_key()
        mode = oct(os.stat(key_file).st_mode)[-3:]
        assert mode == "600"

    def test_corrupted_key_regenerated(self, tmp_path, monkeypatch):
        key_file = tmp_path / "sync_key"
        monkeypatch.setattr("src.sync.crypto._SYNC_KEY_FILE", key_file)
        # Write a key that's too short (corrupted)
        key_file.write_bytes(b"tooshort")
        key = get_or_create_sync_key()
        assert len(key) == _KEY_SIZE
