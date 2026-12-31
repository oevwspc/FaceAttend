import threading
from datetime import timedelta

import pytest

from sqlalchemy import event, func, select

from app.models import AttendanceRecord, AttendanceSession, AuditLog
from app.models.enums import AttendanceSessionStatus, AttendanceStatus, RecognitionMethod
from app.database.connection import SessionLocal, engine
from app.services import attendance_service, recognition_service


@pytest.fixture
def setup(client, db, admin_headers, make_teacher):
    """Öğretmenli bir ders, derslik ve derse kayıtlı 3 öğrenci (+1 kayıtsız) oluşturur."""
    teacher, teacher_headers = make_teacher("hoca")

    def post(path, payload):
        response = client.post(path, json=payload, headers=admin_headers)
        assert response.status_code in (200, 201), response.text
        return response.json()

    course = post("/api/v1/courses", {"course_name": "Ağlar", "course_code": "BIL301", "teacher_id": teacher.id})
    room = post("/api/v1/classrooms", {"classroom_name": "B-201", "capacity": 40})
    students = [post("/api/v1/students", {"full_name": f"Öğrenci {i}", "student_number": f"N{i}"}) for i in range(3)]
    outsider = post("/api/v1/students", {"full_name": "Kayıtsız Öğrenci", "student_number": "X1"})
    post(f"/api/v1/courses/{course['id']}/students", {"student_ids": [s["id"] for s in students]})
    return {
        "course": course,
        "room": room,
        "students": students,
        "outsider": outsider,
        "teacher_headers": teacher_headers,
        "admin_headers": admin_headers,
    }


def create_session(client, setup, headers=None):
    response = client.post(
        "/api/v1/attendance/sessions",
        json={"course_id": setup["course"]["id"], "classroom_id": setup["room"]["id"]},
        headers=headers or setup["teacher_headers"],
    )
    assert response.status_code == 201, response.text
    return response.json()


def start(client, setup, session_id):
    response = client.post(f"/api/v1/attendance/sessions/{session_id}/start", headers=setup["teacher_headers"])
    assert response.status_code == 200, response.text
    return response.json()


def test_session_lifecycle(client, setup):
    h = setup["teacher_headers"]
    session = create_session(client, setup)
    assert session["status"] == "planned"
    assert session["counts"]["enrolled"] == 3
    assert session["course_code"] == "BIL301"

    assert client.post(f"/api/v1/attendance/sessions/{session['id']}/end", headers=h).status_code == 409
    started = start(client, setup, session["id"])
    assert started["status"] == "active"
    assert started["start_time"] is not None
    assert client.post(f"/api/v1/attendance/sessions/{session['id']}/start", headers=h).status_code == 409
    assert client.delete(f"/api/v1/attendance/sessions/{session['id']}", headers=h).status_code == 409

    ended = client.post(f"/api/v1/attendance/sessions/{session['id']}/end", headers=h)
    assert ended.status_code == 200
    assert ended.json()["status"] == "ended"
    assert ended.json()["marked_absent"] == 3
    assert ended.json()["counts"]["absent"] == 3


def test_only_one_active_session_per_course_and_classroom(client, setup):
    first = create_session(client, setup)
    second = create_session(client, setup)
    start(client, setup, first["id"])
    response = client.post(f"/api/v1/attendance/sessions/{second['id']}/start", headers=setup["teacher_headers"])
    assert response.status_code == 409


def test_planned_session_can_be_deleted(client, setup):
    session = create_session(client, setup)
    assert client.delete(f"/api/v1/attendance/sessions/{session['id']}", headers=setup["teacher_headers"]).status_code == 204
    assert client.get(f"/api/v1/attendance/sessions/{session['id']}", headers=setup["teacher_headers"]).status_code == 404


def test_session_permissions(client, setup, make_teacher, make_student_account):
    _, other_teacher = make_teacher("baska")
    student, student_headers = make_student_account("ogr", "S9")
    payload = {"course_id": setup["course"]["id"], "classroom_id": setup["room"]["id"]}

    assert client.post("/api/v1/attendance/sessions", json=payload, headers=other_teacher).status_code == 403
    assert client.post("/api/v1/attendance/sessions", json=payload, headers=student_headers).status_code == 403
    assert client.post("/api/v1/attendance/sessions", json={**payload, "classroom_id": 999}, headers=setup["teacher_headers"]).status_code == 404
    assert create_session(client, setup, headers=setup["admin_headers"])["created_by"] is not None

    session = create_session(client, setup)
    assert client.post(f"/api/v1/attendance/sessions/{session['id']}/start", headers=other_teacher).status_code == 403
    assert client.get(f"/api/v1/attendance/sessions/{session['id']}", headers=other_teacher).status_code == 403
    assert client.get("/api/v1/attendance/sessions", headers=other_teacher).json() == []


