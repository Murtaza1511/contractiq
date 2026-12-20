"""AES-256-GCM helpers from the cryptography library. No custom cipher."""

from __future__ import annotations

import os

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from contractiq.security.keys import KEY_BYTES

NONCE_BYTES = 12
ALGORITHM = "AES-256-GCM"


class CryptoError(RuntimeError):
    """Encryption or decryption failed."""


def encrypt_bytes(key: bytes, plaintext: bytes, *, aad: bytes) -> bytes:
    if len(key) != KEY_BYTES:
        raise CryptoError("backup key must be 32 bytes")
    nonce = os.urandom(NONCE_BYTES)
    return nonce + AESGCM(key).encrypt(nonce, plaintext, aad)


def decrypt_bytes(key: bytes, blob: bytes, *, aad: bytes) -> bytes:
    if len(key) != KEY_BYTES:
        raise CryptoError("backup key must be 32 bytes")
    if len(blob) <= NONCE_BYTES:
        raise CryptoError("encrypted backup is truncated")
    nonce, ciphertext = blob[:NONCE_BYTES], blob[NONCE_BYTES:]
    try:
        return AESGCM(key).decrypt(nonce, ciphertext, aad)
    except InvalidTag as exc:
        raise CryptoError("backup decryption failed") from exc
