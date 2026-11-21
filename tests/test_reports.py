import csv
import io

import pytest


@pytest.fixture
def finished_course(client, admin_headers, make_teacher):
    """İki bitmiş oturumu olan bir ders.

    Oturum 1: A present, B late, C absent (otomatik)
    Oturum 2: A present, B absent→excused (düzeltme), C present
    """
    teacher, th = make_teacher("hoca")

    def post(path, payload=None, headers=th, params=None):
        response = client.post(path, json=payload, headers=headers, params=params)
        assert response.status_code in (200, 201), response.text
        return response.json()

    course = post("/api/v1/courses", {"course_name": "Ağlar", "course_code": "BIL301", "teacher_id": teacher.id}, admin_headers)
    room = post("/api/v1/classrooms", {"classroom_name": "B-201", "capacity": 40}, admin_headers)
    a, b, c = (
        post("/api/v1/students", {"full_name": name, "student_number": number}, admin_headers)
        for name, number in [("Ayşe A", "1"), ("Bora B", "2"), ("=HYPERLINK(\"x\")", "3")]
    )
    post(f"/api/v1/courses/{course['id']}/students", {"student_ids": [a["id"], b["id"], c["id"]]}, admin_headers)

    def run_session(marks: dict[int, str]):
        session = post("/api/v1/attendance/sessions", {"course_id": course["id"], "classroom_id": room["id"]})
        post(f"/api/v1/attendance/sessions/{session['id']}/start")
        for student_id, status in marks.items():
            post(f"/api/v1/attendance/sessions/{session['id']}/records", {"student_id": student_id, "attendance_status": status})
        post(f"/api/v1/attendance/sessions/{session['id']}/end")
        return session

    run_session({a["id"]: "present", b["id"]: "late"})
    second = run_session({a["id"]: "present", c["id"]: "present"})
    roster = client.get(f"/api/v1/attendance/sessions/{second['id']}/roster", headers=th).json()
    b_record = next(e["record"]["id"] for e in roster if e["student_id"] == b["id"])
    response = client.patch(f"/api/v1/attendance/records/{b_record}", json={"attendance_status": "excused"}, headers=th)
    assert response.status_code == 200
    return {"course": course, "students": (a, b, c), "teacher_headers": th}


def test_summary_counts_and_rate(client, admin_headers, finished_course):
    body = client.get("/api/v1/reports/summary", headers=admin_headers).json()
    assert body["session_count"] == 2
    counts = body["counts"]
    assert (counts["present"], counts["late"], counts["absent"], counts["excused"], counts["total"]) == (3, 1, 1, 1, 6)
    # (3 present + 1 late) / (3 + 1 + 1 absent) — excused paydaya katılmaz
    assert counts["attendance_rate"] == pytest.approx(0.8)


def test_summary_empty_has_no_rate(client, admin_headers):
    body = client.get("/api/v1/reports/summary", headers=admin_headers).json()
    assert body == {"session_count": 0, "counts": {"present": 0, "late": 0, "absent": 0, "excused": 0, "total": 0, "attendance_rate": None}}


def test_summary_date_validation_and_range(client, admin_headers, finished_course):
    assert client.get("/api/v1/reports/summary", params={"date_from": "2026-02-01", "date_to": "2026-01-01"}, headers=admin_headers).status_code == 400
    future = client.get("/api/v1/reports/summary", params={"date_from": "2999-01-01"}, headers=admin_headers).json()
    assert future["counts"]["total"] == 0


def test_course_report_per_student(client, finished_course):
    a, b, c = finished_course["students"]
    report = client.get(f"/api/v1/reports/courses/{finished_course['course']['id']}", headers=finished_course["teacher_headers"]).json()
    assert report["session_count"] == 2
    rows = {row["student_id"]: row["counts"] for row in report["students"]}
    assert rows[a["id"]]["attendance_rate"] == 1.0
    assert (rows[b["id"]]["late"], rows[b["id"]]["excused"], rows[b["id"]]["attendance_rate"]) == (1, 1, 1.0)
    assert (rows[c["id"]]["absent"], rows[c["id"]]["present"], rows[c["id"]]["attendance_rate"]) == (1, 1, 0.5)


