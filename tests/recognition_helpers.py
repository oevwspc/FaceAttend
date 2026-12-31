"""Tanıma testleri için veritabanı yardımcıları (sentetik veri)."""

import os
import time
from datetime import timedelta

import numpy as np
from sqlalchemy import select, text

from app.database.connection import engine
from app.face.crypto import EmbeddingCipher
from app.models import AttendanceSession, FaceEnrollment, User
from app.models.enums import AttendanceSessionStatus, FaceEnrollmentStatus
from app.services import attendance_service
from tests.face_fakes import unit_vector


def student_vector(index: int) -> np.ndarray:
    """Her test öğrencisine ayrı bir eksen: öğrenciler birbirine benzemez."""
    return unit_vector(index)


def enroll(db, student_id: int, vectors: list[np.ndarray], status=FaceEnrollmentStatus.ACTIVE) -> FaceEnrollment:
    cipher = EmbeddingCipher(os.environ["FACE_ENCRYPTION_KEY"])
    enrollment = FaceEnrollment(
        student_id=student_id,
        encrypted_face_representation=cipher.encrypt(vectors, "fake_sface"),
        embedding_model="fake_sface",
        sample_count=len(vectors),
        enrollment_status=status,
        consent_given_at=attendance_service.now(),
    )
    db.add(enrollment)
    db.commit()
    return enrollment


def active_session(db, setup, minutes_ago: float = 0) -> AttendanceSession:
    session = AttendanceSession(
        course_id=setup["course"]["id"],
        classroom_id=setup["room"]["id"],
        status=AttendanceSessionStatus.ACTIVE,
        start_time=attendance_service.now() - timedelta(minutes=minutes_ago),
    )
    db.add(session)
    db.commit()
    return session


def wait_until_blocked(thread, timeout: float = 15) -> bool:
    """İş parçacığının isteği veritabanında bir kilidi beklemeye başlayana kadar bekler.

    Sabit süre beklemek yerine PostgreSQL'e sorulur. İstek kilit beklemeden biterse False döner.
    """
    waiting = text(
        "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() AND wait_event_type = 'Lock'"
    )
    deadline = time.monotonic() + timeout
    while thread.is_alive() and time.monotonic() < deadline:
        with engine.connect() as connection:
            if connection.scalar(waiting):
                return True
        time.sleep(0.02)
    return False


def teacher_user_id(db, username: str = "hoca") -> int:
    return db.scalar(select(User.id).where(User.username == username))