def test_manual_record_and_duplicate_prevention(client, db, setup):
    h = setup["teacher_headers"]
    session = create_session(client, setup)
    student_id = setup["students"][0]["id"]
    path = f"/api/v1/attendance/sessions/{session['id']}/records"

    # Planlanmış (başlamamış) oturuma kayıt alınamaz
    assert client.post(path, json={"student_id": student_id}, headers=h).status_code == 409
    start(client, setup, session["id"])

    first = client.post(path, json={"student_id": student_id}, headers=h)
    assert first.status_code == 201
    assert first.json()["created"] is True
    assert first.json()["recognition_method"] == "manual"
    assert first.json()["reviewed_by"] is not None

    again = client.post(path, json={"student_id": student_id, "attendance_status": "late"}, headers=h)
    assert again.status_code == 200
    assert again.json()["created"] is False
    assert again.json()["id"] == first.json()["id"]
    assert again.json()["attendance_status"] == "present"  # mevcut kayıt değişmedi

    assert db.query(AttendanceRecord).filter_by(student_id=student_id).count() == 1


def test_record_rejects_unenrolled_and_unknown_students(client, setup):
    session = create_session(client, setup)
    start(client, setup, session["id"])
    path = f"/api/v1/attendance/sessions/{session['id']}/records"
    outsider = client.post(path, json={"student_id": setup["outsider"]["id"]}, headers=setup["teacher_headers"])
    assert outsider.status_code == 400
    assert "kayıtlı değil" in outsider.json()["detail"]
    assert client.post(path, json={"student_id": 9999}, headers=setup["teacher_headers"]).status_code == 404


def test_database_blocks_duplicate_records(db, setup):
    """API dışında (ör. eşzamanlı istekler) bile aynı öğrenci/oturum için ikinci kayıt oluşturulamaz."""
    from sqlalchemy.exc import IntegrityError

    session = AttendanceSession(course_id=setup["course"]["id"], classroom_id=setup["room"]["id"])
    db.add(session)
    db.flush()
    kwargs = dict(
        student_id=setup["students"][0]["id"],
        attendance_session_id=session.id,
        attendance_status=AttendanceStatus.PRESENT,
        recognition_method=RecognitionMethod.FACE,
    )
    db.add(AttendanceRecord(**kwargs))
    db.flush()
    db.add(AttendanceRecord(**kwargs))
    with pytest.raises(IntegrityError):
        db.flush()
    db.rollback()


def test_service_returns_existing_record_for_face_recognition(db, setup):
    session = AttendanceSession(
        course_id=setup["course"]["id"],
        classroom_id=setup["room"]["id"],
        status=AttendanceSessionStatus.ACTIVE,
        start_time=attendance_service.now(),
    )
    db.add(session)
    db.commit()
    student_id = setup["students"][1]["id"]

    first = attendance_service.record_attendance(
        db, session, student_id, AttendanceStatus.PRESENT, RecognitionMethod.FACE, None, confidence=0.82
    )
    second = attendance_service.record_attendance(
        db, session, student_id, AttendanceStatus.PRESENT, RecognitionMethod.FACE, None, confidence=0.91
    )
    assert first.created is True
    assert second.created is False
    assert second.record.id == first.record.id
    assert second.record.confidence == pytest.approx(0.82)
    assert first.record.reviewed_by is None  # otomatik kayıt, henüz incelenmedi


def test_arrival_status_marks_late_after_threshold(setup):
    started = attendance_service.now()
    session = AttendanceSession(start_time=started)
    assert attendance_service.arrival_status(session, started + timedelta(minutes=5)) == AttendanceStatus.PRESENT
    assert attendance_service.arrival_status(session, started + timedelta(minutes=16)) == AttendanceStatus.LATE


