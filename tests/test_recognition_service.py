import threading

import numpy as np

import pytest
from cryptography.fernet import Fernet
from sqlalchemy import delete, func, select

from app.database.connection import SessionLocal
from app.face.crypto import EmbeddingCipher
from app.face.engine import FaceAnalysis
from app.face.matcher import Decision, Gallery, Match, match_faces
from app.models import AttendanceRecord, CourseEnrollment, FaceEnrollment, RecognitionCandidate
from app.models.enums import AttendanceSessionStatus, CandidateStatus, FaceEnrollmentStatus, RecognitionMethod
from app.services import recognition_service
from app.services.recognition_service import SessionClosed, apply_matches, load_gallery
from tests.recognition_helpers import active_session, enroll, student_vector, teacher_user_id, wait_until_blocked
from tests.test_attendance import setup  # noqa: F401  (fixture)

BOX = (10, 20, 120, 120)


def face(index: int = 0) -> FaceAnalysis:
    return FaceAnalysis(BOX, 0.93, student_vector(index))


def rec(student_id: int, similarity: float = 0.71) -> Match:
    return Match(student_id, similarity, Decision.RECORD)


def review(student_id: int, similarity: float = 0.41) -> Match:
    return Match(student_id, similarity, Decision.REVIEW)


@pytest.fixture
def ctx(db, setup):  # noqa: F811
    ids = [s["id"] for s in setup["students"]]
    for i, sid in enumerate(ids):
        enroll(db, sid, [student_vector(i)])
    return {"ids": ids, "session": active_session(db, setup), "actor": teacher_user_id(db), "setup": setup}


def count(db, model) -> int:
    return db.scalar(select(func.count()).select_from(model))


def test_high_match_records_with_face_method_and_confidence(db, ctx):
    [outcome] = apply_matches(db, ctx["session"].id, ctx["actor"], [face()], [rec(ctx["ids"][0])])
    assert outcome.result == "recognized_and_recorded"
    record = db.get(AttendanceRecord, outcome.record_id)
    assert record.recognition_method == RecognitionMethod.FACE
    assert record.confidence == pytest.approx(0.71)
    assert outcome.attendance_status == "present"
    message = outcome.to_message()
    assert message["student"]["student_number"] == "N0"
    assert message["similarity"] == pytest.approx(0.71)
    assert "embedding" not in message


def test_perfect_match_with_rounding_error_is_recorded(db, ctx):
    """Puan 1'i yuvarlama kadar aşınca kayıt, veritabanındaki 0-1 kuralına takılmamalı."""
    sid = ctx["ids"][0]
    rounded_up = student_vector(0) * np.nextafter(np.float32(1), np.float32(2))
    matches = match_faces(Gallery.from_samples({sid: [student_vector(0)]}), [rounded_up], 0.363, 0.5)
    [outcome] = apply_matches(db, ctx["session"].id, ctx["actor"], [face()], matches)
    assert outcome.result == "recognized_and_recorded"
    assert db.get(AttendanceRecord, outcome.record_id).confidence == 1.0


def test_high_match_is_late_after_threshold(db, setup):  # noqa: F811
    sid = setup["students"][0]["id"]
    enroll(db, sid, [student_vector(0)])
    session = active_session(db, setup, minutes_ago=20)
    [outcome] = apply_matches(db, session.id, teacher_user_id(db), [face()], [rec(sid)])
    assert outcome.attendance_status == "late"


def test_second_high_match_is_duplicate(db, ctx):
    sid = ctx["ids"][0]
    [first] = apply_matches(db, ctx["session"].id, ctx["actor"], [face()], [rec(sid)])
    [second] = apply_matches(db, ctx["session"].id, ctx["actor"], [face()], [rec(sid, 0.9)])
    assert second.result == "duplicate_attendance"
    assert second.record_id == first.record_id
    assert count(db, AttendanceRecord) == 1


