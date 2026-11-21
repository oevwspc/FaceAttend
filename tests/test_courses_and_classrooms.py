from app.models import AttendanceSession

COURSE = {"course_name": "Bilgisayar Ağları", "course_code": "BIL301"}


def create(client, path, payload, headers):
    response = client.post(path, json=payload, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def test_course_crud_and_teacher_assignment(client, admin_headers, make_teacher):
    teacher, _ = make_teacher()
    course = create(client, "/api/v1/courses", COURSE, admin_headers)
    assert course["teacher_id"] is None

    assert client.post("/api/v1/courses", json=COURSE, headers=admin_headers).status_code == 409
    assert client.post("/api/v1/courses", json={**COURSE, "course_code": "X2", "teacher_id": 999}, headers=admin_headers).status_code == 404

    assigned = client.patch(f"/api/v1/courses/{course['id']}", json={"teacher_id": teacher.id}, headers=admin_headers)
    assert assigned.json()["teacher_id"] == teacher.id

    renamed = client.patch(f"/api/v1/courses/{course['id']}", json={"course_name": "Ağlar II"}, headers=admin_headers)
    assert renamed.json()["teacher_id"] == teacher.id  # gönderilmeyen alan değişmez

    detail = client.get(f"/api/v1/courses/{course['id']}", headers=admin_headers).json()
    assert detail["teacher"]["id"] == teacher.id
    assert detail["student_count"] == 0

    unassigned = client.patch(f"/api/v1/courses/{course['id']}", json={"teacher_id": None}, headers=admin_headers)
    assert unassigned.json()["teacher_id"] is None

    assert client.delete(f"/api/v1/courses/{course['id']}", headers=admin_headers).status_code == 204
    assert client.get(f"/api/v1/courses/{course['id']}", headers=admin_headers).status_code == 404


def test_course_visibility_by_role(client, admin_headers, make_teacher, make_student_account):
    teacher, teacher_headers = make_teacher()
    student, student_headers = make_student_account()
    mine = create(client, "/api/v1/courses", {**COURSE, "teacher_id": teacher.id}, admin_headers)
    other = create(client, "/api/v1/courses", {"course_name": "Başka", "course_code": "BIL999"}, admin_headers)
    client.post(f"/api/v1/courses/{other['id']}/students", json={"student_ids": [student.id]}, headers=admin_headers)

    assert [c["id"] for c in client.get("/api/v1/courses", headers=teacher_headers).json()] == [mine["id"]]
    assert client.get(f"/api/v1/courses/{other['id']}", headers=teacher_headers).status_code == 403
    assert [c["id"] for c in client.get("/api/v1/courses", headers=student_headers).json()] == [other["id"]]
    assert client.get(f"/api/v1/courses/{mine['id']}", headers=student_headers).status_code == 403
    assert client.post("/api/v1/courses", json={**COURSE, "course_code": "Y1"}, headers=teacher_headers).status_code == 403


def test_enroll_and_unenroll_students(client, admin_headers, make_teacher):
    teacher, teacher_headers = make_teacher("sahip")
    _, other_teacher_headers = make_teacher("yabanci")
    course = create(client, "/api/v1/courses", {**COURSE, "teacher_id": teacher.id}, admin_headers)
    s1 = create(client, "/api/v1/students", {"full_name": "Ali Kaya", "student_number": "1"}, admin_headers)
    s2 = create(client, "/api/v1/students", {"full_name": "Zeynep Demir", "student_number": "2"}, admin_headers)
    path = f"/api/v1/courses/{course['id']}/students"

    first = client.post(path, json={"student_ids": [s1["id"]]}, headers=admin_headers).json()
    assert first == {"enrolled": [s1["id"]], "already_enrolled": []}
    second = client.post(path, json={"student_ids": [s1["id"], s2["id"]]}, headers=admin_headers).json()
    assert second == {"enrolled": [s2["id"]], "already_enrolled": [s1["id"]]}
    assert client.post(path, json={"student_ids": [999]}, headers=admin_headers).status_code == 404
    assert client.post(path, json={"student_ids": [s1["id"]]}, headers=teacher_headers).status_code == 403

    assert len(client.get(path, headers=teacher_headers).json()) == 2
    assert client.get(path, headers=other_teacher_headers).status_code == 403

    assert client.delete(f"{path}/{s1['id']}", headers=admin_headers).status_code == 204
    assert client.delete(f"{path}/{s1['id']}", headers=admin_headers).status_code == 404
    assert [s["id"] for s in client.get(path, headers=admin_headers).json()] == [s2["id"]]


def test_course_schedules_reject_overlaps(client, admin_headers):
    course = create(client, "/api/v1/courses", COURSE, admin_headers)
    other = create(client, "/api/v1/courses", {"course_name": "Başka", "course_code": "BIL999"}, admin_headers)
    room = create(client, "/api/v1/classrooms", {"classroom_name": "B-201", "capacity": 40}, admin_headers)
    slot = {"classroom_id": room["id"], "weekday": 0, "start_time": "09:00", "end_time": "10:50"}

    created = create(client, f"/api/v1/courses/{course['id']}/schedules", slot, admin_headers)
    overlapping = {**slot, "start_time": "10:00", "end_time": "11:00"}
    assert client.post(f"/api/v1/courses/{other['id']}/schedules", json=overlapping, headers=admin_headers).status_code == 409
    adjacent = {**slot, "start_time": "10:50", "end_time": "12:00"}
    assert client.post(f"/api/v1/courses/{other['id']}/schedules", json=adjacent, headers=admin_headers).status_code == 201
    reversed_times = {**slot, "weekday": 1, "start_time": "12:00", "end_time": "11:00"}
    assert client.post(f"/api/v1/courses/{course['id']}/schedules", json=reversed_times, headers=admin_headers).status_code == 422
    assert client.post(f"/api/v1/courses/{course['id']}/schedules", json={**slot, "weekday": 7}, headers=admin_headers).status_code == 422

    room_schedule = client.get(f"/api/v1/classrooms/{room['id']}/schedules", headers=admin_headers).json()
    assert len(room_schedule) == 2
    assert client.delete(f"/api/v1/courses/{course['id']}/schedules/{created['id']}", headers=admin_headers).status_code == 204


def test_classroom_crud_and_permissions(client, admin_headers, make_teacher, make_student_account):
    _, teacher_headers = make_teacher()
    _, student_headers = make_student_account()
    room = create(client, "/api/v1/classrooms", {"classroom_name": "B-201", "capacity": 40}, admin_headers)

    assert client.post("/api/v1/classrooms", json={"classroom_name": "B-201", "capacity": 10}, headers=admin_headers).status_code == 409
    assert client.post("/api/v1/classrooms", json={"classroom_name": "C-1", "capacity": 0}, headers=admin_headers).status_code == 422
    assert client.patch(f"/api/v1/classrooms/{room['id']}", json={"capacity": 80}, headers=admin_headers).json()["capacity"] == 80

    assert client.get("/api/v1/classrooms", headers=teacher_headers).status_code == 200
    assert client.get("/api/v1/classrooms", headers=student_headers).status_code == 403
    assert client.post("/api/v1/classrooms", json={"classroom_name": "D", "capacity": 5}, headers=teacher_headers).status_code == 403

    assert client.delete(f"/api/v1/classrooms/{room['id']}", headers=admin_headers).status_code == 204
    assert client.get(f"/api/v1/classrooms/{room['id']}", headers=admin_headers).status_code == 404


def test_course_and_classroom_with_sessions_cannot_be_deleted(client, db, admin_headers):
    course = create(client, "/api/v1/courses", COURSE, admin_headers)
    room = create(client, "/api/v1/classrooms", {"classroom_name": "B-201", "capacity": 40}, admin_headers)
    db.add(AttendanceSession(course_id=course["id"], classroom_id=room["id"]))
    db.commit()
    assert client.delete(f"/api/v1/courses/{course['id']}", headers=admin_headers).status_code == 409
    assert client.delete(f"/api/v1/classrooms/{room['id']}", headers=admin_headers).status_code == 409


def test_audit_log_records_actions(client, db, admin_headers):
    from app.models import AuditLog

    create(client, "/api/v1/courses", COURSE, admin_headers)
    entries = db.query(AuditLog).all()
    assert [(e.action, e.entity_type) for e in entries] == [("created", "course")]
    assert entries[0].actor_user_id is not None
