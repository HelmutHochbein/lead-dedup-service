"""Tests für Fernet-Verschlüsselung (Roundtrip, Nicht-Determinismus)."""

from __future__ import annotations

import pytest
from cryptography.fernet import InvalidToken

from app import crypto


def test_roundtrip():
    plaintext = "+4917612345678"
    assert crypto.decrypt(crypto.encrypt(plaintext)) == plaintext


def test_encryption_is_non_deterministic():
    a = crypto.encrypt("example@daa.net")
    b = crypto.encrypt("example@daa.net")
    assert a != b  # zufälliges IV → unterschiedliche Tokens
    assert crypto.decrypt(a) == crypto.decrypt(b) == "example@daa.net"


def test_decrypt_invalid_token_raises():
    with pytest.raises(InvalidToken):
        crypto.decrypt("nicht-ein-gueltiges-token")
