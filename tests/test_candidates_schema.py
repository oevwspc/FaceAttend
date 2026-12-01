import pytest
from alembic import command
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError

from app.database.migrate import _alembic_config, run_migrations
from app.models import AttendanceSession, RecognitionCandidate, Student
from app.models.enums import CandidateStatus
from tests.conftest import TEST_DATABASE_URL, drop_database, ensure_database
from tests.test_attendance import setup  # noqa: F401  (fixture)


def test_migration_creates_candidates_table(db):
    assert db.scalar(text("SELECT version_num FROM alembic_version")) == "0004"
    indexes = db.scalars(text("SELECT indexname FROM pg_indexes WHERE tablename = 'recognition_candidates'")).all()
    assert "uq_recognition_candidates_pending" in indexes


def _session_and_student(db, setup):  # noqa: F811
    session = AttendanceSession(course_id=setup["course"]["id"], classroom_id=setup["room"]["id"])
    db.add(session)
    db.flush()
    return session.id, setup["students"][0]["id"]


def test_only_one_pending_candidate_per_student(db, setup):  # noqa: F811
    session_id, student_id = _session_and_student(db, setup)
    db.add(RecognitionCandidate(attendance_session_id=session_id, student_id=student_id, similarity=0.4))
    db.flush()
    db.add(RecognitionCandidate(attendance_session_id=session_id, student_id=student_id, similarity=0.41))
    with pytest.raises(IntegrityError):
        db.flush()
    db.rollback()


def test_new_pending_allowed_after_decision(db, setup):  # noqa: F811
    session_id, student_id = _session_and_student(db, setup)
    db.add(RecognitionCandidate(
        attendance_session_id=session_id, student_id=student_id, similarity=0.4, status=CandidateStatus.REJECTED
    ))
    db.add(RecognitionCandidate(attendance_session_id=session_id, student_id=student_id, similarity=0.42))
    db.commit()
    candidate = db.query(RecognitionCandidate).filter_by(status=CandidateStatus.PENDING).one()
    assert candidate.seen_count == 1 and candidate.detected_at is not None
    assert isinstance(candidate.student, Student)


def test_downgrade_and_upgrade_roundtrip():
    url = make_url(TEST_DATABASE_URL).set(database="faceattend_roundtrip_test").render_as_string(hide_password=False)
    drop_database(url)
    ensure_database(url)
    try:
        run_migrations(url)
        config = _alembic_config(url)
        command.downgrade(config, "0003")
        engine = create_engine(url)
        try:
            assert "recognition_candidates" not in inspect(engine).get_table_names()
        finally:
            engine.dispose()
        command.upgrade(config, "head")
        engine = create_engine(url)
        try:
            assert "recognition_candidates" in inspect(engine).get_table_names()
        finally:
            engine.dispose()
    finally:
        drop_database(url)
