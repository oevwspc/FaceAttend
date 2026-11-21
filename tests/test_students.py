from app.models import AttendanceRecord, AttendanceSession, Classroom, Course
from app.models.enums import AttendanceStatus, RecognitionMethod

STUDENT = {"full_name": "Ayşe Yılmaz", "student_number": "2026001", "email": "ayse@example.com"}


def create_student(client, headers, **overrides):
    response = client.post("/api/v1/students", json={**STUDENT, **overrides}, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def test_create_get_update_delete_student(client, admin_headers):
    created = create_student(client, admin_headers)
    assert set(created) == {"id", "full_name", "student_number", "email", "created_at"}

    fetched = client.get(f"/api/v1/students/{created['id']}", headers=admin_headers)
    assert fetched.status_code == 200
    assert fetched.json()["full_name"] == "Ayşe Yılmaz"

    updated = client.patch(
        f"/api/v1/students/{created['id']}", json={"full_name": "Ayşe Yılmaz Demir", "email": None}, headers=admin_headers
    )
    assert updated.status_code == 200
    assert updated.json()["full_name"] == "Ayşe Yılmaz Demir"
    assert updated.json()["email"] is None
    assert updated.json()["student_number"] == "2026001"

    assert client.delete(f"/api/v1/students/{created['id']}", headers=admin_headers).status_code == 204
    assert client.get(f"/api/v1/students/{created['id']}", headers=admin_headers).status_code == 404


def test_student_validation_and_conflicts(client, admin_headers):
    create_student(client, admin_headers)
    duplicate = client.post("/api/v1/students", json={**STUDENT, "email": "baska@example.com"}, headers=admin_headers)
    assert duplicate.status_code == 409
    assert client.post("/api/v1/students", json={**STUDENT, "student_number": "X", "email": "gecersiz"}, headers=admin_headers).status_code == 422
    assert client.post("/api/v1/students", json={"full_name": "A", "student_number": ""}, headers=admin_headers).status_code == 422
    assert client.get("/api/v1/students/9999", headers=admin_headers).status_code == 404
    assert client.patch("/api/v1/students/9999", json={"full_name": "Yok"}, headers=admin_headers).status_code == 404


def test_list_search_and_pagination(client, admin_headers):
    for i in range(5):
        create_student(client, admin_headers, full_name=f"Öğrenci {i}", student_number=f"N{i}", email=None)
    create_student(client, admin_headers, full_name="Zeynep Arslan", student_number="Z1", email=None)

    page = client.get("/api/v1/students", params={"skip": 2, "limit": 2}, headers=admin_headers)
    assert page.status_code == 200
    assert page.headers["X-Total-Count"] == "6"
    assert [s["student_number"] for s in page.json()] == ["N2", "N3"]

    search = client.get("/api/v1/students", params={"search": "arslan"}, headers=admin_headers).json()
    assert [s["student_number"] for s in search] == ["Z1"]


def test_only_admin_can_modify_students(client, make_teacher, admin_headers):
    student = create_student(client, admin_headers)
    _, teacher_headers = make_teacher()
    assert client.post("/api/v1/students", json={**STUDENT, "student_number": "T1", "email": None}, headers=teacher_headers).status_code == 403
    assert client.patch(f"/api/v1/students/{student['id']}", json={"full_name": "X Y"}, headers=teacher_headers).status_code == 403
    assert client.delete(f"/api/v1/students/{student['id']}", headers=teacher_headers).status_code == 403


def test_teacher_sees_only_students_in_own_courses(client, db, admin_headers, make_teacher):
    teacher, teacher_headers = make_teacher()
    mine = create_student(client, admin_headers, student_number="M1", email=None)
    other = create_student(client, admin_headers, student_number="O1", email=None)
    course = client.post(
        "/api/v1/courses", json={"course_name": "Ağlar", "course_code": "BIL301", "teacher_id": teacher.id}, headers=admin_headers
    ).json()
    client.post(f"/api/v1/courses/{course['id']}/students", json={"student_ids": [mine["id"]]}, headers=admin_headers)

    listed = client.get("/api/v1/students", headers=teacher_headers).json()
    assert [s["id"] for s in listed] == [mine["id"]]
    assert client.get(f"/api/v1/students/{mine['id']}", headers=teacher_headers).status_code == 200
    assert client.get(f"/api/v1/students/{other['id']}", headers=teacher_headers).status_code == 403


def test_student_sees_only_self(client, admin_headers, make_student_account):
    other = create_student(client, admin_headers)
    me, headers = make_student_account()
    assert [s["id"] for s in client.get("/api/v1/students", headers=headers).json()] == [me.id]
    assert client.get(f"/api/v1/students/{me.id}", headers=headers).status_code == 200
    assert client.get(f"/api/v1/students/{other['id']}", headers=headers).status_code == 403


def test_student_courses_endpoint(client, admin_headers, make_student_account):
    me, headers = make_student_account()
    course = client.post("/api/v1/courses", json={"course_name": "Veritabanı", "course_code": "BIL202"}, headers=admin_headers).json()
    client.post("/api/v1/courses", json={"course_name": "Başka", "course_code": "BIL999"}, headers=admin_headers)
    client.post(f"/api/v1/courses/{course['id']}/students", json={"student_ids": [me.id]}, headers=admin_headers)
    courses = client.get(f"/api/v1/students/{me.id}/courses", headers=headers).json()
    assert [c["course_code"] for c in courses] == ["BIL202"]


def test_student_with_attendance_history_cannot_be_deleted(client, db, admin_headers):
    student = create_student(client, admin_headers)
    course = Course(course_name="Ağlar", course_code="BIL301")
    classroom = Classroom(classroom_name="B-201", capacity=40)
    db.add_all([course, classroom])
    db.flush()
    session = AttendanceSession(course_id=course.id, classroom_id=classroom.id)
    db.add(session)
    db.flush()
    db.add(
        AttendanceRecord(
            student_id=student["id"],
            attendance_session_id=session.id,
            attendance_status=AttendanceStatus.PRESENT,
            recognition_method=RecognitionMethod.MANUAL,
        )
    )
    db.commit()

    response = client.delete(f"/api/v1/students/{student['id']}", headers=admin_headers)
    assert response.status_code == 409
    assert client.get(f"/api/v1/students/{student['id']}", headers=admin_headers).status_code == 200


def test_deleting_student_removes_enrollments(client, admin_headers):
    student = create_student(client, admin_headers)
    course = client.post("/api/v1/courses", json={"course_name": "Ağlar", "course_code": "BIL301"}, headers=admin_headers).json()
    client.post(f"/api/v1/courses/{course['id']}/students", json={"student_ids": [student["id"]]}, headers=admin_headers)
    assert client.delete(f"/api/v1/students/{student['id']}", headers=admin_headers).status_code == 204
    assert client.get(f"/api/v1/courses/{course['id']}", headers=admin_headers).json()["student_count"] == 0