def test_end_marks_only_missing_students_absent(client, setup):
    h = setup["teacher_headers"]
    session = create_session(client, setup)
    start(client, setup, session["id"])
    present_id = setup["students"][0]["id"]
    client.post(f"/api/v1/attendance/sessions/{session['id']}/records", json={"student_id": present_id}, headers=h)

    ended = client.post(f"/api/v1/attendance/sessions/{session['id']}/end", headers=h).json()
    assert ended["marked_absent"] == 2
    assert ended["counts"] == {"present": 1, "late": 0, "absent": 2, "excused": 0, "enrolled": 3}

    roster = client.get(f"/api/v1/attendance/sessions/{session['id']}/roster", headers=h).json()
    methods = {entry["student_id"]: entry["record"]["recognition_method"] for entry in roster}
    assert methods[present_id] == "manual"
    assert sorted(methods.values()) == ["manual", "system", "system"]


def test_end_without_marking_absent(client, setup):
    session = create_session(client, setup)
    start(client, setup, session["id"])
    response = client.post(
        f"/api/v1/attendance/sessions/{session['id']}/end", params={"mark_absent": False}, headers=setup["teacher_headers"]
    )
    assert response.json()["marked_absent"] == 0
    roster = client.get(f"/api/v1/attendance/sessions/{session['id']}/roster", headers=setup["teacher_headers"]).json()
    assert all(entry["record"] is None for entry in roster)


def test_manual_record_allowed_after_session_ends(client, setup):
    session = create_session(client, setup)
    start(client, setup, session["id"])
    client.post(f"/api/v1/attendance/sessions/{session['id']}/end", params={"mark_absent": False}, headers=setup["teacher_headers"])
    response = client.post(
        f"/api/v1/attendance/sessions/{session['id']}/records",
        json={"student_id": setup["students"][0]["id"], "attendance_status": "excused"},
        headers=setup["teacher_headers"],
    )
    assert response.status_code == 201


def test_correction_creates_history(client, setup, make_teacher):
    h = setup["teacher_headers"]
    session = create_session(client, setup)
    start(client, setup, session["id"])
    client.post(f"/api/v1/attendance/sessions/{session['id']}/end", headers=h)
    roster = client.get(f"/api/v1/attendance/sessions/{session['id']}/roster", headers=h).json()
    record_id = roster[0]["record"]["id"]

    corrected = client.patch(
        f"/api/v1/attendance/records/{record_id}",
        json={"attendance_status": "excused", "reason": "Sağlık raporu"},
        headers=h,
    )
    assert corrected.status_code == 200
    assert corrected.json()["attendance_status"] == "excused"
    assert corrected.json()["correction_count"] == 1

    same = client.patch(f"/api/v1/attendance/records/{record_id}", json={"attendance_status": "excused"}, headers=h)
    assert same.status_code == 400
    client.patch(f"/api/v1/attendance/records/{record_id}", json={"attendance_status": "present"}, headers=h)

    history = client.get(f"/api/v1/attendance/records/{record_id}/corrections", headers=h).json()
    assert [(c["previous_status"], c["new_status"]) for c in history] == [("absent", "excused"), ("excused", "present")]
    assert history[0]["reason"] == "Sağlık raporu"
    assert history[0]["corrected_by"] is not None

    _, other_teacher = make_teacher("yabanci")
    assert client.patch(f"/api/v1/attendance/records/{record_id}", json={"attendance_status": "late"}, headers=other_teacher).status_code == 403
    assert client.get(f"/api/v1/attendance/records/{record_id}/corrections", headers=other_teacher).status_code == 403
    assert client.patch("/api/v1/attendance/records/9999", json={"attendance_status": "late"}, headers=h).status_code == 404


def test_list_sessions_filters(client, setup):
    h = setup["teacher_headers"]
    planned = create_session(client, setup)
    active = create_session(client, setup)
    start(client, setup, active["id"])

    all_sessions = client.get("/api/v1/attendance/sessions", headers=h)
    assert all_sessions.headers["X-Total-Count"] == "2"
    only_active = client.get("/api/v1/attendance/sessions", params={"status": "active"}, headers=h).json()
    assert [s["id"] for s in only_active] == [active["id"]]
    assert planned["id"] in [s["id"] for s in all_sessions.json()]
    tomorrow_only = client.get(
        "/api/v1/attendance/sessions", params={"date_from": "2999-01-01"}, headers=h
    ).json()
    assert tomorrow_only == []


