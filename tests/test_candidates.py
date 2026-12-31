import threading
from datetime import timedelta

import pytest
from sqlalchemy import func, select, update

from app.database.connection import SessionLocal
from app.face.engine import FaceAnalysis
from app.face.matcher import Decision, Match
from app.models import AttendanceRecord, FaceEnrollment, RecognitionCandidate, User
from app.models.enums import AttendanceStatus, CandidateStatus, FaceEnrollmentStatus, RecognitionMethod
from app.services import attendance_service, recognition_service
from app.services.recognition_service import CandidateError, apply_matches
from tests.recognition_helpers import active_session, enroll, student_vector, teacher_user_id, wait_until_blocked
from tests.test_attendance import setup  # noqa: F401  (fixture)

BASE_URL = "/api/v1/attendance/sessions/{}/candidates"


@pytest.fixture
def ctx(db, setup):  # noqa: F811
    ids = [s["id"] for s in setup["students"]]
    for i, sid in enumerate(ids):
        enroll(db, sid, [student_vector(i)])
    session = active_session(db, setup)
    actor = teacher_user_id(db)
    [outcome] = apply_matches(
        db, session.id, actor, [FaceAnalysis((0, 0, 100, 100), 0.9, student_vector(0))],
        [Match(ids[0], 0.42, Decision.REVIEW)],
    )
    return {
        "ids": ids, "session": session, "actor": actor, "candidate_id": outcome.candidate_id,
        "h": setup["teacher_headers"], "setup": setup,
    }


def url(ctx, suffix=""):
    return BASE_URL.format(ctx["session"].id) + suffix


def approve(client, ctx, headers=None):
    return client.post(url(ctx, f"/{ctx['candidate_id']}/approve"), headers=headers or ctx["h"])


def test_list_and_detail(client, ctx):
    listing = client.get(url(ctx), headers=ctx["h"])
    assert listing.status_code == 200
    [item] = listing.json()
    assert item["status"] == "pending" and item["student"]["student_number"] == "N0"
    assert item["similarity"] == pytest.approx(0.42)
    detail = client.get(url(ctx, f"/{ctx['candidate_id']}"), headers=ctx["h"])
    assert detail.status_code == 200 and detail.json()["id"] == ctx["candidate_id"]
    assert client.get(url(ctx, "/99999"), headers=ctx["h"]).status_code == 404


@pytest.mark.security
def test_other_teacher_and_student_forbidden(client, ctx, make_teacher, make_student_account):
    _, other_headers = make_teacher("baskahoca")
    _, student_headers = make_student_account("ogr", "Z1")
    for headers in (other_headers, student_headers):
        assert client.get(url(ctx), headers=headers).status_code == 403
        assert approve(client, ctx, headers).status_code == 403
        assert client.post(url(ctx, f"/{ctx['candidate_id']}/reject"), headers=headers).status_code == 403


def test_approve_records_attendance_with_reviewer(client, db, ctx):
    response = approve(client, ctx)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "approved" and body["decided_by"] == ctx["actor"]
    record = db.get(AttendanceRecord, body["attendance_record_id"])
    assert record.recognition_method == RecognitionMethod.FACE
    assert record.confidence == pytest.approx(0.42)
    assert record.reviewed_by == ctx["actor"]


def test_approve_uses_detection_time_for_late(client, db, ctx):
    started = ctx["session"].start_time
    db.execute(update(type(ctx["session"])).where(type(ctx["session"]).id == ctx["session"].id)
               .values(start_time=started - timedelta(minutes=30)))
    db.execute(update(RecognitionCandidate).values(detected_at=started - timedelta(minutes=25)))
    db.commit()
    body = approve(client, ctx).json()
    assert db.get(AttendanceRecord, body["attendance_record_id"]).attendance_status == "present"


def test_double_approve_conflict(client, ctx):
    assert approve(client, ctx).status_code == 200
    assert approve(client, ctx).status_code == 409


