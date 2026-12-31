"""Tanıma sonuçlarını yoklamaya ve inceleme kuyruğuna uygulama.

Yoklama yalnızca `attendance_service.record_attendance()` ile yazılır. Kimliği belirsiz yüzler için
hiçbir şey saklanmaz. Görüntü ve yüz vektörleri loglanmaz.
"""

import logging
import threading
from dataclasses import dataclass
from datetime import UTC, datetime

import numpy as np
from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.face import crypto
from app.face.crypto import UndecryptableRepresentation
from app.face.engine import FaceAnalysis
from app.face.matcher import Decision, Gallery, Match
from app.models.attendance import AttendanceRecord, AttendanceSession
from app.models.course import CourseEnrollment
from app.models.enums import (
    AttendanceSessionStatus,
    AttendanceStatus,
    CandidateStatus,
    FaceEnrollmentStatus,
    RecognitionMethod,
)
from app.models.face_enrollment import FaceEnrollment
from app.models.recognition_candidate import RecognitionCandidate
from app.models.student import Student
from app.models.user import User
from app.services import attendance_service, audit_service
from app.services.attendance_service import AttendanceError

logger = logging.getLogger("faceattend.recognition")

RECOGNIZED = "recognized_and_recorded"
PENDING_REVIEW = "pending_review"
UNKNOWN_FACE = "unknown_face"
DUPLICATE = "duplicate_attendance"
RESULT_TYPES = {RECOGNIZED, PENDING_REVIEW, UNKNOWN_FACE, DUPLICATE}


class SessionClosed(Exception):
    """Oturum yoklamaya açık değil."""


@dataclass
class FaceOutcome:
    result: str
    box: tuple[int, int, int, int]
    detection_score: float
    student: Student | None = None
    similarity: float | None = None
    attendance_status: AttendanceStatus | None = None
    record_id: int | None = None
    candidate_id: int | None = None

    def to_message(self) -> dict:
        message: dict = {
            "result": self.result,
            "box": list(self.box),
            "detection_score": round(self.detection_score, 4),
        }
        if self.result == UNKNOWN_FACE or self.student is None:
            return message  # belirsiz yüz için kimlik ve puan dönülmez
        message["student"] = {
            "id": self.student.id,
            "student_number": self.student.student_number,
            "full_name": self.student.full_name,
        }
        if self.similarity is not None:
            message["similarity"] = round(self.similarity, 4)
        if self.attendance_status is not None:
            message["attendance_status"] = str(self.attendance_status)
        if self.record_id is not None:
            message["record_id"] = self.record_id
        if self.candidate_id is not None:
            message["candidate_id"] = self.candidate_id
        return message


def load_gallery(db: Session, course_id: int) -> Gallery:
    """Derse kayıtlı ve yüz kaydı aktif öğrencilerin vektörleri. Çözülemeyen kayıtlar atlanır."""
    cipher = crypto.get_cipher()
    rows = db.execute(
        select(FaceEnrollment.student_id, FaceEnrollment.encrypted_face_representation)
        .join(CourseEnrollment, CourseEnrollment.student_id == FaceEnrollment.student_id)
        .where(
            CourseEnrollment.course_id == course_id,
            FaceEnrollment.enrollment_status == FaceEnrollmentStatus.ACTIVE,
            FaceEnrollment.encrypted_face_representation.is_not(None),
        )
    ).all()
    samples = {}
    for student_id, blob in rows:
        try:
            vectors = cipher.decrypt(blob)
        except UndecryptableRepresentation:
            _warn_once(student_id, "Yüz kaydı çözülemedi, tanımada kullanılmıyor: student_id=%s")
            continue
        usable = [v for v in vectors if v.shape == (EMBEDDING_DIM,) and np.isfinite(v).all()]
        if len(usable) != len(vectors):
            _warn_once(student_id, "Yüz kaydında geçersiz örnek(ler) atlandı (boyut veya değer): student_id=%s")
        if usable:
            samples[student_id] = usable
    return Gallery.from_samples(samples)


EMBEDDING_DIM = 128
_warned: set[tuple[int, str]] = set()
_warned_lock = threading.Lock()


def _warn_once(student_id: int, message: str) -> None:
    """Aynı kayıt için aynı uyarıyı süreç başına bir kez WARNING, sonra DEBUG düzeyinde loglar
    (galeri her bağlantıda düzenli yenilendiği için uyarı tekrar tekrar basılmasın)."""
    key = (student_id, message)
    with _warned_lock:
        first = key not in _warned
        _warned.add(key)
    logger.log(logging.WARNING if first else logging.DEBUG, message, student_id)


def _eligible(db: Session, session: AttendanceSession, student_id: int) -> bool:
    """Galeri yüklendikten sonra değişmiş olabilir: kayıt hâlâ aktif ve öğrenci hâlâ derste mi?"""
    active = db.scalar(
        select(FaceEnrollment.id).where(
            FaceEnrollment.student_id == student_id,
            FaceEnrollment.enrollment_status == FaceEnrollmentStatus.ACTIVE,
        )
    )
    return active is not None and attendance_service.is_enrolled(db, student_id, session.course_id)