def test_student_sees_own_history_only(client, setup, make_student_account):
    h = setup["teacher_headers"]
    me, my_headers = make_student_account("benim", "S100")
    client.post(f"/api/v1/courses/{setup['course']['id']}/students", json={"student_ids": [me.id]}, headers=setup["admin_headers"])
    session = create_session(client, setup)
    start(client, setup, session["id"])
    client.post(f"/api/v1/attendance/sessions/{session['id']}/records", json={"student_id": me.id, "attendance_status": "late"}, headers=h)

    history = client.get(f"/api/v1/students/{me.id}/attendance", headers=my_headers)
    assert history.status_code == 200
    assert history.headers["X-Total-Count"] == "1"
    item = history.json()[0]
    assert (item["course_code"], item["attendance_status"]) == ("BIL301", "late")

    other_id = setup["students"][0]["id"]
    assert client.get(f"/api/v1/students/{other_id}/attendance", headers=my_headers).status_code == 403
    # Öğrenci oturumu görebilir ama kayıt listesine/düzeltmeye erişemez
    assert client.get(f"/api/v1/attendance/sessions/{session['id']}", headers=my_headers).status_code == 200
    assert client.get(f"/api/v1/attendance/sessions/{session['id']}/records", headers=my_headers).status_code == 403


# --- Faz 4: record_attendance() geriye uyumlu ekleri ---------------------------


def _active_session(db, setup) -> AttendanceSession:
    session = AttendanceSession(
        course_id=setup["course"]["id"],
        classroom_id=setup["room"]["id"],
        status=AttendanceSessionStatus.ACTIVE,
        start_time=attendance_service.now(),
    )
    db.add(session)
    db.commit()
    return session


def _teacher_user_id(db, setup) -> int:
    from app.models import User

    return db.scalar(select(User.id).where(User.username == "hoca"))


def test_record_without_commit_keeps_caller_changes_on_duplicate(db, setup):
    session = _active_session(db, setup)
    sid = setup["students"][0]["id"]
    attendance_service.record_attendance(db, session, sid, AttendanceStatus.PRESENT, RecognitionMethod.MANUAL, None)
    db.add(AuditLog(action="marker", entity_type="test", description="çağıranın değişikliği"))
    db.flush()
    result = attendance_service.record_attendance(
        db, session, sid, AttendanceStatus.PRESENT, RecognitionMethod.FACE, None, commit=False
    )
    assert result.created is False
    db.commit()
    assert db.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.action == "marker")) == 1


def test_integrity_error_rolls_back_only_savepoint(db, setup, monkeypatch):
    """Eşzamanlı istek senaryosu: ön kontrol kaydı görmez, INSERT kısıta takılır.
    Çağıranın aynı işlemdeki değişiklikleri korunmalı (eskiden tüm işlem geri alınıyordu)."""
    session = _active_session(db, setup)
    sid = setup["students"][0]["id"]
    attendance_service.record_attendance(db, session, sid, AttendanceStatus.PRESENT, RecognitionMethod.MANUAL, None)
    db.add(AuditLog(action="marker", entity_type="test", description="çağıranın değişikliği"))
    db.flush()
    real_find = attendance_service._find_record
    calls = {"n": 0}

    def find_once_missing(db_, session_id, student_id):
        calls["n"] += 1
        return None if calls["n"] == 1 else real_find(db_, session_id, student_id)

    monkeypatch.setattr(attendance_service, "_find_record", find_once_missing)
    result = attendance_service.record_attendance(
        db, session, sid, AttendanceStatus.PRESENT, RecognitionMethod.FACE, None, commit=False
    )
    assert result.created is False
    db.commit()
    assert db.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.action == "marker")) == 1


def test_record_without_commit_is_rolled_back_with_caller(db, setup):
    session = _active_session(db, setup)
    sid = setup["students"][1]["id"]
    result = attendance_service.record_attendance(
        db, session, sid, AttendanceStatus.PRESENT, RecognitionMethod.FACE, None, confidence=0.7, commit=False
    )
    assert result.created is True and result.record.id is not None
    db.rollback()
    assert db.scalar(select(func.count()).select_from(AttendanceRecord)) == 0


def test_reviewed_by_is_written_for_face_records(db, setup):
    session = _active_session(db, setup)
    teacher_user_id = _teacher_user_id(db, setup)
    result = attendance_service.record_attendance(
        db, session, setup["students"][2]["id"], AttendanceStatus.PRESENT, RecognitionMethod.FACE, None,
        reviewed_by=teacher_user_id,
    )
    assert result.record.reviewed_by == teacher_user_id


# --- Oturum yaşam döngüsünde eşzamanlılık ----------------------------------------
# Bu testler yarışı zamanlamaya bırakmaz: bir işlem kilitliyken ötekinin gerçekten beklediğini doğrular.


