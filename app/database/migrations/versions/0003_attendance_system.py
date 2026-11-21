"""Yoklama sistemi: 'system' kayıt yöntemi ve rapor sorguları için tarih indeksleri.

Revision ID: 0003
Revises: 0002
Create Date: 2026-11-21
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# op.f(): ad zaten son biçiminde; adlandırma kuralı yeniden uygulanmasın.
CHECK_NAME = "attendance_records_recognition_method_check"


def upgrade() -> None:
    op.drop_constraint(op.f(CHECK_NAME), "attendance_records", type_="check")
    op.create_check_constraint(
        op.f(CHECK_NAME), "attendance_records", "recognition_method IN ('face', 'manual', 'system')"
    )
    op.create_index("ix_attendance_sessions_start_time", "attendance_sessions", ["start_time"])
    op.create_index("ix_attendance_records_recorded_at", "attendance_records", ["recorded_at"])


def downgrade() -> None:
    op.drop_index("ix_attendance_records_recorded_at", table_name="attendance_records")
    op.drop_index("ix_attendance_sessions_start_time", table_name="attendance_sessions")
    # Geri alırken otomatik kayıtlar 'manual' olarak işaretlenir; aksi halde eski kısıt eklenemez.
    op.execute("UPDATE attendance_records SET recognition_method = 'manual' WHERE recognition_method = 'system'")
    op.drop_constraint(op.f(CHECK_NAME), "attendance_records", type_="check")
    op.create_check_constraint(op.f(CHECK_NAME), "attendance_records", "recognition_method IN ('face', 'manual')")
