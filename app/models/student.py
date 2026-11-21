from datetime import datetime
from typing import TYPE_CHECKING

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.connection import Base

if TYPE_CHECKING:  # yalnızca tip denetimi için; döngüsel içe aktarmayı önler
    from app.models.course import CourseEnrollment
    from app.models.face_enrollment import FaceEnrollment
    from app.models.user import User


class Student(Base):
    __tablename__ = "students"

    # Sütunlar ilk sürümdeki tabloyla aynıdır; yalnızca user_id eklendi (migration 0002).
    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    full_name: Mapped[str] = mapped_column(sa.String(150))
    student_number: Mapped[str] = mapped_column(sa.String(30), unique=True, index=True)
    email: Mapped[str | None] = mapped_column(sa.String(150), unique=True)
    user_id: Mapped[int | None] = mapped_column(sa.ForeignKey("users.id", ondelete="SET NULL"), unique=True)
    created_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True), server_default=sa.func.now())

    user: Mapped["User | None"] = relationship(back_populates="student_profile")
    enrollments: Mapped[list["CourseEnrollment"]] = relationship(
        back_populates="student", cascade="all, delete-orphan", passive_deletes=True
    )
    face_enrollment: Mapped["FaceEnrollment | None"] = relationship(
        back_populates="student", cascade="all, delete-orphan", passive_deletes=True
    )
