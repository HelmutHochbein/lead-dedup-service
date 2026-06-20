"""Symmetrische Verschlüsselung des Klartexts mit Fernet.

Die ver-/entschlüsselten Werte landen in den ``_enc``-Spalten und dienen
AUSSCHLIESSLICH dazu, im 409-Fall den ungehashten Originalwert an DAA
zurückzugeben. Fernet ist nicht-deterministisch → über ``_enc`` kann NICHT
gesucht werden.
"""

from __future__ import annotations

from functools import lru_cache

from cryptography.fernet import Fernet

from app.config import get_settings


@lru_cache
def _fernet() -> Fernet:
    return Fernet(get_settings().fernet_key.encode("utf-8"))


def encrypt(plaintext: str) -> str:
    """Klartext → Fernet-Token (str). Jeder Aufruf erzeugt ein neues IV."""
    return _fernet().encrypt(plaintext.encode("utf-8")).decode("utf-8")


def decrypt(token: str) -> str:
    """Fernet-Token → Klartext."""
    return _fernet().decrypt(token.encode("utf-8")).decode("utf-8")
