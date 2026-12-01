"""Uygulama ayarları. Değerler ortam değişkenlerinden veya .env dosyasından okunur."""

from functools import lru_cache

from cryptography.fernet import Fernet

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEV_SECRET_MARKER = "dev-only"  # noqa: S105 (gizli değer değil; üretimde reddedilen işaret)
# Yalnızca yerel geliştirme/test için herkesçe bilinen parola; üretimde reddedilir.
DEV_DATABASE_PASSWORD = "devpassword"  # noqa: S105 (üretimde reddedilen bilinen parola)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "FaceAttend API"
    app_version: str = "0.5.0"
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

    # --- Yüz tanıma (Faz 4) ---------------------------------------------------
    # Fernet anahtarı; asla otomatik üretilmez. Üretmek için:
    #   python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
    face_encryption_key: str | None = None
    face_models_dir: str = "models"
    # SFace kosinüs benzerliği (yüksek = daha benzer). Puanlar olasılık değildir.
    # LOW: OpenCV'nin SFace örneğindeki eşik (cosine >= 0.363). HIGH: KALİBRE EDİLMEMİŞ geçici değer;
    # scripts/evaluate_thresholds.py ile rıza vermiş katılımcılarla belirlenmelidir.
    face_match_low_threshold: float = Field(default=0.363, ge=-1.0, le=1.0)
    face_match_high_threshold: float = Field(default=0.50, ge=-1.0, le=1.0)
    face_detection_min_score: float = Field(default=0.9, ge=0.0, le=1.0)
    face_min_face_size: int = Field(default=80, ge=20, le=1000)
    face_min_sharpness: float = Field(default=50.0, ge=0.0)
    face_enroll_min_samples: int = Field(default=3, ge=1, le=50)
    face_enroll_max_samples: int = Field(default=10, ge=1, le=50)
    face_max_frame_bytes: int = Field(default=2_097_152, ge=10_000, le=20_000_000)
    face_max_concurrent_inferences: int = Field(default=2, ge=1, le=16)
    face_ws_auth_timeout_seconds: float = Field(default=5.0, gt=0, le=60)
    face_ws_recheck_seconds: float = Field(default=10.0, ge=0, le=300)
    face_gallery_refresh_seconds: float = Field(default=30.0, ge=0, le=3600)
    face_ws_min_frame_interval_ms: int = Field(default=200, ge=0, le=5000)

    @model_validator(mode="after")
    def _forbid_dev_secret_in_production(self) -> "Settings":
        if self.environment == "production" and DEV_SECRET_MARKER in self.jwt_secret_key:
            raise ValueError("Üretim ortamında JWT_SECRET_KEY mutlaka değiştirilmelidir.")
        if self.environment == "production" and f":{DEV_DATABASE_PASSWORD}@" in self.database_url:
            raise ValueError("Üretim ortamında herkesçe bilinen geliştirme veritabanı parolası kullanılamaz.")
        return self

    @model_validator(mode="after")
    def _validate_face_settings(self) -> "Settings":
        if self.face_encryption_key:
            try:
                Fernet(self.face_encryption_key.encode())
            except (ValueError, TypeError):
                raise ValueError("FACE_ENCRYPTION_KEY geçerli bir Fernet anahtarı değil.") from None
        elif self.environment == "production":
            raise ValueError("Üretim ortamında FACE_ENCRYPTION_KEY tanımlanmalıdır.")
        if self.face_match_low_threshold >= self.face_match_high_threshold:
            raise ValueError("FACE_MATCH_LOW_THRESHOLD, FACE_MATCH_HIGH_THRESHOLD'dan küçük olmalıdır.")
        if self.face_enroll_min_samples > self.face_enroll_max_samples:
            raise ValueError("FACE_ENROLL_MIN_SAMPLES, FACE_ENROLL_MAX_SAMPLES'tan büyük olamaz.")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
