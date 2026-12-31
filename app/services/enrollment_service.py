"""Yüz kaydı yaşam döngüsü: rıza → örnek toplama → etkinleştirme → iptal / silme.

Görüntüler yalnızca bellekte işlenir; şifreli vektörler dışında hiçbir biyometrik veri saklanmaz.
"""

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.face import crypto
from app.face.crypto import FaceCryptoUnavailable, UndecryptableRepresentation
from app.face.engine import FaceEngineUnavailable, get_face_engine
from app.face.image import InvalidImage, decode_frame
from app.face.quality import SampleRejected, check_sample
from app.models.enums import FaceEnrollmentStatus
from app.models.face_enrollment import FaceEnrollment
from app.models.student import Student
from app.models.user import User
from app.services import audit_service

ALREADY_ENROLLED_MESSAGE = "Bu öğrencinin zaten bir yüz kaydı var."
UNDECRYPTABLE_MESSAGE = "Mevcut yüz verisi çözülemedi (şifreleme anahtarı değişmiş olabilir); kaydı silip yeniden oluşturun."


class EnrollmentError(Exception):
    def __init__(self, message: str, status_code: int):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def get_enrollment(db: Session, student_id: int) -> FaceEnrollment | None:
    return db.scalar(select(FaceEnrollment).where(FaceEnrollment.student_id == student_id))


def create(db: Session, student: Student, actor: User) -> FaceEnrollment:
    student_id = student.id
    if get_enrollment(db, student_id) is not None:
        raise EnrollmentError(ALREADY_ENROLLED_MESSAGE, 409)
    enrollment = FaceEnrollment(
        student_id=student_id,
        enrollment_status=FaceEnrollmentStatus.PENDING,
        sample_count=0,
        consent_given_at=datetime.now(UTC),
        consent_recorded_by=actor.id,
    )
    db.add(enrollment)
    try:
        db.flush()
    except IntegrityError:
        # Aynı anda gelen iki istek: veritabanının UNIQUE kısıtı ikincisini durdurur.
        db.rollback()
        if get_enrollment(db, student_id) is None:
            raise
        raise EnrollmentError(ALREADY_ENROLLED_MESSAGE, 409) from None
    audit_service.record(db, actor, "created", "face_enrollment", enrollment.id, "Yüz kaydı oluşturuldu (rıza alındı)")
    db.commit()
    db.refresh(enrollment)
    return enrollment


def _decrypt_existing(cipher: crypto.EmbeddingCipher, enrollment: FaceEnrollment) -> list:
    if enrollment.encrypted_face_representation is None:
        return []
    try:
        return cipher.decrypt(enrollment.encrypted_face_representation)
    except UndecryptableRepresentation:
        raise EnrollmentError(UNDECRYPTABLE_MESSAGE, 409) from None


