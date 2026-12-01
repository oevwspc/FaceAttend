from app.models.enums import UserRole
from tests.conftest import DEFAULT_PASSWORD, auth_headers, create_user


def login(client, username, password=DEFAULT_PASSWORD):
    return client.post("/api/v1/auth/login", data={"username": username, "password": password})


def test_login_with_username_and_email(client, db):
    create_user(db, "zeynep", UserRole.ADMIN)
    by_username = login(client, "zeynep")
    by_email = login(client, "ZEYNEP@example.com")
    assert by_username.status_code == 200
    assert by_email.status_code == 200
    body = by_username.json()
    assert body["token_type"] == "bearer"  # noqa: S105 (OAuth2 token türü adı)
    assert body["user"]["role"] == "admin"
    assert "hashed_password" not in body["user"]


def test_login_rejects_wrong_password_and_unknown_user(client, db):
    create_user(db, "zeynep", UserRole.ADMIN)
    assert login(client, "zeynep", "yanlisParola").status_code == 401
    assert login(client, "olmayan", "herhangi123").status_code == 401


def test_inactive_user_cannot_login(client, db):
    user = create_user(db, "pasif", UserRole.TEACHER)
    user.is_active = False
    db.commit()
    assert login(client, "pasif").status_code == 401


def test_protected_endpoint_requires_valid_token(client):
    assert client.get("/api/v1/students").status_code == 401
    assert client.get("/api/v1/students", headers={"Authorization": "Bearer bozuk.anahtar"}).status_code == 401


def test_me_returns_profile(client, make_teacher):
    teacher, headers = make_teacher("mehmet")
    response = client.get("/api/v1/auth/me", headers=headers)
    assert response.status_code == 200
    body = response.json()
    assert body["role"] == "teacher"
    assert body["teacher_id"] == teacher.id
    assert body["full_name"] == "Öğretmen mehmet"


def test_logout_revokes_token(client, admin_headers):
    assert client.post("/api/v1/auth/logout", headers=admin_headers).status_code == 204
    assert client.get("/api/v1/auth/me", headers=admin_headers).status_code == 401


def test_change_password_revokes_other_sessions(client, db):
    create_user(db, "ali", UserRole.TEACHER)
    current = auth_headers(client, "ali")
    other = auth_headers(client, "ali")

    wrong = client.post(
        "/api/v1/auth/change-password",
        json={"current_password": "yanlis-parola", "new_password": "YeniParola456"},
        headers=current,
    )
    assert wrong.status_code == 400

    response = client.post(
        "/api/v1/auth/change-password",
        json={"current_password": DEFAULT_PASSWORD, "new_password": "YeniParola456"},
        headers=current,
    )
    assert response.status_code == 204
    assert client.get("/api/v1/auth/me", headers=current).status_code == 200
    assert client.get("/api/v1/auth/me", headers=other).status_code == 401
    assert login(client, "ali").status_code == 401
    assert login(client, "ali", "YeniParola456").status_code == 200


def test_list_and_revoke_sessions(client, db):
    create_user(db, "ali", UserRole.TEACHER)
    current = auth_headers(client, "ali")
    other = auth_headers(client, "ali")

    sessions = client.get("/api/v1/auth/sessions", headers=current).json()
    assert len(sessions) == 2
    assert sum(s["is_current"] for s in sessions) == 1
    other_id = next(s["id"] for s in sessions if not s["is_current"])

    assert client.delete(f"/api/v1/auth/sessions/{other_id}", headers=current).status_code == 204
    assert client.get("/api/v1/auth/me", headers=other).status_code == 401
    assert client.delete("/api/v1/auth/sessions/olmayan-oturum", headers=current).status_code == 404


def test_password_is_hashed(db):
    user = create_user(db, "gizli", UserRole.ADMIN)
    assert DEFAULT_PASSWORD not in user.hashed_password
    assert user.hashed_password.startswith("$argon2")
