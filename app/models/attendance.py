from datetime import datetime
from typing import TYPE_CHECKING

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.connection import Base
from app.models.enums import (
    AttendanceSessionStatus,
    AttendanceStatus,
    RecognitionMethod,
    enum_column,
)

if TYPE_CHECKING:  # yalnızca tip denetimi için; döngüsel içe aktarmayı önler
    from app.models.classroom import Classroom
    from app.models.course import Course
    from app.models.student import Student


class AttendanceSession(Base):
    __tablename__ = "attendance_sessions"

    id: Mapped[int] = mapped_column(primary_key=True)
    course_id: Mapped[int] = mapped_column(sa.ForeignKey("courses.id", ondelete="RESTRICT"), index=True)
    classroom_id: Mapped[int] = mapped_column(sa.ForeignKey("classrooms.id", ondelete="RESTRICT"), index=True)
    start_time: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True), index=True)
    end_time: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    status: Mapped[AttendanceSessionStatus] = mapped_column(
        enum_column(AttendanceSessionStatus, "attendance_session_status"),
        default=AttendanceSessionStatus.PLANNED,
        index=True,
    )
    created_by: Mapped[int | None] = mapped_column(sa.ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), server_default=sa.func.now())

    course: Mapped["Course"] = relationship()
    classroom: Mapped["Classroom"] = relationship()
    records: Mapped[list["AttendanceRecord"]] = relationship(
        back_populates="session", cascade="all, delete-orphan", passive_deletes=True
    )


class AttendanceRecord(Base):
    __tablename__ = "attendance_records"
    __table_args__ = (
        # Aynı öğrenci aynı oturumda yalnızca bir kez kayıt alabilir.
        sa.UniqueConstraint("student_id", "attendance_session_id", name="uq_attendance_records_student_session"),
        sa.CheckConstraint("confidence IS NULL OR (confidence >= 0 AND confidence <= 1)", name="confidence_range"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    # RESTRICT: yoklama geçmişi olan öğrenci sessizce silinemez.
    student_id: Mapped[int] = mapped_column(sa.ForeignKey("students.id", ondelete="RESTRICT"), index=True)
    attendance_session_id: Mapped[int] = mapped_column(
        sa.ForeignKey("attendance_sessions.id", ondelete="CASCADE"), index=True
    )
    attendance_status: Mapped[AttendanceStatus] = mapped_column(enum_column(AttendanceStatus, "attendance_status"))
    recognition_method: Mapped[RecognitionMethod] = mapped_column(
        enum_column(RecognitionMethod, "recognition_method")
    )
    confidence: Mapped[float | None] = mapped_column(sa.Float)
    recorded_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), server_default=sa.func.now(), index=True
    )
    reviewed_by: Mapped[int | None] = mapped_column(sa.ForeignKey("users.id", ondelete="SET NULL"))

    session: Mapped[AttendanceSession] = relationship(back_populates="records")
    student: Mapped["Student"] = relationship()
    corrections: Mapped[list["AttendanceCorrection"]] = relationship(
        back_populates="record", cascade="all, delete-orphan", passive_deletes=True
    )


class AttendanceCorrection(Base):
    """Bir yoklama kaydında yapılan her manuel değişikliğin geçmişi."""

    __tablename__ = "attendance_corrections"

    id: Mapped[int] = mapped_column(primary_key=True)
    attendance_record_id: Mapped[int] = mapped_column(
        sa.ForeignKey("attendance_records.id", ondelete="CASCADE"), index=True
    )
    previous_status: Mapped[AttendanceStatus] = mapped_column(enum_column(AttendanceStatus, "previous_status"))
    new_status: Mapped[AttendanceStatus] = mapped_column(enum_column(AttendanceStatus, "new_status"))
    reason: Mapped[str | None] = mapped_column(sa.String(500))
    corrected_by: Mapped[int | None] = mapped_column(sa.ForeignKey("users.id", ondelete="SET NULL"))
    corrected_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), server_default=sa.func.now())

    record: Mapped[AttendanceRecord] = relationship(back_populates="corrections")