def test_reject_then_approve_conflict(client, db, ctx):
    response = client.post(url(ctx, f"/{ctx['candidate_id']}/reject"), headers=ctx["h"])
    assert response.status_code == 200
    assert response.json()["status"] == "rejected" and response.json()["decided_at"] is not None
    assert approve(client, ctx).status_code == 409
    assert db.scalar(select(func.count()).select_from(AttendanceRecord)) == 0


def test_approve_when_already_recorded_supersedes(client, db, ctx):
    response = client.post(
        f"/api/v1/attendance/sessions/{ctx['session'].id}/records",
        json={"student_id": ctx["ids"][0], "attendance_status": "present"}, headers=ctx["h"],
    )
    assert response.status_code in (200, 201), response.text
    body = approve(client, ctx)
    assert body.status_code == 200 and body.json()["status"] == "superseded"
    assert db.scalar(select(func.count()).select_from(AttendanceRecord)) == 1


def record_manually(client, ctx, student_id):
    return client.post(
        f"/api/v1/attendance/sessions/{ctx['session'].id}/records", json={"student_id": student_id}, headers=ctx["h"]
    )


def test_manual_record_supersedes_pending_candidate_and_session_can_end(client, db, ctx):
    created = record_manually(client, ctx, ctx["ids"][0])
    assert created.status_code == 201, created.text
    candidate = db.get(RecognitionCandidate, ctx["candidate_id"], populate_existing=True)
    assert candidate.status == CandidateStatus.SUPERSEDED
    assert candidate.attendance_record_id == created.json()["id"] and candidate.decided_at is not None
    assert candidate.decided_by == ctx["actor"]  # adayı elle kayıtla kapatan öğretmen
    ended = client.post(f"/api/v1/attendance/sessions/{ctx['session'].id}/end", headers=ctx["h"])
    assert ended.status_code == 200, ended.text
    assert ended.json()["expired_candidates"] == 0


def test_manual_record_closes_candidate_even_if_record_already_exists(client, db, ctx):
    """Eski sürümden kalan durum: öğrencinin hem kaydı hem bekleyen adayı var."""
    existing = AttendanceRecord(
        student_id=ctx["ids"][0], attendance_session_id=ctx["session"].id,
        attendance_status=AttendanceStatus.PRESENT, recognition_method=RecognitionMethod.MANUAL,
    )
    db.add(existing)
    db.commit()
    response = record_manually(client, ctx, ctx["ids"][0])
    assert response.status_code == 200 and response.json()["created"] is False
    candidate = db.get(RecognitionCandidate, ctx["candidate_id"], populate_existing=True)
    assert candidate.status == CandidateStatus.SUPERSEDED and candidate.attendance_record_id == existing.id


def test_manual_record_and_candidate_are_saved_together(client, db, ctx, monkeypatch):
    """Aday kapatılamazsa kayıt da yazılmamalı (tek işlem)."""
    def fail(*args, **kwargs):
        raise RuntimeError("aday kapatılamadı")

    monkeypatch.setattr(recognition_service, "supersede_pending", fail)
    with pytest.raises(RuntimeError, match="aday kapatılamadı"):
        record_manually(client, ctx, ctx["ids"][0])
    assert db.scalar(select(func.count()).select_from(AttendanceRecord)) == 0


def test_manual_record_leaves_other_students_candidates_pending(client, db, ctx):
    assert record_manually(client, ctx, ctx["ids"][1]).status_code == 201
    candidate = db.get(RecognitionCandidate, ctx["candidate_id"], populate_existing=True)
    assert candidate.status == CandidateStatus.PENDING


