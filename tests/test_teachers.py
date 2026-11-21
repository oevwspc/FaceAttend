TEACHER = {"full_name": "Dr. Mehmet Kaya", "email": "mehmet@example.com"}


def test_teacher_crud(client, admin_headers):
    created = client.post("/api/v1/teachers", json=TEACHER, headers=admin_headers)
    assert created.status_code == 201
    teacher_id = created.json()["id"]

    assert client.post("/api/v1/teachers", json=TEACHER, headers=admin_headers).status_code == 409
    assert client.post("/api/v1/teachers", json={"full_name": "X Y", "email": "gecersiz"}, headers=admin_headers).status_code == 422

    listed = client.get("/api/v1/teachers", params={"search": "kaya"}, headers=admin_headers)
    assert listed.headers["X-Total-Count"] == "1"

    updated = client.patch(f"/api/v1/teachers/{teacher_id}", json={"full_name": "Prof. Mehmet Kaya"}, headers=admin_headers)
    assert updated.json()["full_name"] == "Prof. Mehmet Kaya"

    assert client.delete(f"/api/v1/teachers/{teacher_id}", headers=admin_headers).status_code == 204
    assert client.get(f"/api/v1/teachers/{teacher_id}", headers=admin_headers).status_code == 404


def test_teacher_can_view_only_self(client, make_teacher):
    me, headers = make_teacher("birinci")
    other, _ = make_teacher("ikinci")
    assert client.get(f"/api/v1/teachers/{me.id}", headers=headers).status_code == 200
    assert client.get(f"/api/v1/teachers/{other.id}", headers=headers).status_code == 403
    assert client.get("/api/v1/teachers", headers=headers).status_code == 403
    assert client.post("/api/v1/teachers", json=TEACHER, headers=headers).status_code == 403


def test_teacher_courses_and_delete_unassigns(client, admin_headers, make_teacher):
    teacher, headers = make_teacher()
    course = client.post(
        "/api/v1/courses", json={"course_name": "Ağlar", "course_code": "BIL301", "teacher_id": teacher.id}, headers=admin_headers
    ).json()
    courses = client.get(f"/api/v1/teachers/{teacher.id}/courses", headers=headers).json()
    assert [c["id"] for c in courses] == [course["id"]]

    assert client.delete(f"/api/v1/teachers/{teacher.id}", headers=admin_headers).status_code == 204
    assert client.get(f"/api/v1/courses/{course['id']}", headers=admin_headers).json()["teacher_id"] is None
