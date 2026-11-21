"""FaceAttend API için küçük önizleme testleri.

Gerçek PostgreSQL yerine bellekte çalışan SQLite kullanır; Docker gerekmez.
Çalıştırmak için:  python -m pytest -v
"""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database.connection import Base
from app.database.dependencies import get_db
from app.main import app

engine = create_engine(
    "sqlite://",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture
def client():
    Base.metadata.create_all(bind=engine)
    app.dependency_overrides[get_db] = override_get_db
    # Context manager kullanılmıyor: startup olayı gerçek Postgres'e bağlanmasın.
    yield TestClient(app)
    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)


def test_health(client):
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_create_and_get_student(client):
    payload = {"full_name": "Ayşe Yılmaz", "student_number": "2026001", "email": "ayse@example.com"}
    created = client.post("/api/v1/students", json=payload)
    assert created.status_code == 201
    body = created.json()
    assert body["student_number"] == "2026001"
    assert "id" in body and "created_at" in body

    fetched = client.get(f"/api/v1/students/{body['id']}")
    assert fetched.status_code == 200
    assert fetched.json()["full_name"] == "Ayşe Yılmaz"


def test_list_students(client):
    client.post("/api/v1/students", json={"full_name": "Ali Kaya", "student_number": "1"})
    client.post("/api/v1/students", json={"full_name": "Zeynep Demir", "student_number": "2"})
    response = client.get("/api/v1/students")
    assert response.status_code == 200
    assert [s["student_number"] for s in response.json()] == ["1", "2"]


def test_duplicate_student_number_returns_409(client):
    payload = {"full_name": "Ali Kaya", "student_number": "42"}
    assert client.post("/api/v1/students", json=payload).status_code == 201
    assert client.post("/api/v1/students", json=payload).status_code == 409


def test_missing_student_returns_404(client):
    assert client.get("/api/v1/students/9999").status_code == 404


def test_invalid_payload_returns_422(client):
    response = client.post("/api/v1/students", json={"full_name": "A", "student_number": ""})
    assert response.status_code == 422
