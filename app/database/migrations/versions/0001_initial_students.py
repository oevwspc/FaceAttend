"""Başlangıç: ilk sürümde create_all ile oluşturulan students tablosu.

Bu migration mevcut veritabanındaki tabloyla birebir aynıdır. Tablo zaten varsa
app/database/migrate.py bu sürümü "uygulanmış" olarak işaretler (stamp); veri korunur.

Revision ID: 0001
Revises:
Create Date: 2026-11-21
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "students",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("full_name", sa.String(length=150), nullable=False),
        sa.Column("student_number", sa.String(length=30), nullable=False),
        sa.Column("email", sa.String(length=150), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=True),
        sa.PrimaryKeyConstraint("id", name="students_pkey"),
        sa.UniqueConstraint("email", name="students_email_key"),
    )
    op.create_index("ix_students_id", "students", ["id"], unique=False)
    op.create_index("ix_students_student_number", "students", ["student_number"], unique=True)


def downgrade() -> None:
    op.drop_index("ix_students_student_number", table_name="students")
    op.drop_index("ix_students_id", table_name="students")
    op.drop_table("students")
