"""API key material. The plaintext exists only in the caller's hand."""

import hashlib
import hmac
import secrets


def generate_api_key() -> str:
    return "ciq_" + secrets.token_urlsafe(32)


def hash_api_key(plaintext: str) -> str:
    return hashlib.sha256(plaintext.encode("utf-8")).hexdigest()


def hashes_match(stored_hash: str, presented_hash: str) -> bool:
    return hmac.compare_digest(stored_hash, presented_hash)
