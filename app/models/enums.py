from enum import StrEnum

import sqlalchemy as sa


class UserRole(StrEnum):
    ADMIN = "admin"
    TEACHER = "teacher"
    STUDENT = "student"


class AttendanceSessionStatus(StrEnum):
    PLANNED = "planned"
    ACTIVE = "active"
    ENDED = "ended"


class AttendanceStatus(StrEnum):
    PRESENT = "present"
    ABSENT = "absent"
    LATE = "late"
    EXCUSED = "excused"


class RecognitionMethod(StrEnum):
    FACE = "face"
    MANUAL = "manual"
    SYSTEM = "system"  # Oturum kapanırken kaydı olmayan öğrenciler otomatik "absent" işaretlenir.


class CandidateStatus(StrEnum):
    PENDING = "pending"  # öğretmen kararı bekliyor
    APPROVED = "approved"  # onaylandı, yoklama yazıldı
    REJECTED = "rejected"  # reddedildi
    SUPERSEDED = "superseded"  # öğrencinin kaydı başka yoldan oluştu (yüksek puan veya manuel)
    EXPIRED = "expired"  # oturum karar verilmeden bitirildi


class FaceEnrollmentStatus(StrEnum):
    PENDING = "pending"
    ACTIVE = "active"
    REVOKED = "revoked"


def enum_column(enum_cls: type[StrEnum], name: str) -> sa.Enum:
    """Veritabanında VARCHAR + CHECK kısıtı olarak saklanan enum tipi."""
    return sa.Enum(
        enum_cls,
        name=name,
        native_enum=False,
        create_constraint=True,
        length=20,
        values_callable=lambda e: [member.value for member in e],
        validate_strings=True,
    )