def _in_thread(fn, register=None):
    """fn'i ayrı iş parçacığında çalıştırır; sonucu result["value"] içine yazar."""
    result = {}
    thread = threading.Thread(target=lambda: result.__setitem__("value", fn()))
    if register is not None:
        register(thread)
    thread.start()
    return thread, result


def _still_waiting(thread, seconds: float = 0.7) -> bool:
    thread.join(seconds)
    return thread.is_alive()


@pytest.fixture
def paused_start(monkeypatch):
    """İlk start_session çağrısını commit'ten hemen önce (start_time atanırken) durdurur.

    TestClient uç noktaları kendi iş parçacıklarında çalıştırdığı için iş parçacığına göre değil,
    ilk çağrıya göre durdurulur. Sonraki çağrılar beklemez.
    """
    gate, reached, guard, calls = threading.Event(), threading.Event(), threading.Lock(), []
    original_now = attendance_service.now

    def now():
        with guard:
            first = not calls
            calls.append(1)
        if first:
            reached.set()
            assert gate.wait(15), "kapı açılmadı"
        return original_now()

    monkeypatch.setattr(attendance_service, "now", now)
    yield {"gate": gate, "reached": reached}
    gate.set()


def _post(client, path, headers, payload=None):
    response = client.post(path, json=payload, headers=headers)
    assert response.status_code in (200, 201), response.text
    return response.json()


@pytest.mark.parametrize("conflict", ["same_session", "same_course", "same_classroom"])
def test_concurrent_starts_leave_a_single_active_session(client, db, setup, paused_start, conflict):
    h, admin = setup["teacher_headers"], setup["admin_headers"]
    first = create_session(client, setup)
    if conflict == "same_session":
        second = first
    elif conflict == "same_course":
        room = _post(client, "/api/v1/classrooms", admin, {"classroom_name": "B-202", "capacity": 30})
        second = _post(
            client, "/api/v1/attendance/sessions", h, {"course_id": setup["course"]["id"], "classroom_id": room["id"]}
        )
    else:
        teacher_id = client.get(f"/api/v1/courses/{setup['course']['id']}", headers=admin).json()["teacher_id"]
        course = _post(
            client, "/api/v1/courses", admin, {"course_name": "İşletim", "course_code": "BIL302", "teacher_id": teacher_id}
        )
        second = _post(
            client, "/api/v1/attendance/sessions", h, {"course_id": course["id"], "classroom_id": setup["room"]["id"]}
        )

    def start_url(session):
        return f"/api/v1/attendance/sessions/{session['id']}/start"

    first_thread, first_result = _in_thread(
        lambda: client.post(start_url(first), headers=h)
    )
    assert paused_start["reached"].wait(10)
    second_thread, second_result = _in_thread(lambda: client.post(start_url(second), headers=h))
    try:
        assert _still_waiting(second_thread), "ikinci başlatma, ilki bitmeden karar verdi"
    finally:
        paused_start["gate"].set()
        first_thread.join(15)
        second_thread.join(15)

    assert first_result["value"].status_code == 200
    assert second_result["value"].status_code == 409
    active = db.scalar(
        select(func.count()).select_from(AttendanceSession).where(
            AttendanceSession.status == AttendanceSessionStatus.ACTIVE
        )
    )
    assert active == 1


def test_delete_waits_for_concurrent_start_and_refuses_started_session(client, db, setup, paused_start):
    h = setup["teacher_headers"]
    session = create_session(client, setup)
    base = f"/api/v1/attendance/sessions/{session['id']}"

    start_thread, start_result = _in_thread(
        lambda: client.post(f"{base}/start", headers=h)
    )
    assert paused_start["reached"].wait(10)
    delete_thread, delete_result = _in_thread(lambda: client.delete(base, headers=h))
    try:
        assert _still_waiting(delete_thread), "silme, başlatma bitmeden karar verdi"
    finally:
        paused_start["gate"].set()
        start_thread.join(15)
        delete_thread.join(15)

    assert start_result["value"].status_code == 200
    assert delete_result["value"].status_code == 409
    db.expire_all()
    assert db.get(AttendanceSession, session["id"]).status == AttendanceSessionStatus.ACTIVE


