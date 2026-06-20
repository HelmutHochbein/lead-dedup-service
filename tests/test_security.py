"""Tests für die HMAC-Signaturprüfung (DAA SHA1 + HubSpot v3)."""

from __future__ import annotations

from app.config import get_settings
from app.security import (
    compute_daa_signature,
    compute_hubspot_v3_signature,
    verify_daa_signature,
    verify_hubspot_signature_v3,
)

DAA_SECRET = get_settings().daa_webhook_secret
HS_SECRET = get_settings().hubspot_client_secret


def test_daa_valid_signature_passes():
    body = b'{"phone":"abc","email":"def"}'
    sig = compute_daa_signature(DAA_SECRET, body)
    assert verify_daa_signature(body, sig) is True
    # Case-insensitive (DAA könnte Großbuchstaben senden).
    assert verify_daa_signature(body, sig.upper()) is True


def test_daa_published_hmac_vector():
    """Exakte HMAC-Signatur aus der DAA-Doku V1.1 reproduzieren."""
    body = (
        b'{"phone":"12d45351fc25c879cf4db13c7c98e91b54165e1b",'
        b'"email":"53650f5de0de244cd6563a8617e2efaa3fa2a3ff"}'
    )
    expected = "bd69013d4a64629d5b63741da8cf2705f3bdddc1"
    assert compute_daa_signature("EXAMPLEsecret123456", body) == expected
    assert verify_daa_signature(body, expected, secret="EXAMPLEsecret123456") is True


def test_daa_wrong_signature_and_missing_fail():
    body = b'{"phone":"abc"}'
    assert verify_daa_signature(body, "deadbeef") is False
    assert verify_daa_signature(body, None) is False
    # Anderer Body → andere Signatur.
    sig = compute_daa_signature(DAA_SECRET, body)
    assert verify_daa_signature(b'{"phone":"xyz"}', sig) is False


def test_hubspot_v3_valid_signature_passes():
    method, uri, body = "POST", "https://svc.example.com/hubspot/contact-sync", b"[]"
    ts = "1717329600000"
    sig = compute_hubspot_v3_signature(HS_SECRET, method, uri, body, ts)
    assert (
        verify_hubspot_signature_v3(
            method, uri, body, ts, sig, now_ms=int(ts)
        )
        is True
    )


def test_hubspot_v3_tampered_body_fails():
    method, uri, body = "POST", "https://svc.example.com/hubspot/contact-sync", b"[]"
    ts = "1717329600000"
    sig = compute_hubspot_v3_signature(HS_SECRET, method, uri, body, ts)
    assert (
        verify_hubspot_signature_v3(
            method, uri, b'[{"x":1}]', ts, sig, now_ms=int(ts)
        )
        is False
    )


def test_hubspot_v3_replay_window_rejects_old_timestamp():
    method, uri, body = "POST", "https://svc.example.com/hubspot/contact-sync", b"[]"
    ts = "1717329600000"
    sig = compute_hubspot_v3_signature(HS_SECRET, method, uri, body, ts)
    # now ist 10 Minuten (600_000 ms) später → außerhalb des 5-min-Windows.
    assert (
        verify_hubspot_signature_v3(
            method, uri, body, ts, sig, now_ms=int(ts) + 600_000
        )
        is False
    )


def test_hubspot_v3_missing_headers_fail():
    assert verify_hubspot_signature_v3("POST", "u", b"", None, "sig") is False
    assert verify_hubspot_signature_v3("POST", "u", b"", "123", None) is False
    assert verify_hubspot_signature_v3("POST", "u", b"", "notanumber", "sig") is False
