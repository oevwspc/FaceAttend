from app.models.enums import UserRole
from tests.conftest import auth_headers, create_user


def test_admin_creates_teacher_account_linked_to_profile(client, admin_headers):
    teacher = client.post(
        "/api/v1/teachers", json={"full_name": "Dr. Ayşe Kaya", "email": "ayse@example.com"}, headers=admin_headers
    ).json()
    response = client.post(
        "/api/v1/users",
        json={
            "username": "ayse.kaya",
            "email": "ayse.hesap@example.com",
            "password": "GucluParola123",
            "role": "teacher",
            "teacher_id": teacher["id"],
        },
        headers=admin_headers,
    )
    assert response.status_code == 201, response.text
    assert response.json()["teacher_id"] == teacher["id"]

    headers = auth_headers(client, "ayse.kaya", "GucluParola123")
    me = client.get("/api/v1/auth/me", headers=headers).json()
    assert me["teacher_id"] == teacher["id"]
    assert client.get(f"/api/v1/teachers/{teacher['id']}", headers=admin_headers).json()["user_id"] == me["id"]


def test_user_creation_validation(client, admin_headers):
    base = {"username": "yeni", "email": "yeni@example.com", "password": "GucluParola123", "role": "student"}
    assert client.post("/api/v1/users", json={**base, "teacher_id": 1}, headers=admin_headers).status_code == 400
    assert client.post("/api/v1/users", json={**base, "student_id": 999}, headers=admin_headers).status_code == 404
    assert client.post("/api/v1/users", json={**base, "password": "kisa"}, headers=admin_headers).status_code == 422
    assert client.post("/api/v1/users", json={**base, "username": "a b"}, headers=admin_headers).status_code == 422
    assert client.post("/api/v1/users", json=base, headers=admin_headers).status_code == 201
    assert client.post("/api/v1/users", json=base, headers=admin_headers).status_code == 409


def test_profile_cannot_be_linked_twice(client, admin_headers):
    student = client.post(
        "/api/v1/students", json={"full_name": "Can Demir", "student_number": "100"}, headers=admin_headers
    ).json()
    payload = {"password": "GucluParola123", "role": "student", "student_id": student["id"]}
    first = client.post("/api/v1/users", json={**payload, "username": "can1", "email": "c1@example.com"}, headers=admin_headers)
    second = client.post("/api/v1/users", json={**payload, "username": "can2", "email": "c2@example.com"}, headers=admin_headers)
    assert first.status_code == 201
    assert second.status_code == 409
    usernames = [u["username"] for u in client.get("/api/v1/users", headers=admin_headers).json()]
    assert "can2" not in usernames


def test_only_admin_manages_users(client, make_teacher):
    _, teacher_headers = make_teacher()
    assert client.get("/api/v1/users", headers=teacher_headers).status_code == 403
    response = client.post(
        "/api/v1/users",
        json={"username": "x", "email": "x@example.com", "password": "GucluParola123", "role": "admin"},
        headers=teacher_headers,
    )
    assert response.status_code == 403


def test_deactivating_user_invalidates_tokens(client, db, admin_headers):
    user = create_user(db, "veli", UserRole.TEACHER)
    headers = auth_headers(client, "veli")
    response = client.patch(f"/api/v1/users/{user.id}", json={"is_active": False}, headers=admin_headers)
    assert response.status_code == 200
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 401


def test_admin_cannot_delete_or_deactivate_self(client, admin_headers):
    me = client.get("/api/v1/auth/me", headers=admin_headers).json()
    assert client.delete(f"/api/v1/users/{me['id']}", headers=admin_headers).status_code == 400
    assert client.patch(f"/api/v1/users/{me['id']}", json={"is_active": False}, headers=admin_headers).status_code == 400


def test_delete_user_keeps_profile(client, admin_headers, make_teacher):
    teacher, _ = make_teacher("silinecek")
    users = client.get("/api/v1/users", params={"role": "teacher"}, headers=admin_headers).json()
    assert client.delete(f"/api/v1/users/{users[0]['id']}", headers=admin_headers).status_code == 204
    profile = client.get(f"/api/v1/teachers/{teacher.id}", headers=admin_headers).json()
    assert profile["user_id"] is None
