from datetime import datetime
from typing import TYPE_CHECKING

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.connection import Base
from app.models.enums import FaceEnrollmentStatus, enum_column

if TYPE_CHECKING:  # yalnızca tip denetimi için; döngüsel içe aktarmayı önler
    from app.models.student import Student


class FaceEnrollment(Base):
    """Öğrencinin yüz kaydı.

    Yüz temsili (embedding) yalnızca şifreli olarak saklanır; ham görüntü tutulmaz.
    Bu tablo hiçbir normal öğrenci API cevabında döndürülmez.
    """

    __tablename__ = "face_enrollments"

    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(sa.ForeignKey("students.id", ondelete="CASCADE"), unique=True)
    encrypted_face_representation: Mapped[bytes | None] = mapped_column(sa.LargeBinary)
    embedding_model: Mapped[str | None] = mapped_column(sa.String(50))
    sample_count: Mapped[int] = mapped_column(default=0, server_default="0")
    enrollment_status: Mapped[FaceEnrollmentStatus] = mapped_column(
        enum_column(FaceEnrollmentStatus, "face_enrollment_status"),
        default=FaceEnrollmentStatus.PENDING,
    )
    consent_given_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    consent_recorded_by: Mapped[int | None] = mapped_column(sa.ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), server_default=sa.func.now())
    updated_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), server_default=sa.func.now(), onupdate=sa.func.now()
    )

    student: Mapped["Student"] = relationship(back_populates="face_enrollment")
