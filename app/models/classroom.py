from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.connection import Base


class Classroom(Base):
    __tablename__ = "classrooms"
    __table_args__ = (sa.CheckConstraint("capacity > 0", name="capacity_positive"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    classroom_name: Mapped[str] = mapped_column(sa.String(100), unique=True)
    capacity: Mapped[int]
    created_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), server_default=sa.func.now())

    schedules: Mapped[list["CourseSchedule"]] = relationship(
        back_populates="classroom", cascade="all, delete-orphan", passive_deletes=True
    )