def test_manual_record_waits_for_inflight_recognition_and_supersedes_its_candidate(client, db, ctx):
    """Elle kayıt sırasında işlenen kare aday açarsa, o aday da beklemede kalmamalı."""
    session_id, student_id = ctx["session"].id, ctx["ids"][1]
    with SessionLocal() as holder:
        # Tanıma işlemi gibi: oturum satırını kilitle, aday ekle, henüz commit etme.
        recognition_service.lock_session(holder, session_id)
        holder.add(RecognitionCandidate(attendance_session_id=session_id, student_id=student_id, similarity=0.4))
        holder.flush()
        result = {}
        thread = threading.Thread(target=lambda: result.update(r=record_manually(client, ctx, student_id)))
        thread.start()
        assert wait_until_blocked(thread), "elle kayıt, işlenen kareyi beklemedi"
        holder.commit()
    thread.join(timeout=30)
    assert result["r"].status_code == 201, result["r"].text
    candidate = db.scalar(select(RecognitionCandidate).where(RecognitionCandidate.student_id == student_id))
    assert candidate.status == CandidateStatus.SUPERSEDED


def test_approve_waits_for_inflight_recognition_without_deadlock(client, db, ctx):
    """Tanıma önce kaydı sonra adayı, onay önce adayı sonra kaydı kilitler: onay, oturum kilidinde beklemeli."""
    from app.models import AttendanceSession

    session_id, student_id = ctx["session"].id, ctx["ids"][0]
    with SessionLocal() as holder:
        # Yüksek puanlı kare gibi: oturumu kilitle, kaydı yaz, adayı sonra kapat.
        recognition_service.lock_session(holder, session_id)
        result = attendance_service.record_attendance(
            holder, holder.get(AttendanceSession, session_id), student_id, AttendanceStatus.PRESENT,
            RecognitionMethod.FACE, holder.get(User, ctx["actor"]), confidence=0.8, commit=False,
        )
        response = {}
        thread = threading.Thread(target=lambda: response.update(r=approve(client, ctx)))
        thread.start()
        assert wait_until_blocked(thread), "onay, işlenen kareyi beklemedi"
        recognition_service.supersede_pending(holder, session_id, student_id, result.record.id)
        holder.commit()
    thread.join(timeout=30)
    assert response["r"].status_code == 200 and response["r"].json()["status"] == "superseded"
    assert db.scalar(select(func.count()).select_from(AttendanceRecord)) == 1


def test_approve_requires_active_enrollment(client, db, ctx):
    db.execute(update(FaceEnrollment).values(enrollment_status=FaceEnrollmentStatus.REVOKED))
    db.commit()
    assert approve(client, ctx).status_code == 409


def test_approve_requires_open_session(client, db, ctx):
    assert client.post(url(ctx).replace("/candidates", "/end") + "?force=true", headers=ctx["h"]).status_code == 200
    assert approve(client, ctx).status_code == 409
    assert db.scalar(select(func.count()).select_from(AttendanceRecord).where(
        AttendanceRecord.recognition_method == RecognitionMethod.FACE)) == 0


