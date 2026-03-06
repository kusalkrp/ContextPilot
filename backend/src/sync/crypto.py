"""
End-to-end encrypted sync — crypto layer.

Design:
  - User generates a 32-byte sync key (stored only on their devices, never sent to server)
  - Index is encrypted with AES-256-GCM before upload
  - Server receives only opaque ciphertext — never sees plaintext

Key derivation:
  - sync_key stored in ~/.contextpilot/sync_key (file permissions 600)
  - If lost, context history cannot be recovered (by design)
"""

from __future__ import annotations

import os
import secrets
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

_SYNC_KEY_FILE = Path.home() / ".contextpilot" / "sync_key"
_KEY_SIZE = 32  # AES-256


def get_or_create_sync_key() -> bytes:
    """
    Load the sync key from disk, or generate a new one.
    The key file is chmod 600 — readable only by the current user.
    """
    if _SYNC_KEY_FILE.exists():
        raw = _SYNC_KEY_FILE.read_bytes()
        if len(raw) == _KEY_SIZE:
            return raw
        # Corrupted key file — regenerate
    return _generate_and_store_key()


def _generate_and_store_key() -> bytes:
    key = secrets.token_bytes(_KEY_SIZE)
    _SYNC_KEY_FILE.parent.mkdir(parents=True, exist_ok=True)
    _SYNC_KEY_FILE.write_bytes(key)
    # Set file permissions to 600 (owner read/write only)
    os.chmod(_SYNC_KEY_FILE, 0o600)
    return key


def encrypt(plaintext: bytes, key: bytes) -> bytes:
    """
    Encrypt plaintext with AES-256-GCM.
    Returns: nonce (12 bytes) || ciphertext+tag
    """
    aesgcm = AESGCM(key)
    nonce = secrets.token_bytes(12)
    ciphertext = aesgcm.encrypt(nonce, plaintext, associated_data=None)
    return nonce + ciphertext


def decrypt(ciphertext_with_nonce: bytes, key: bytes) -> bytes:
    """
    Decrypt AES-256-GCM ciphertext.
    Input: nonce (12 bytes) || ciphertext+tag
    """
    nonce = ciphertext_with_nonce[:12]
    ciphertext = ciphertext_with_nonce[12:]
    aesgcm = AESGCM(key)
    return aesgcm.decrypt(nonce, ciphertext, associated_data=None)