def test_course_report_permissions(client, finished_course, make_teacher, make_student_account):
    _, other = make_teacher("baska")
    _, student_headers = make_student_account("ogr", "S9")
    path = f"/api/v1/reports/courses/{finished_course['course']['id']}"
    assert client.get(path, headers=other).status_code == 403
    assert client.get(path, headers=student_headers).status_code == 403
    assert client.get("/api/v1/reports/courses/9999", headers=finished_course["teacher_headers"]).status_code == 404


def test_student_report(client, admin_headers, finished_course):
    _, b, _ = finished_course["students"]
    report = client.get(f"/api/v1/reports/students/{b['id']}", headers=admin_headers).json()
    assert report["counts"]["total"] == 2
    assert [c["course_code"] for c in report["courses"]] == ["BIL301"]


def test_csv_export_contents_and_safety(client, admin_headers, finished_course):
    response = client.get("/api/v1/reports/export.csv", params={"course_id": finished_course["course"]["id"]}, headers=admin_headers)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert "attachment" in response.headers["content-disposition"]
    text = response.content.decode("utf-8")
    assert text.startswith("﻿")
    rows = list(csv.reader(io.StringIO(text.lstrip("﻿")), delimiter=";"))
    assert rows[0][0] == "Oturum tarihi"
    assert len(rows) == 1 + 6
    statuses = sorted(row[6] for row in rows[1:])
    assert statuses == sorted(["Var", "Geç", "Yok", "Var", "Mazeretli", "Var"])
    # Formül enjeksiyonu: "=" ile başlayan ad metin olarak dışa aktarılır
    names = {row[5] for row in rows[1:]}
    assert "'=HYPERLINK(\"x\")" in names
    assert not any(name.startswith("=") for name in names)


def test_csv_export_is_scoped_to_user(client, finished_course, make_teacher, make_student_account):
    _, other = make_teacher("baska")
    rows = client.get("/api/v1/reports/export.csv", headers=other).content.decode("utf-8").lstrip("﻿").strip().splitlines()
    assert len(rows) == 1  # yalnızca başlık

    _, student_headers = make_student_account("ogr", "S9")
    rows = client.get("/api/v1/reports/export.csv", headers=student_headers).content.decode("utf-8").lstrip("﻿").strip().splitlines()
    assert len(rows) == 1


def test_dashboard_admin_and_teacher(client, admin_headers, finished_course, make_teacher):
    admin = client.get("/api/v1/dashboard", headers=admin_headers).json()
    assert admin["totals"] == {"students": 3, "teachers": 1, "courses": 1, "classrooms": 1}
    assert admin["today"]["total"] == 6
    assert admin["today"]["attendance_rate"] == pytest.approx(0.8)
    assert admin["last_30_days"]["total"] == 6
    assert len(admin["trend"]) == 14
    assert sum(p["present"] for p in admin["trend"]) == 3
    assert admin["active_sessions"] == []
    assert admin["recent_activity"][0]["action"] == "corrected"
    assert admin["recent_activity"][0]["actor"] == "hoca"

    teacher = client.get("/api/v1/dashboard", headers=finished_course["teacher_headers"]).json()
    assert teacher["totals"]["teachers"] is None
    assert teacher["totals"]["courses"] == 1
    assert all(item["actor"] == "hoca" for item in teacher["recent_activity"])

    _, other = make_teacher("baska")
    empty = client.get("/api/v1/dashboard", headers=other).json()
    assert empty["totals"]["students"] == 0
    assert empty["today"]["total"] == 0


def test_dashboard_shows_active_sessions_and_blocks_students(client, admin_headers, finished_course, make_student_account):
    course_id = finished_course["course"]["id"]
    room = client.post("/api/v1/classrooms", json={"classroom_name": "C-1", "capacity": 10}, headers=admin_headers).json()
    session = client.post(
        "/api/v1/attendance/sessions", json={"course_id": course_id, "classroom_id": room["id"]}, headers=admin_headers
    ).json()
    client.post(f"/api/v1/attendance/sessions/{session['id']}/start", headers=admin_headers)
    active = client.get("/api/v1/dashboard", headers=admin_headers).json()["active_sessions"]
    assert [s["id"] for s in active] == [session["id"]]

    _, student_headers = make_student_account("ogr", "S9")
    assert client.get("/api/v1/dashboard", headers=student_headers).status_code == 403
