"""Öğretmen profili olmayan 'teacher' hesabı hiçbir öğretmen verisine erişememeli.

Böyle bir hesap, profil bağlanmadan açıldığında veya bağlı öğretmen profili silindiğinde oluşur. Öğretmeni atanmamış
derslerde `courses.teacher_id` de NULL olduğundan, bu iki NULL eşleşmemelidir. Tüm veriler kurgusaldır.
"""

import pytest

from app.models.enums import UserRole
from tests.conftest import auth_headers, create_user

pytestmark = pytest.mark.security


def _create(client, path, payload, headers):
    response = client.post(f"/api/v1{path}", json=payload, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def _get(client, path, headers):
    response = client.get(f"/api/v1{path}", headers=headers)
    assert response.status_code == 200, response.text
    return response


def _course_with_attendance(client, admin, code, teacher_id):
    """Bir kayıtlı öğrencisi ve yoklama kaydı olan açık oturumuyla birlikte ders oluşturur."""
    course = _create(
        client, "/courses", {"course_name": f"Ders {code}", "course_code": code, "teacher_id": teacher_id}, admin
    )
    student = _create(client, "/students", {"full_name": f"Öğrenci {code}", "student_number": code}, admin)
    room = _create(client, "/classrooms", {"classroom_name": f"Derslik {code}", "capacity": 30}, admin)
    enrolled = client.post(
        f"/api/v1/courses/{course['id']}/students", json={"student_ids": [student["id"]]}, headers=admin
    )
    assert enrolled.status_code == 200, enrolled.text
    session = _create(client, "/attendance/sessions", {"course_id": course["id"], "classroom_id": room["id"]}, admin)
    started = client.post(f"/api/v1/attendance/sessions/{session['id']}/start", headers=admin)
    assert started.status_code == 200, started.text
    _create(client, f"/attendance/sessions/{session['id']}/records", {"student_id": student["id"]}, admin)
    return {"course": course["id"], "student": student["id"], "session": session["id"], "code": code}


@pytest.fixture
def unassigned(client, admin_headers):
    """Öğretmeni atanmamış ders (teacher_id NULL)."""
    return _course_with_attendance(client, admin_headers, "ATANMAMIS", None)


@pytest.fixture(params=["never_linked", "profile_deleted"])
def no_profile_headers(request, client, db, admin_headers, make_teacher):
    """Profilsiz öğretmen hesabı: hiç bağlanmamış veya profili sonradan silinmiş."""
    if request.param == "never_linked":
        create_user(db, "profilsiz", UserRole.TEACHER)
        return auth_headers(client, "profilsiz")
    teacher, headers = make_teacher("profilsiz")
    assert client.delete(f"/api/v1/teachers/{teacher.id}", headers=admin_headers).status_code == 204
    return headers


def test_teacher_without_profile_sees_no_courses(client, unassigned, no_profile_headers):
    response = _get(client, "/courses", no_profile_headers)
    assert response.json() == []
    assert response.headers["X-Total-Count"] == "0"
    assert client.get(f"/api/v1/courses/{unassigned['course']}", headers=no_profile_headers).status_code == 403


def test_teacher_without_profile_sees_no_sessions(client, unassigned, no_profile_headers):
    response = _get(client, "/attendance/sessions", no_profile_headers)
    assert response.json() == []
    assert response.headers["X-Total-Count"] == "0"
    base = f"/api/v1/attendance/sessions/{unassigned['session']}"
    for path in (base, f"{base}/roster", f"{base}/records", f"{base}/candidates"):
        assert client.get(path, headers=no_profile_headers).status_code == 403, path


def test_teacher_without_profile_sees_no_students(client, unassigned, no_profile_headers):
    response = _get(client, "/students", no_profile_headers)
    assert response.json() == []
    assert response.headers["X-Total-Count"] == "0"
    base = f"/api/v1/students/{unassigned['student']}"
    for path in (base, f"{base}/courses", f"{base}/attendance"):
        assert client.get(path, headers=no_profile_headers).status_code == 403, path


def test_teacher_without_profile_gets_no_report_data(client, unassigned, no_profile_headers):
    summary = _get(client, "/reports/summary", no_profile_headers).json()
    assert (summary["session_count"], summary["counts"]["total"]) == (0, 0)
    csv_lines = _get(client, "/reports/export.csv", no_profile_headers).text.strip().splitlines()
    assert len(csv_lines) == 1  # yalnızca başlık satırı
    for path in (f"/reports/students/{unassigned['student']}", f"/reports/courses/{unassigned['course']}"):
        assert client.get(f"/api/v1{path}", headers=no_profile_headers).status_code == 403, path


def test_teacher_without_profile_gets_empty_dashboard(client, unassigned, no_profile_headers):
    body = _get(client, "/dashboard", no_profile_headers).json()
    assert (body["totals"]["students"], body["totals"]["courses"]) == (0, 0)
    assert body["active_sessions"] == []
    assert (body["today"]["total"], body["last_30_days"]["total"]) == (0, 0)


def test_teacher_with_profile_still_sees_only_own_records(client, admin_headers, unassigned, make_teacher):
    teacher, headers = make_teacher("yetkili")
    own = _course_with_attendance(client, admin_headers, "KENDI", teacher.id)

    assert [c["id"] for c in _get(client, "/courses", headers).json()] == [own["course"]]
    assert [s["id"] for s in _get(client, "/attendance/sessions", headers).json()] == [own["session"]]
    assert [s["id"] for s in _get(client, "/students", headers).json()] == [own["student"]]
    assert _get(client, "/reports/summary", headers).json()["counts"]["total"] == 1
    dashboard = _get(client, "/dashboard", headers).json()
    assert [s["id"] for s in dashboard["active_sessions"]] == [own["session"]]

    for path in (
        f"/courses/{own['course']}",
        f"/attendance/sessions/{own['session']}/roster",
        f"/students/{own['student']}",
        f"/reports/students/{own['student']}",
    ):
        _get(client, path, headers)
    for path in (
        f"/courses/{unassigned['course']}",
        f"/attendance/sessions/{unassigned['session']}",
        f"/students/{unassigned['student']}",
    ):
        assert client.get(f"/api/v1{path}", headers=headers).status_code == 403, path
