"""Tests für die zentrale Normalisierung — die Hauptfehlerquelle des Projekts.

Belegt, dass unterschiedlich formatierte, aber identische Telefonnummern /
E-Mails denselben Hash ergeben (sonst matcht der DAA-Check nicht).
"""

from __future__ import annotations

import pytest

from app.normalize import (
    hash_email,
    hash_phone,
    normalize_email,
    normalize_phone,
    sha1_hex,
)

PHONE_VARIANTS = [
    "017612345678",
    "+4917612345678",
    "0176 123 456 78",
    "+49 176 12345678",
]

EMAIL_VARIANTS = [
    "Example@DAA.net ",
    "example@daa.net",
    " EXAMPLE@daa.NET",
]


def test_phone_variants_normalize_to_same_e164():
    normalized = {normalize_phone(v) for v in PHONE_VARIANTS}
    assert normalized == {"+4917612345678"}


def test_phone_variants_produce_same_hash():
    hashes = {hash_phone(v) for v in PHONE_VARIANTS}
    assert len(hashes) == 1
    # Der Hash ist der SHA1 des E.164-Strings.
    assert hashes == {sha1_hex("+4917612345678")}


def test_email_variants_produce_same_hash():
    hashes = {hash_email(v) for v in EMAIL_VARIANTS}
    assert len(hashes) == 1
    assert hashes == {sha1_hex("example@daa.net")}


def test_email_normalization_trims_and_lowercases():
    assert normalize_email("Example@DAA.net ") == "example@daa.net"


@pytest.mark.parametrize("value", [None, "", "   "])
def test_empty_values_return_none(value):
    assert normalize_phone(value) is None
    assert normalize_email(value) is None
    assert hash_phone(value) is None
    assert hash_email(value) is None


def test_invalid_phone_returns_none():
    assert normalize_phone("not-a-number") is None
    assert hash_phone("12") is None


def test_daa_published_hash_vectors():
    """Verbindliche Gegenprobe gegen die Beispielwerte aus der DAA-Doku V1.1."""
    assert hash_phone("+4917612345678") == "12d45351fc25c879cf4db13c7c98e91b54165e1b"
    assert hash_email("example@daa.net") == "53650f5de0de244cd6563a8617e2efaa3fa2a3ff"
    # Auch unformatiert muss derselbe DAA-Hash herauskommen.
    assert hash_phone("0176 123 456 78") == "12d45351fc25c879cf4db13c7c98e91b54165e1b"


def test_sha1_is_lowercase_hex():
    digest = sha1_hex("example@daa.net")
    assert digest == digest.lower()
    assert len(digest) == 40
    int(digest, 16)  # ist gültiges Hex