def test_start_returns_404_when_session_is_deleted_first(client, db, setup):
    h = setup["teacher_headers"]
    session = create_session(client, setup)

    with SessionLocal() as deleter:
        # Silme uç noktasının yaptığı gibi oturum satırını kilitle ve sil; commit'i beklet.
        deleter.delete(recognition_service.lock_session(deleter, session["id"]))
        deleter.flush()
        start_thread, start_result = _in_thread(
            lambda: client.post(f"/api/v1/attendance/sessions/{session['id']}/start", headers=h)
        )
        try:
            assert _still_waiting(start_thread), "başlatma, silme bitmeden karar verdi"
            deleter.commit()
        finally:
            deleter.rollback()
            start_thread.join(15)

    assert start_result["value"].status_code == 404


def test_new_session_can_be_created_while_another_is_being_started(client, setup, paused_start):
    """Başlatma kilitleri, yeni oturumun ders/derslik yabancı anahtar denetimini bekletmemeli (deadlock riski)."""
    h = setup["teacher_headers"]
    session = create_session(client, setup)
    start_thread, start_result = _in_thread(
        lambda: client.post(f"/api/v1/attendance/sessions/{session['id']}/start", headers=h)
    )
    assert paused_start["reached"].wait(10)
    create_thread, create_result = _in_thread(lambda: create_session(client, setup))
    try:
        assert not _still_waiting(create_thread, 5), "yeni oturum, başlatmanın bitmesini bekledi"
    finally:
        paused_start["gate"].set()
        start_thread.join(15)
        create_thread.join(15)

    assert start_result["value"].status_code == 200
    assert create_result["value"]["status"] == "planned"


@pytest.fixture
def paused_after_session_lock():
    """İlk başlatmayı, oturum satırını kilitledikten hemen sonra (ders kilidinden önce) durdurur."""
    gate, reached = threading.Event(), threading.Event()

    def pause(conn, cursor, statement, parameters, context, executemany):
        if "FROM attendance_sessions" in statement and " FOR " in statement and not reached.is_set():
            reached.set()
            assert gate.wait(15), "kapı açılmadı"

    event.listen(engine, "after_cursor_execute", pause)
    yield {"gate": gate, "reached": reached}
    gate.set()
    event.remove(engine, "after_cursor_execute", pause)


@pytest.mark.parametrize("parent", ["course", "room"])
def test_start_does_not_deadlock_with_course_or_classroom_delete(client, setup, paused_after_session_lock, parent):
    """Silme önce ders/derslik satırını kilitler, sonra oturumları denetler: başlatmanın tersi sıra."""
    session = create_session(client, setup)
    path = {"course": "courses", "room": "classrooms"}[parent]
    start_thread, start_result = _in_thread(
        lambda: client.post(f"/api/v1/attendance/sessions/{session['id']}/start", headers=setup["teacher_headers"])
    )
    assert paused_after_session_lock["reached"].wait(10)
    delete_thread, delete_result = _in_thread(
        lambda: client.delete(f"/api/v1/{path}/{setup[parent]['id']}", headers=setup["admin_headers"])
    )
    try:
        assert not _still_waiting(delete_thread, 5), "silme, başlatmanın oturum kilidini bekledi"
    finally:
        paused_after_session_lock["gate"].set()
        start_thread.join(15)
        delete_thread.join(15)

    assert delete_result["value"].status_code == 409
    assert start_result["value"].status_code == 200


def test_manual_record_waits_for_session_being_ended(client, db, setup):
    from app.models import User

    h = setup["teacher_headers"]
    session = create_session(client, setup)
    start(client, setup, session["id"])
    student_id = setup["students"][0]["id"]
    teacher_user_id = _teacher_user_id(db, setup)

    with SessionLocal() as ender:
        # Bitirme uç noktasının yaptığı gibi oturum satırını kilitle.
        locked = recognition_service.lock_session(ender, session["id"])
        record_thread, record_result = _in_thread(
            lambda: client.post(
                f"/api/v1/attendance/sessions/{session['id']}/records", json={"student_id": student_id}, headers=h
            )
        )
        try:
            assert _still_waiting(record_thread), "manuel kayıt, bitirme sürerken yazıldı"
            attendance_service.end_session(ender, locked, ender.get(User, teacher_user_id))
        finally:
            ender.rollback()
            record_thread.join(15)

    response = record_result["value"]
    assert response.status_code == 200, response.text
    assert response.json()["created"] is False
    assert response.json()["attendance_status"] == "absent"
    assert db.scalar(select(func.count()).select_from(AttendanceRecord)) == 3
