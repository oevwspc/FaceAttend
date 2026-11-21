"""Uygulama ayarları. Değerler ortam değişkenlerinden veya .env dosyasından okunur."""

from functools import lru_cache

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEV_SECRET_MARKER = "dev-only"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "FaceAttend API"
    app_version: str = "0.4.0"
    environment: str = Field(default="development", pattern="^(development|test|production)$")
    log_level: str = "INFO"

    database_url: str = "postgresql+psycopg://faceattend:devpassword@localhost:5432/faceattend"

    jwt_secret_key: str = Field(
        default="faceattend-dev-only-secret-change-me-in-production-0000",
        min_length=32,
    )
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = Field(default=480, ge=5, le=7 * 24 * 60)

    # Raporlarda "bugün" ve tarih filtreleri bu saat dilimine göre hesaplanır.
    timezone: str = "Europe/Istanbul"
    # Oturum başladıktan bu kadar dakika sonra yüz tanımayla gelen öğrenci "late" sayılır.
    late_after_minutes: int = Field(default=15, ge=0, le=240)

    # İlk yönetici hesabı: yalnızca hiç admin yoksa ve parola verilmişse oluşturulur.
    first_admin_username: str = "admin"
    first_admin_email: str = "admin@example.com"
    first_admin_password: str | None = None

    @model_validator(mode="after")
    def _forbid_dev_secret_in_production(self) -> "Settings":
        if self.environment == "production" and DEV_SECRET_MARKER in self.jwt_secret_key:
            raise ValueError("Üretim ortamında JWT_SECRET_KEY mutlaka değiştirilmelidir.")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
