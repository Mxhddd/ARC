"""Security utilities for encryption and compliance features."""
from __future__ import annotations

import base64
import importlib
import importlib.util
import os
from dataclasses import dataclass
from typing import Optional

from .config import ENCRYPTION_KEY


def _load_aesgcm_cls():
    """Load :class:`AESGCM` lazily to avoid mandatory dependency on ``cryptography``."""

    spec = importlib.util.find_spec("cryptography.hazmat.primitives.ciphers.aead")
    if spec is None:
        raise RuntimeError(
            "AES-GCM encryption requested but the 'cryptography' package is not installed."
        )
    module = importlib.import_module("cryptography.hazmat.primitives.ciphers.aead")
    return module.AESGCM


@dataclass
class EncryptionResult:
    nonce: bytes
    ciphertext: bytes

    def encode(self) -> str:
        return base64.urlsafe_b64encode(self.nonce + self.ciphertext).decode("utf-8")

    @staticmethod
    def decode(payload: str) -> "EncryptionResult":
        raw = base64.urlsafe_b64decode(payload.encode("utf-8"))
        nonce, ciphertext = raw[:12], raw[12:]
        return EncryptionResult(nonce=nonce, ciphertext=ciphertext)


class SecurityManager:
    """Handles optional encryption and risk-sensitive gating."""

    def __init__(self, key: Optional[bytes]) -> None:
        self._key = key
        self._aesgcm_cls = None

    @property
    def enabled(self) -> bool:
        return self._key is not None

    def _aesgcm(self):
        if not self.enabled:
            raise RuntimeError("Encryption requested without a configured key")
        if self._aesgcm_cls is None:
            self._aesgcm_cls = _load_aesgcm_cls()
        return self._aesgcm_cls(self._key)

    def encrypt(self, plaintext: str, *, associated_data: Optional[str] = None) -> str:
        if not self.enabled:
            return plaintext
        aad = associated_data.encode("utf-8") if associated_data else None
        nonce = os.urandom(12)
        cipher = self._aesgcm()
        ciphertext = cipher.encrypt(nonce, plaintext.encode("utf-8"), aad)
        return EncryptionResult(nonce=nonce, ciphertext=ciphertext).encode()

    def decrypt(self, payload: str, *, associated_data: Optional[str] = None) -> str:
        if not self.enabled:
            return payload
        aad = associated_data.encode("utf-8") if associated_data else None
        decoded = EncryptionResult.decode(payload)
        cipher = self._aesgcm()
        plaintext = cipher.decrypt(decoded.nonce, decoded.ciphertext, aad)
        return plaintext.decode("utf-8")


security_manager = SecurityManager(ENCRYPTION_KEY)


__all__ = ["SecurityManager", "security_manager"]