def _find_record(db: Session, session_id: int, student_id: int) -> AttendanceRecord | None:
    return db.scalar(
        select(AttendanceRecord).where(
            AttendanceRecord.attendance_session_id == session_id, AttendanceRecord.student_id == student_id
        )
    )


def supersede_pending(
    db: Session, session_id: int, student_id: int, record_id: int, decided_by: int | None = None
) -> None:
    db.execute(
        update(RecognitionCandidate)
        .where(
            RecognitionCandidate.attendance_session_id == session_id,
            RecognitionCandidate.student_id == student_id,
            RecognitionCandidate.status == CandidateStatus.PENDING,
        )
        .values(
            status=CandidateStatus.SUPERSEDED,
            attendance_record_id=record_id,
            decided_by=decided_by,
            decided_at=datetime.now(UTC),
        )
    )


def _upsert_pending(db: Session, session_id: int, student_id: int, similarity: float) -> int:
    table = RecognitionCandidate.__table__
    statement = insert(table).values(
        attendance_session_id=session_id,
        student_id=student_id,
        similarity=similarity,
        status=CandidateStatus.PENDING.value,
        seen_count=1,
    )
    statement = statement.on_conflict_do_update(
        index_elements=[table.c.attendance_session_id, table.c.student_id],
        index_where=table.c.status == CandidateStatus.PENDING.value,
        set_={
            "similarity": func.greatest(table.c.similarity, statement.excluded.similarity),
            "last_seen_at": func.now(),
            "seen_count": table.c.seen_count + 1,
        },
    ).returning(table.c.id)
    return db.execute(statement).scalar_one()


def _duplicate(face: FaceAnalysis, student: Student, similarity: float, record: AttendanceRecord) -> FaceOutcome:
    return FaceOutcome(
        DUPLICATE, face.box, face.score, student, similarity, record.attendance_status, record_id=record.id
    )


def _apply_one(db: Session, session: AttendanceSession, actor: User, face: FaceAnalysis, match: Match) -> FaceOutcome:
    unknown = FaceOutcome(UNKNOWN_FACE, face.box, face.score)
    if match.decision == Decision.UNKNOWN or match.student_id is None or match.similarity is None:
        return unknown
    student_id, similarity = match.student_id, match.similarity
    if not _eligible(db, session, student_id):
        return unknown
    student = db.get(Student, student_id)

    if match.decision == Decision.RECORD:
        try:
            result = attendance_service.record_attendance(
                db, session, student_id, attendance_service.arrival_status(session), RecognitionMethod.FACE, actor,
                confidence=similarity, commit=False,
            )
        except AttendanceError as error:
            if error.code == "conflict":
                raise SessionClosed from None
            return unknown
        if not result.created:
            return _duplicate(face, student, similarity, result.record)
        supersede_pending(db, session.id, student_id, result.record.id)
        return FaceOutcome(
            RECOGNIZED, face.box, face.score, student, similarity, result.record.attendance_status,
            record_id=result.record.id,
        )

    existing = _find_record(db, session.id, student_id)
    if existing is not None:
        return _duplicate(face, student, similarity, existing)
    rejected = db.scalar(
        select(RecognitionCandidate.id).where(
            RecognitionCandidate.attendance_session_id == session.id,
            RecognitionCandidate.student_id == student_id,
            RecognitionCandidate.status == CandidateStatus.REJECTED,
        )
    )
    if rejected is not None:
        # Öğretmen bu oturumda bu eşleşmeyi reddetti: sınır puanlı eşleşme yeniden aday açmaz
        # (yüksek puanlı eşleşme ise yine kayıt yazar).
        return unknown
    candidate_id = _upsert_pending(db, session.id, student_id, similarity)
    return FaceOutcome(PENDING_REVIEW, face.box, face.score, student, similarity, candidate_id=candidate_id)


