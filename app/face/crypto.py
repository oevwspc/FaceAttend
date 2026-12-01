"""Yüz temsillerinin (SFace vektörleri) Fernet ile şifrelenmesi.

Şifreli paket: Fernet( JSON {"v": 1, "model": str, "dim": int, "samples": [base64(float32 baytları), ...]} ).
Çözülmüş vektörler yalnızca bellekte kullanılır; loglanmaz, API cevaplarında yer almaz.
"""

import base64
import binascii
import json

import numpy as np
from cryptography.fernet import Fernet, InvalidToken

from app.core.config import get_settings

FORMAT_VERSION = 1


class FaceCryptoUnavailable(Exception):
    """FACE_ENCRYPTION_KEY tanımlı değil."""

    message = "Yüz verisi şifreleme anahtarı (FACE_ENCRYPTION_KEY) tanımlı değil; yüz tanıma kullanılamıyor."


class UndecryptableRepresentation(Exception):
    """Şifreli yüz verisi çözülemedi (anahtar değişmiş veya veri bozuk)."""


class EmbeddingCipher:
    def __init__(self, key: str):
        self._fernet = Fernet(key.encode())

    def encrypt(self, samples: list[np.ndarray], model: str) -> bytes:
        vectors = [np.asarray(sample, dtype=np.float32).ravel() for sample in samples]
        payload = {
            "v": FORMAT_VERSION,
            "model": model,
            "dim": int(vectors[0].shape[0]) if vectors else 0,
            "samples": [base64.b64encode(vector.tobytes()).decode("ascii") for vector in vectors],
        }
        return self._fernet.encrypt(json.dumps(payload).encode("utf-8"))

    def decrypt(self, blob: bytes) -> list[np.ndarray]:
        try:
            payload = json.loads(self._fernet.decrypt(bytes(blob)))
            if payload.get("v") != FORMAT_VERSION:
                raise ValueError("unsupported version")
            dim = int(payload["dim"])
            vectors = [np.frombuffer(base64.b64decode(item), dtype=np.float32).copy() for item in payload["samples"]]
        except (InvalidToken, ValueError, KeyError, TypeError, binascii.Error):
            raise UndecryptableRepresentation from None
        if any(vector.shape != (dim,) for vector in vectors):
            raise UndecryptableRepresentation
        return vectors


def face_crypto_configured() -> bool:
    return bool(get_settings().face_encryption_key)


def get_cipher() -> EmbeddingCipher:
    key = get_settings().face_encryption_key
    if not key:
        raise FaceCryptoUnavailable
    return EmbeddingCipher(key)
