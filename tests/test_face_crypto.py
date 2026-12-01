import numpy as np
import pytest
from cryptography.fernet import Fernet
from pydantic import ValidationError

from app.core.config import Settings
from app.face import crypto
from app.face.crypto import EmbeddingCipher, FaceCryptoUnavailable, UndecryptableRepresentation
from tests.face_fakes import unit_vector


def new_key() -> str:
    return Fernet.generate_key().decode()


def test_roundtrip_preserves_vectors():
    cipher = EmbeddingCipher(new_key())
    samples = [unit_vector(0), unit_vector(1)]
    blob = cipher.encrypt(samples, "sface_2021dec")
    assert b"sface" not in blob
    out = cipher.decrypt(blob)
    assert len(out) == 2
    assert out[0].dtype == np.float32 and out[0].shape == (128,)
    assert np.allclose(out[1], samples[1])


def test_decrypt_with_other_key_raises():
    blob = EmbeddingCipher(new_key()).encrypt([unit_vector(0)], "m")
    with pytest.raises(UndecryptableRepresentation):
        EmbeddingCipher(new_key()).decrypt(blob)


def test_decrypt_garbage_raises():
    with pytest.raises(UndecryptableRepresentation):
        EmbeddingCipher(new_key()).decrypt(b"not-a-token")


def test_invalid_key_format_rejected_by_settings():
    with pytest.raises(ValidationError):
        Settings(face_encryption_key="not-a-fernet-key")


def test_missing_key_rejected_in_production():
    with pytest.raises(ValidationError):
        Settings(environment="production", jwt_secret_key="x" * 40, face_encryption_key=None)


def test_production_with_valid_key_accepted():
    settings = Settings(
        environment="production", jwt_secret_key="x" * 40, face_encryption_key=new_key(),
        database_url="postgresql+psycopg://faceattend:Gu9lu-Parola@db:5432/faceattend",
    )
    assert settings.face_encryption_key


def test_low_threshold_must_be_below_high():
    with pytest.raises(ValidationError):
        Settings(face_match_low_threshold=0.6, face_match_high_threshold=0.5)


def test_get_cipher_without_key_raises(monkeypatch):
    monkeypatch.setattr(crypto, "get_settings", lambda: Settings(face_encryption_key=None))
    with pytest.raises(FaceCryptoUnavailable):
        crypto.get_cipher()


def test_get_cipher_with_key(monkeypatch):
    monkeypatch.setattr(crypto, "get_settings", lambda: Settings(face_encryption_key=new_key()))
    assert isinstance(crypto.get_cipher(), EmbeddingCipher)
    assert crypto.face_crypto_configured() is True


def test_production_rejects_default_database_password():
    """Public sürüm: herkesçe bilinen geliştirme parolası (devpassword) üretimde kullanılamaz."""
    with pytest.raises(ValidationError):
        Settings(
            environment="production", jwt_secret_key="x" * 40, face_encryption_key=new_key(),
            database_url="postgresql+psycopg://faceattend:devpassword@db:5432/faceattend",
        )


def test_production_accepts_custom_database_password():
    settings = Settings(
        environment="production", jwt_secret_key="x" * 40, face_encryption_key=new_key(),
        database_url="postgresql+psycopg://faceattend:Gu9lu-Parola@db:5432/faceattend",
    )
    assert settings.environment == "production"