def lock_session(db: Session, session_id: int) -> AttendanceSession | None:
    """Oturum satırını kilitler (FOR UPDATE) ve güncel halini okur.

    Kayıt veya aday yazan her işlem (tanıma, onay, elle kayıt, bitirme) önce bu kilidi alır; aynı oturumda sırayla
    çalışırlar. Paylaşımlı kilit yetmez: kayıtları ve adayları farklı sırada kilitleyen iki işlem birbirini bekler
    (deadlock) veya biri ötekinin henüz commit edilmemiş kaydını görmeden aday açar.
    """
    return db.scalar(
        select(AttendanceSession)
        .where(AttendanceSession.id == session_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )


def apply_matches(
    db: Session, session_id: int, actor_id: int, faces: list[FaceAnalysis], matches: list[Match]
) -> list[FaceOutcome]:
    """Bir karedeki tüm yüzlerin kararlarını tek işlemde uygular.

    Oturum satırı kilitlenir: aynı anda bitirilen oturuma kayıt veya aday düşmez, başka kameranın karesi beklenir.
    """
    try:
        session = lock_session(db, session_id)
        if session is None or session.status != AttendanceSessionStatus.ACTIVE:
            raise SessionClosed
        actor = db.get(User, actor_id)
        outcomes = [_apply_one(db, session, actor, face, match) for face, match in zip(faces, matches, strict=True)]
        db.commit()
    except BaseException:
        db.rollback()
        raise
    return outcomes


# --- İnceleme adayları: onay / ret / süresi dolma ---------------------------------


class CandidateError(Exception):
    def __init__(self, message: str, status_code: int):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _lock_candidate(
    db: Session, candidate_id: int, allowed: tuple[CandidateStatus, ...] = (CandidateStatus.PENDING,)
) -> RecognitionCandidate:
    candidate = db.scalar(
        select(RecognitionCandidate)
        .where(RecognitionCandidate.id == candidate_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if candidate is None:
        raise CandidateError("Aday bulunamadı.", 404)
    if candidate.status not in allowed:
        raise CandidateError("Bu aday zaten karara bağlanmış.", 409)
    return candidate


def approve_candidate(db: Session, candidate_id: int, user: User) -> RecognitionCandidate:
    """Adayı onaylar ve yoklamayı yazar; aday güncellemesi ile yoklama kaydı tek işlemde kalıcı olur."""
    try:
        session_id = db.scalar(
            select(RecognitionCandidate.attendance_session_id).where(RecognitionCandidate.id == candidate_id)
        )
        if session_id is None:
            raise CandidateError("Aday bulunamadı.", 404)
        session = lock_session(db, session_id)  # önce oturum, sonra aday (kilit sırası)
        candidate = _lock_candidate(db, candidate_id, (CandidateStatus.PENDING, CandidateStatus.SUPERSEDED))
        if candidate.status == CandidateStatus.SUPERSEDED:
            db.rollback()  # Öğrencinin kaydı zaten var: hata değil, aday olduğu gibi döner.
            return candidate
        if session.status != AttendanceSessionStatus.ACTIVE:
            raise CandidateError("Oturum yoklamaya açık değil; aday onaylanamaz.", 409)
        enrollment_active = db.scalar(
            select(FaceEnrollment.id).where(
                FaceEnrollment.student_id == candidate.student_id,
                FaceEnrollment.enrollment_status == FaceEnrollmentStatus.ACTIVE,
            )
        )
        if enrollment_active is None:
            raise CandidateError("Öğrencinin yüz kaydı aktif değil; aday onaylanamaz.", 409)
        if not attendance_service.is_enrolled(db, candidate.student_id, session.course_id):
            raise CandidateError("Öğrenci bu derse kayıtlı değil.", 409)
        try:
            result = attendance_service.record_attendance(
                db, session, candidate.student_id,
                attendance_service.arrival_status(session, at=candidate.detected_at),
                RecognitionMethod.FACE, user,
                confidence=candidate.similarity, commit=False, reviewed_by=user.id,
            )
        except AttendanceError as error:
            raise CandidateError(error.message, 409) from None
        candidate.status = CandidateStatus.APPROVED if result.created else CandidateStatus.SUPERSEDED
        candidate.attendance_record_id = result.record.id
        candidate.decided_by = user.id
        candidate.decided_at = datetime.now(UTC)
        audit_service.record(
            db, user, "approved", "recognition_candidate", candidate.id,
            f"Yüz tanıma adayı onaylandı ({candidate.status.value})",
        )
        db.commit()
    except BaseException:
        db.rollback()
        raise
    db.refresh(candidate)
    return candidate


def reject_candidate(db: Session, candidate_id: int, user: User) -> RecognitionCandidate:
    try:
        candidate = _lock_candidate(db, candidate_id)
        candidate.status = CandidateStatus.REJECTED
        candidate.decided_by = user.id
        candidate.decided_at = datetime.now(UTC)
        audit_service.record(db, user, "rejected", "recognition_candidate", candidate.id, "Yüz tanıma adayı reddedildi")
        db.commit()
    except BaseException:
        db.rollback()
        raise
    db.refresh(candidate)
    return candidate


def count_pending(db: Session, session_id: int) -> int:
    return db.scalar(
        select(func.count())
        .select_from(RecognitionCandidate)
        .where(
            RecognitionCandidate.attendance_session_id == session_id,
            RecognitionCandidate.status == CandidateStatus.PENDING,
        )
    )


def expire_pending(db: Session, session_id: int, commit: bool = True) -> int:
    result = db.execute(
        update(RecognitionCandidate)
        .where(
            RecognitionCandidate.attendance_session_id == session_id,
            RecognitionCandidate.status == CandidateStatus.PENDING,
        )
        .values(status=CandidateStatus.EXPIRED, decided_at=datetime.now(UTC))
    )
    if commit:
        db.commit()
    return result.rowcount