def test_borderline_creates_single_pending_candidate(db, ctx):
    sid = ctx["ids"][1]
    [first] = apply_matches(db, ctx["session"].id, ctx["actor"], [face(1)], [review(sid, 0.40)])
    [second] = apply_matches(db, ctx["session"].id, ctx["actor"], [face(1)], [review(sid, 0.45)])
    assert first.result == second.result == "pending_review"
    assert first.candidate_id == second.candidate_id
    candidate = db.get(RecognitionCandidate, first.candidate_id)
    db.refresh(candidate)
    assert candidate.seen_count == 2
    assert candidate.similarity == pytest.approx(0.45)
    assert count(db, AttendanceRecord) == 0


def test_borderline_after_record_is_duplicate(db, ctx):
    sid = ctx["ids"][0]
    apply_matches(db, ctx["session"].id, ctx["actor"], [face()], [rec(sid)])
    [outcome] = apply_matches(db, ctx["session"].id, ctx["actor"], [face()], [review(sid)])
    assert outcome.result == "duplicate_attendance"
    assert count(db, RecognitionCandidate) == 0


def test_high_match_supersedes_pending_candidate(db, ctx):
    sid = ctx["ids"][1]
    [pending] = apply_matches(db, ctx["session"].id, ctx["actor"], [face(1)], [review(sid)])
    [recorded] = apply_matches(db, ctx["session"].id, ctx["actor"], [face(1)], [rec(sid)])
    candidate = db.get(RecognitionCandidate, pending.candidate_id)
    db.refresh(candidate)
    assert candidate.status == CandidateStatus.SUPERSEDED
    assert candidate.attendance_record_id == recorded.record_id


def test_unknown_creates_nothing(db, ctx):
    [outcome] = apply_matches(db, ctx["session"].id, ctx["actor"], [face()], [Match(None, None, Decision.UNKNOWN)])
    assert outcome.result == "unknown_face"
    assert outcome.to_message() == {"result": "unknown_face", "box": list(BOX), "detection_score": 0.93}
    assert count(db, AttendanceRecord) == 0 and count(db, RecognitionCandidate) == 0


def test_multiple_faces_processed_independently(db, ctx):
    a, b, c = ctx["ids"]
    outcomes = apply_matches(
        db, ctx["session"].id, ctx["actor"], [face(0), face(1), face(2)],
        [rec(a), review(b), Match(None, None, Decision.UNKNOWN)],
    )
    assert [o.result for o in outcomes] == ["recognized_and_recorded", "pending_review", "unknown_face"]


@pytest.mark.security
def test_revoked_enrollment_not_recorded(db, ctx):
    sid = ctx["ids"][0]
    enrollment = db.scalar(select(FaceEnrollment).where(FaceEnrollment.student_id == sid))
    enrollment.enrollment_status = FaceEnrollmentStatus.REVOKED
    db.commit()
    [outcome] = apply_matches(db, ctx["session"].id, ctx["actor"], [face()], [rec(sid)])
    assert outcome.result == "unknown_face"
    [outcome] = apply_matches(db, ctx["session"].id, ctx["actor"], [face()], [review(sid)])
    assert outcome.result == "unknown_face"
    assert count(db, AttendanceRecord) == 0 and count(db, RecognitionCandidate) == 0


@pytest.mark.security
def test_student_removed_from_course_not_recorded(db, ctx):
    sid = ctx["ids"][0]
    db.execute(delete(CourseEnrollment).where(CourseEnrollment.student_id == sid))
    db.commit()
    [outcome] = apply_matches(db, ctx["session"].id, ctx["actor"], [face()], [rec(sid)])
    assert outcome.result == "unknown_face"
    [outcome] = apply_matches(db, ctx["session"].id, ctx["actor"], [face()], [review(sid)])
    assert outcome.result == "unknown_face"
    assert count(db, AttendanceRecord) == 0 and count(db, RecognitionCandidate) == 0


