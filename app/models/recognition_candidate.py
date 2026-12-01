from datetime import datetime
from typing import TYPE_CHECKING

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.connection import Base
from app.models.enums import CandidateStatus, enum_column

if TYPE_CHECKING:  # yalnızca tip denetimi için; döngüsel içe aktarmayı önler
    from app.models.attendance import AttendanceSession
    from app.models.student import Student


class RecognitionCandidate(Base):
    """Sınır puanlı yüz eşleşmesi: öğretmen onayı bekleyen aday.

    Görüntü veya yüz vektörü saklanmaz; yalnızca öğrenci, oturum, benzerlik puanı ve karar bilgisi tutulur.
    Bir oturumda bir öğrenci için en fazla bir bekleyen aday olabilir (kısmi benzersiz indeks).
    """

    __tablename__ = "recognition_candidates"
    __table_args__ = (
        sa.Index(
            "uq_recognition_candidates_pending",
            "attendance_session_id",
            "student_id",
            unique=True,
            postgresql_where=sa.text("status = 'pending'"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    attendance_session_id: Mapped[int] = mapped_column(
        sa.ForeignKey("attendance_sessions.id", ondelete="CASCADE"), index=True
    )
    student_id: Mapped[int] = mapped_column(sa.ForeignKey("students.id", ondelete="CASCADE"), index=True)
    similarity: Mapped[float] = mapped_column(sa.Float)
    status: Mapped[CandidateStatus] = mapped_column(
        enum_column(CandidateStatus, "candidate_status"), default=CandidateStatus.PENDING
    )
    detected_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), server_default=sa.func.now())
    last_seen_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), server_default=sa.func.now())
    seen_count: Mapped[int] = mapped_column(default=1, server_default="1")
    decided_by: Mapped[int | None] = mapped_column(sa.ForeignKey("users.id", ondelete="SET NULL"))
    decided_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    attendance_record_id: Mapped[int | None] = mapped_column(
        sa.ForeignKey("attendance_records.id", ondelete="SET NULL")
    )

    session: Mapped["AttendanceSession"] = relationship()
    student: Mapped["Student"] = relationship()