def add_sample(db: Session, enrollment: FaceEnrollment, image_bytes: bytes, actor: User) -> FaceEnrollment:
    settings = get_settings()
    if enrollment.enrollment_status != FaceEnrollmentStatus.PENDING:
        raise EnrollmentError("Örnek yalnızca bekleme durumundaki kayda eklenebilir.", 409)
    if enrollment.sample_count >= settings.face_enroll_max_samples:
        raise EnrollmentError(f"En fazla {settings.face_enroll_max_samples} örnek eklenebilir.", 422)
    try:
        cipher = crypto.get_cipher()
        engine = get_face_engine()
    except FaceCryptoUnavailable as error:
        raise EnrollmentError(error.message, 503) from None
    except FaceEngineUnavailable as error:
        raise EnrollmentError(error.message, 503) from None

    existing = _decrypt_existing(cipher, enrollment)
    try:
        image = decode_frame(image_bytes)
    except InvalidImage as error:
        raise EnrollmentError(error.message, 422) from None
    try:
        face = check_sample(image, engine.analyze(image), existing)
    except SampleRejected as error:
        raise EnrollmentError(error.message, 422) from None
    finally:
        del image

    # Analiz sırasında kayıt iptal edilmiş, silinmiş veya başka örnek eklenmiş olabilir: satırı kilitleyip
    # güncel haliyle yeniden denetle (iptal edilen kayda yüz verisi yazılmamalı).
    expected_count = enrollment.sample_count
    enrollment_id = enrollment.id
    db.expunge(enrollment)
    current = db.scalar(
        select(FaceEnrollment)
        .where(FaceEnrollment.id == enrollment_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if current is None:
        db.rollback()
        raise EnrollmentError("Yüz kaydı bu sırada silindi.", 409)
    if current.enrollment_status != FaceEnrollmentStatus.PENDING or current.sample_count != expected_count:
        db.rollback()
        raise EnrollmentError("Yüz kaydı bu sırada değişti (iptal veya eşzamanlı örnek); tekrar deneyin.", 409)
    enrollment = current

    samples = [*existing, face.embedding]
    enrollment.encrypted_face_representation = cipher.encrypt(samples, engine.model_name)
    enrollment.embedding_model = engine.model_name
    enrollment.sample_count = len(samples)
    audit_service.record(
        db, actor, "sample_added", "face_enrollment", enrollment.id,
        f"Yüz örneği eklendi ({len(samples)}/{settings.face_enroll_max_samples})",
    )
    db.commit()
    db.refresh(enrollment)
    return enrollment


def _lock(db: Session, enrollment: FaceEnrollment) -> FaceEnrollment:
    """Satırı kilitleyip güncel halini okur (eşzamanlı örnek yükleme / iptal / silme yarışlarına karşı)."""
    current = db.scalar(
        select(FaceEnrollment)
        .where(FaceEnrollment.id == enrollment.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if current is None:
        db.rollback()
        raise EnrollmentError("Yüz kaydı bulunamadı.", 404)
    return current


def activate(db: Session, enrollment: FaceEnrollment, actor: User) -> FaceEnrollment:
    settings = get_settings()
    enrollment = _lock(db, enrollment)
    if enrollment.enrollment_status != FaceEnrollmentStatus.PENDING:
        raise EnrollmentError("Yalnızca bekleme durumundaki kayıt etkinleştirilebilir.", 409)
    if enrollment.consent_given_at is None:
        raise EnrollmentError("Öğrencinin açık rızası olmadan kayıt etkinleştirilemez.", 409)
    if enrollment.sample_count < settings.face_enroll_min_samples:
        raise EnrollmentError(f"Etkinleştirmek için en az {settings.face_enroll_min_samples} geçerli örnek gerekir.", 409)
    try:
        cipher = crypto.get_cipher()
    except FaceCryptoUnavailable as error:
        raise EnrollmentError(error.message, 503) from None
    if len(_decrypt_existing(cipher, enrollment)) < settings.face_enroll_min_samples:
        raise EnrollmentError(UNDECRYPTABLE_MESSAGE, 409)
    enrollment.enrollment_status = FaceEnrollmentStatus.ACTIVE
    audit_service.record(db, actor, "activated", "face_enrollment", enrollment.id, "Yüz kaydı etkinleştirildi")
    db.commit()
    db.refresh(enrollment)
    return enrollment


def revoke(db: Session, enrollment: FaceEnrollment, actor: User) -> FaceEnrollment:
    enrollment = _lock(db, enrollment)
    if enrollment.enrollment_status == FaceEnrollmentStatus.REVOKED:
        raise EnrollmentError("Kayıt zaten iptal edilmiş.", 409)
    enrollment.enrollment_status = FaceEnrollmentStatus.REVOKED
    enrollment.encrypted_face_representation = None  # iptal edilen biyometrik veri tutulmaz
    enrollment.sample_count = 0
    audit_service.record(
        db, actor, "revoked", "face_enrollment", enrollment.id, "Yüz kaydı iptal edildi; yüz verisi silindi"
    )
    db.commit()
    db.refresh(enrollment)
    return enrollment


def delete(db: Session, enrollment: FaceEnrollment, actor: User) -> None:
    enrollment = _lock(db, enrollment)
    audit_service.record(
        db, actor, "deleted", "face_enrollment", enrollment.id,
        f"Yüz kaydı ve biyometrik veri silindi (öğrenci #{enrollment.student_id})",
    )
    db.delete(enrollment)
    db.commit()