def test_gallery_contains_only_active_course_enrollments(db, setup):  # noqa: F811
    a, b, c = [s["id"] for s in setup["students"]]
    enroll(db, a, [student_vector(0), student_vector(5)])
    enroll(db, b, [student_vector(1)], status=FaceEnrollmentStatus.PENDING)
    enroll(db, setup["outsider"]["id"], [student_vector(3)])
    gallery = load_gallery(db, setup["course"]["id"])
    assert len(gallery) == 1
    assert sorted(set(gallery.owners.tolist())) == [a]


@pytest.mark.security
def test_undecryptable_enrollment_skipped_in_gallery(db, setup, caplog):  # noqa: F811
    a, b, _ = [s["id"] for s in setup["students"]]
    enroll(db, a, [student_vector(0)])
    other = EmbeddingCipher(Fernet.generate_key().decode())
    enrollment = enroll(db, b, [student_vector(1)])
    enrollment.encrypted_face_representation = other.encrypt([student_vector(1)], "x")
    db.commit()
    gallery = load_gallery(db, setup["course"]["id"])
    assert sorted(set(gallery.owners.tolist())) == [a]
    assert f"student_id={b}" in caplog.text


def test_ended_session_raises_session_closed(db, ctx):
    ctx["session"].status = AttendanceSessionStatus.ENDED
    db.commit()
    with pytest.raises(SessionClosed):
        apply_matches(db, ctx["session"].id, ctx["actor"], [face()], [rec(ctx["ids"][0])])
    assert count(db, AttendanceRecord) == 0


def _run_concurrently(fn_a, fn_b):
    barrier = threading.Barrier(2)
    results, errors = [None, None], []

    def worker(index, fn):
        try:
            with SessionLocal() as session:
                barrier.wait()
                results[index] = fn(session)
        except Exception as error:  # pragma: no cover - testte görünür olsun
            errors.append(error)

    threads = [threading.Thread(target=worker, args=(0, fn_a)), threading.Thread(target=worker, args=(1, fn_b))]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
    assert not errors, errors
    return results


def test_concurrent_recognition_creates_single_record(db, ctx):
    sid, session_id, actor = ctx["ids"][0], ctx["session"].id, ctx["actor"]
    call = lambda s: apply_matches(s, session_id, actor, [face()], [rec(sid)])[0].result  # noqa: E731
    results = _run_concurrently(call, call)
    assert sorted(results) == ["duplicate_attendance", "recognized_and_recorded"]
    assert count(db, AttendanceRecord) == 1


def test_concurrent_borderline_creates_single_candidate(db, ctx):
    sid, session_id, actor = ctx["ids"][1], ctx["session"].id, ctx["actor"]
    call = lambda s: apply_matches(s, session_id, actor, [face(1)], [review(sid)])[0].candidate_id  # noqa: E731
    first, second = _run_concurrently(call, call)
    assert first == second
    candidate = db.scalar(select(RecognitionCandidate))
    assert candidate.seen_count == 2
    assert count(db, RecognitionCandidate) == 1


@pytest.fixture
def two_cameras(ctx, monkeypatch):
    """İki kameranın karelerini iç içe işler: ilk kare, ilk yüzünü işledikten sonra ikinci kare beklerken durur."""
    original, reached, gate = recognition_service._apply_one, threading.Event(), threading.Event()

    def pause_after_first_face(*args):
        outcome = original(*args)
        if not reached.is_set():
            reached.set()
            assert gate.wait(30), "kapı açılmadı"
        return outcome

    monkeypatch.setattr(recognition_service, "_apply_one", pause_after_first_face)
    session_id, actor, results = ctx["session"].id, ctx["actor"], {}

    def process(name, matches):
        with SessionLocal() as session:
            results[name] = [o.result for o in apply_matches(session, session_id, actor, [face()] * len(matches), matches)]

    def run(first, second):
        threads = [threading.Thread(target=process, args=("first", first)),
                   threading.Thread(target=process, args=("second", second))]
        try:
            threads[0].start()
            assert reached.wait(15)
            threads[1].start()
            assert wait_until_blocked(threads[1]), "ikinci kare, ilk karenin bitmesini beklemedi"
        finally:
            gate.set()
            for thread in threads:
                if thread.ident is not None:
                    thread.join(timeout=30)
        return results

    return run