def test_concurrent_approvals_only_one_wins(db, ctx):
    barrier = threading.Barrier(2)
    outcomes, errors = [], []

    def worker():
        with SessionLocal() as session:
            user = session.get(User, ctx["actor"])
            barrier.wait()
            try:
                outcomes.append(recognition_service.approve_candidate(session, ctx["candidate_id"], user).status)
            except CandidateError as error:
                outcomes.append(error.status_code)
            except Exception as error:  # pragma: no cover
                errors.append(error)

    threads = [threading.Thread(target=worker) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
    assert not errors
    assert sorted(map(str, outcomes)) == ["409", "approved"]
    assert db.scalar(select(func.count()).select_from(AttendanceRecord)) == 1


def test_end_blocked_with_pending_candidates(client, ctx):
    response = client.post(f"/api/v1/attendance/sessions/{ctx['session'].id}/end", headers=ctx["h"])
    assert response.status_code == 409
    assert "1 aday" in response.json()["detail"]


def test_end_force_expires_candidates(client, db, ctx):
    response = client.post(f"/api/v1/attendance/sessions/{ctx['session'].id}/end?force=true", headers=ctx["h"])
    assert response.status_code == 200, response.text
    assert response.json()["expired_candidates"] == 1
    candidate = db.get(RecognitionCandidate, ctx["candidate_id"])
    db.refresh(candidate)
    assert candidate.status == CandidateStatus.EXPIRED
    record = db.scalar(select(AttendanceRecord).where(AttendanceRecord.student_id == ctx["ids"][0]))
    assert record.attendance_status == "absent" and record.recognition_method == RecognitionMethod.SYSTEM


def test_end_without_candidates_unchanged(client, setup):  # noqa: F811
    h = setup["teacher_headers"]
    session = client.post(
        "/api/v1/attendance/sessions",
        json={"course_id": setup["course"]["id"], "classroom_id": setup["room"]["id"]}, headers=h,
    ).json()
    client.post(f"/api/v1/attendance/sessions/{session['id']}/start", headers=h)
    response = client.post(f"/api/v1/attendance/sessions/{session['id']}/end", headers=h)
    assert response.status_code == 200
    assert response.json()["expired_candidates"] == 0 and response.json()["marked_absent"] == 3


def test_end_waits_for_inflight_recognition_and_sees_its_candidate(client, db, ctx):
    """İnceleme bulgusu I1: bitirme isteği, işlenmekte olan bir tanıma işlemini beklemeli ve onun açtığı
    adayı görmeli; aksi halde aday bitmiş oturumda sonsuza dek 'pending' kalıyordu."""
    from app.models import AttendanceSession

    client.post(url(ctx, f"/{ctx['candidate_id']}/reject"), headers=ctx["h"])  # mevcut adayı kapat
    holder = SessionLocal()
    try:
        # Tanıma işlemi gibi: oturum satırını paylaşımlı kilitle, aday ekle, henüz commit etme.
        holder.scalar(select(AttendanceSession).where(AttendanceSession.id == ctx["session"].id).with_for_update(read=True))
        holder.add(RecognitionCandidate(
            attendance_session_id=ctx["session"].id, student_id=ctx["ids"][1], similarity=0.4
        ))
        holder.flush()
        result = {}
        thread = threading.Thread(target=lambda: result.update(
            r=client.post(f"/api/v1/attendance/sessions/{ctx['session'].id}/end", headers=ctx["h"])
        ))
        thread.start()
        thread.join(timeout=1.0)
        holder.commit()
    finally:
        holder.close()
    thread.join(timeout=30)
    assert result["r"].status_code == 409, result["r"].text


def test_concurrent_approve_and_force_end_is_consistent(client, db, ctx):
    """Onay ve zorla bitirme aynı anda: kilitlenme (deadlock) veya 500 olmamalı; sonuç tutarlı olmalı."""
    barrier = threading.Barrier(2)
    results = {}
    approve_url = url(ctx, f"/{ctx['candidate_id']}/approve")  # ORM nesnesine iş parçacıklarından dokunma
    end_url = f"/api/v1/attendance/sessions/{ctx['session'].id}/end?force=true"

    def approver():
        barrier.wait()
        results["approve"] = client.post(approve_url, headers=ctx["h"]).status_code

    def ender():
        barrier.wait()
        results["end"] = client.post(end_url, headers=ctx["h"]).status_code

    threads = [threading.Thread(target=approver), threading.Thread(target=ender)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
    assert results["end"] == 200
    candidate = db.get(RecognitionCandidate, ctx["candidate_id"])
    db.refresh(candidate)
    record = db.scalar(select(AttendanceRecord).where(AttendanceRecord.student_id == ctx["ids"][0]))
    if results["approve"] == 200:
        assert candidate.status == CandidateStatus.APPROVED and record.recognition_method == RecognitionMethod.FACE
    else:
        assert results["approve"] == 409
        assert candidate.status == CandidateStatus.EXPIRED and record.recognition_method == RecognitionMethod.SYSTEM
