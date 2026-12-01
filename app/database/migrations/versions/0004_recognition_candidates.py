"""Yüz tanıma: öğretmen onayı bekleyen sınır puanlı eşleşmeler (recognition_candidates).

Yalnızca yeni tablo ekler; mevcut tablolara ve verilere dokunmaz.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-01
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "recognition_candidates",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("attendance_session_id", sa.Integer(), nullable=False),
        sa.Column("student_id", sa.Integer(), nullable=False),
        sa.Column("similarity", sa.Float(), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "pending", "approved", "rejected", "superseded", "expired",
                name="candidate_status", native_enum=False, create_constraint=True, length=20,
            ),
            nullable=False,
        ),
        sa.Column("detected_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("seen_count", sa.Integer(), server_default="1", nullable=False),
        sa.Column("decided_by", sa.Integer(), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("attendance_record_id", sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(
            ["attendance_session_id"], ["attendance_sessions.id"],
            name=op.f("recognition_candidates_attendance_session_id_fkey"), ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["student_id"], ["students.id"], name=op.f("recognition_candidates_student_id_fkey"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["decided_by"], ["users.id"], name=op.f("recognition_candidates_decided_by_fkey"), ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["attendance_record_id"], ["attendance_records.id"],
            name=op.f("recognition_candidates_attendance_record_id_fkey"), ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("recognition_candidates_pkey")),
    )
    op.create_index(
        op.f("ix_recognition_candidates_attendance_session_id"), "recognition_candidates", ["attendance_session_id"]
    )
    op.create_index(op.f("ix_recognition_candidates_student_id"), "recognition_candidates", ["student_id"])
    op.create_index(
        "uq_recognition_candidates_pending",
        "recognition_candidates",
        ["attendance_session_id", "student_id"],
        unique=True,
        postgresql_where=sa.text("status = 'pending'"),
    )


def downgrade() -> None:
    op.drop_table("recognition_candidates")