def test_two_cameras_seeing_same_students_in_opposite_order_do_not_deadlock(db, ctx, two_cameras):
    a, b, _ = ctx["ids"]
    results = two_cameras([rec(a), rec(b)], [rec(b), rec(a)])
    assert results == {"first": ["recognized_and_recorded"] * 2, "second": ["duplicate_attendance"] * 2}
    assert count(db, AttendanceRecord) == 2


def test_second_camera_does_not_leave_candidate_for_recorded_student(db, ctx, two_cameras):
    sid = ctx["ids"][0]
    results = two_cameras([rec(sid)], [review(sid)])
    assert results == {"first": ["recognized_and_recorded"], "second": ["duplicate_attendance"]}
    assert count(db, RecognitionCandidate) == 0


def test_outcome_to_message_shapes():
    assert recognition_service.RESULT_TYPES == {
        "recognized_and_recorded", "pending_review", "unknown_face", "duplicate_attendance",
    }


def test_rejected_candidate_is_not_reopened_by_borderline(db, ctx):
    """İnceleme bulgusu I2: öğretmen reddettikten sonra kamera aynı öğrenci için yeni aday açmamalı."""
    from app.models import User

    sid = ctx["ids"][1]
    [first] = apply_matches(db, ctx["session"].id, ctx["actor"], [face(1)], [review(sid)])
    recognition_service.reject_candidate(db, first.candidate_id, db.get(User, ctx["actor"]))
    [again] = apply_matches(db, ctx["session"].id, ctx["actor"], [face(1)], [review(sid, 0.45)])
    assert again.result == "unknown_face"
    assert count(db, RecognitionCandidate) == 1


def test_high_match_still_records_after_rejection(db, ctx):
    from app.models import User

    sid = ctx["ids"][1]
    [first] = apply_matches(db, ctx["session"].id, ctx["actor"], [face(1)], [review(sid)])
    recognition_service.reject_candidate(db, first.candidate_id, db.get(User, ctx["actor"]))
    [high] = apply_matches(db, ctx["session"].id, ctx["actor"], [face(1)], [rec(sid)])
    assert high.result == "recognized_and_recorded"


@pytest.mark.security
def test_malformed_representation_does_not_break_course_gallery(db, setup):  # noqa: F811
    """M4: tek bir bozuk yüz temsili (yanlış boyut / NaN) bütün dersin galerisini bozmamalı."""
    import numpy as np

    a, b, c = [s["id"] for s in setup["students"]]
    enroll(db, a, [student_vector(0)])
    enroll(db, b, [np.ones(64, dtype=np.float32)])  # yanlış boyut
    enroll(db, c, [np.full(128, np.nan, dtype=np.float32), student_vector(2)])  # bir örnek bozuk
    gallery = load_gallery(db, setup["course"]["id"])
    assert sorted(set(gallery.owners.tolist())) == [a, c]
    assert gallery.matrix.shape == (2, 128)


def test_undecryptable_warning_logged_once_per_student(db, setup, caplog):  # noqa: F811
    """M5: galeri her yenilendiğinde aynı uyarı tekrar tekrar WARNING olarak basılmamalı."""
    import logging

    a, b, _ = [s["id"] for s in setup["students"]]
    enrollment = enroll(db, b, [student_vector(1)])
    enrollment.encrypted_face_representation = EmbeddingCipher(Fernet.generate_key().decode()).encrypt(
        [student_vector(1)], "x"
    )
    enroll(db, a, [np.ones(64, dtype=np.float32)])  # farklı bir sorun: ayrı uyarı
    db.commit()
    caplog.set_level(logging.DEBUG, logger="faceattend.recognition")
    for _ in range(3):
        load_gallery(db, setup["course"]["id"])
    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 2  # her kayıt/sorun için bir kez
    assert {r.args[0] for r in warnings} == {a, b}
    assert sum(1 for r in caplog.records if r.levelno == logging.DEBUG) == 4  # tekrarlar gizlenmedi, DEBUG'da
