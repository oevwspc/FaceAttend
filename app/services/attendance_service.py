"""Yoklama iş kuralları.

Hem manuel yoklama API'si hem de (Faz 4'te) yüz tanıma bu servisi kullanır; böylece
"derse kayıtlı mı?", "oturum açık mı?" ve "zaten kaydı var mı?" kontrolleri tek yerde yapılır.
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import exists, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.attendance import AttendanceCorrection, AttendanceRecord, AttendanceSession
from app.models.classroom import Classroom
from app.models.course import Course, CourseEnrollment
from app.models.enums import AttendanceSessionStatus, AttendanceStatus, RecognitionMethod
from app.models.user import User
from app.services import audit_service


class AttendanceError(Exception):
    """İş kuralı ihlali. `code` API katmanında HTTP durum koduna çevrilir."""

    def __init__(self, message: str, code: str):
        super().__init__(message)
        self.message = message
        self.code = code  # "conflict" | "invalid" | "not_found"


@dataclass
class RecordResult:
    record: AttendanceRecord
    created: bool


def now() -> datetime:
    return datetime.now(UTC)


def is_enrolled(db: Session, student_id: int, course_id: int) -> bool:
    return bool(
        db.scalar(
            select(
                exists().where(CourseEnrollment.student_id == student_id, CourseEnrollment.course_id == course_id)
            )
        )
    )


# --- Oturum yaşam döngüsü: planned -> active -> ended -------------------------


def _lock_for_start(db: Session, session: AttendanceSession) -> None:
    """Başlatma kararını eşzamanlı isteklere karşı tekilleştirir.

    Kilit sırası sabittir: oturum, ders, derslik. Oturum kilidi aynı oturumun iki kez başlatılmasını ve
    başlatılırken silinmesini önler. Ders ve derslik kilitleri, aynı ders veya derslikteki iki ayrı oturumun
    aynı anda "açık oturum yok" görüp ikisinin de başlamasını önler.

    `key_share=True` (FOR NO KEY UPDATE) başlatmaları ve silmeyi bekletir ama yabancı anahtar denetimlerini
    bekletmez. FOR UPDATE, yeni oturum ekleme ve ders/derslik silmeyle kilitlenme (deadlock) oluşturur.
    """
    locked = db.scalar(
        select(AttendanceSession)
        .where(AttendanceSession.id == session.id)
        .with_for_update(key_share=True)
        .execution_options(populate_existing=True)
    )
    if locked is None:  # Kilit beklenirken oturum silinmiş.
        raise AttendanceError("Yoklama oturumu bulunamadı.", "not_found")
    db.execute(select(Course.id).where(Course.id == session.course_id).with_for_update(key_share=True))
    db.execute(select(Classroom.id).where(Classroom.id == session.classroom_id).with_for_update(key_share=True))


def start_session(db: Session, session: AttendanceSession, actor: User) -> AttendanceSession:
    _lock_for_start(db, session)
    if session.status != AttendanceSessionStatus.PLANNED:
        raise AttendanceError("Yalnızca planlanmış bir oturum başlatılabilir.", "conflict")
    busy = db.scalar(
        select(AttendanceSession.id).where(
            AttendanceSession.status == AttendanceSessionStatus.ACTIVE,
            (AttendanceSession.course_id == session.course_id)
            | (AttendanceSession.classroom_id == session.classroom_id),
        )
    )
    if busy is not None:
        raise AttendanceError(
            "Bu ders veya derslik için zaten açık bir yoklama oturumu var. Önce onu bitirin.", "conflict"
        )
    session.status = AttendanceSessionStatus.ACTIVE
    session.start_time = now()
    audit_service.record(db, actor, "started", "attendance_session", session.id, "Yoklama oturumu başlatıldı")
    db.commit()
    return session


def end_session(db: Session, session: AttendanceSession, actor: User, mark_absent: bool = True) -> int:
    """Oturumu bitirir. mark_absent ise kaydı olmayan kayıtlı öğrenciler 'absent' işaretlenir.

    İşaretlenen öğrenci sayısını döndürür.
    """
    if session.status != AttendanceSessionStatus.ACTIVE:
        raise AttendanceError("Yalnızca açık bir oturum bitirilebilir.", "conflict")
    session.status = AttendanceSessionStatus.ENDED
    session.end_time = now()
    marked = 0
    if mark_absent:
        missing = db.scalars(
            select(CourseEnrollment.student_id).where(
                CourseEnrollment.course_id == session.course_id,
                ~exists().where(
                    AttendanceRecord.attendance_session_id == session.id,
                    AttendanceRecord.student_id == CourseEnrollment.student_id,
                ),
            )
        ).all()
        db.add_all(
            AttendanceRecord(
                student_id=student_id,
                attendance_session_id=session.id,
                attendance_status=AttendanceStatus.ABSENT,
                recognition_method=RecognitionMethod.SYSTEM,
            )
            for student_id in missing
        )
        marked = len(missing)
    audit_service.record(
        db, actor, "ended", "attendance_session", session.id, f"Yoklama oturumu bitirildi ({marked} devamsız)"
    )
    db.commit()
    return marked


# --- Kayıt -------------------------------------------------------------------


def arrival_status(session: AttendanceSession, at: datetime | None = None) -> AttendanceStatus:
    """Yüz tanımayla gelen öğrencinin durumu: gecikme süresi aşıldıysa 'late', değilse 'present'."""
    at = at or now()
    if session.start_time and at > session.start_time + timedelta(minutes=get_settings().late_after_minutes):
        return AttendanceStatus.LATE
    return AttendanceStatus.PRESENT


def record_attendance(
    db: Session,
    session: AttendanceSession,
    student_id: int,
    status: AttendanceStatus,
    method: RecognitionMethod,
    actor: User | None,
    confidence: float | None = None,
    allow_ended: bool = False,
    *,
    commit: bool = True,
    reviewed_by: int | None = None,
) -> RecordResult:
    """Yoklama kaydı oluşturur. Öğrencinin bu oturumda zaten kaydı varsa yenisini oluşturmaz
    ve mevcut kaydı `created=False` ile döndürür (tekrar önleme).

    - `commit=False`: kayıt eklenir ve flush edilir, commit çağırana bırakılır (çağıranın başka
      değişiklikleriyle tek işlemde kalıcı olması için; ör. inceleme adayı onayı).
    - `reviewed_by`: verilirse kaydı inceleyen kullanıcı olarak yazılır (öğretmen onaylı yüz kaydı).
      Verilmezse eski kural geçerlidir: yalnızca manuel kayıtlarda işlemi yapan kullanıcı.
    """
    allowed = {AttendanceSessionStatus.ACTIVE}
    if allow_ended:
        allowed.add(AttendanceSessionStatus.ENDED)
    if session.status not in allowed:
        raise AttendanceError("Oturum yoklama almaya açık değil.", "conflict")
    if not is_enrolled(db, student_id, session.course_id):
        raise AttendanceError("Öğrenci bu derse kayıtlı değil.", "invalid")

    existing = _find_record(db, session.id, student_id)
    if existing is not None:
        return RecordResult(existing, created=False)

    record = AttendanceRecord(
        student_id=student_id,
        attendance_session_id=session.id,
        attendance_status=status,
        recognition_method=method,
        confidence=confidence,
        reviewed_by=reviewed_by
        if reviewed_by is not None
        else (actor.id if actor and method == RecognitionMethod.MANUAL else None),
    )
    try:
        # Savepoint: tekrar hatasında yalnızca bu ekleme geri alınır; çağıranın aynı işlemdeki
        # değişiklikleri ve satır kilitleri korunur.
        with db.begin_nested():
            db.add(record)
            db.flush()
    except IntegrityError:
        # Aynı anda gelen iki istek: veritabanının UNIQUE kısıtı ikincisini durdurur.
        existing = _find_record(db, session.id, student_id)
        if existing is None:
            raise
        return RecordResult(existing, created=False)
    audit_service.record(
        db, actor, "recorded", "attendance_record", record.id, f"Yoklama kaydı ({method.value}): {status.value}"
    )
    if commit:
        db.commit()
    else:
        db.flush()
    return RecordResult(record, created=True)


def _find_record(db: Session, session_id: int, student_id: int) -> AttendanceRecord | None:
    return db.scalar(
        select(AttendanceRecord).where(
            AttendanceRecord.attendance_session_id == session_id, AttendanceRecord.student_id == student_id
        )
    )


def correct_record(
    db: Session, record: AttendanceRecord, new_status: AttendanceStatus, reason: str | None, actor: User
) -> AttendanceCorrection:
    if record.attendance_status == new_status:
        raise AttendanceError("Kayıt zaten bu durumda.", "invalid")
    correction = AttendanceCorrection(
        attendance_record_id=record.id,
        previous_status=record.attendance_status,
        new_status=new_status,
        reason=reason,
        corrected_by=actor.id,
    )
    record.attendance_status = new_status
    record.reviewed_by = actor.id
    db.add(correction)
    audit_service.record(
        db,
        actor,
        "corrected",
        "attendance_record",
        record.id,
        f"Yoklama düzeltildi: {correction.previous_status.value} → {new_status.value}",
    )
    db.commit()
    return correction
