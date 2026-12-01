"""Test altyapısı.

Testler gerçek PostgreSQL üzerinde, ayrı bir test veritabanında çalışır (varsayılan: faceattend_test).
Veritabanı yoksa oluşturulur ve şema Alembic migration'larıyla kurulur; böylece migration'lar da test edilir.
Her testten önce tüm tablolar boşaltılır. Tüm veriler sentetiktir.
"""

import os

from cryptography.fernet import Fernet

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL", "postgresql+psycopg://faceattend:devpassword@localhost:5432/faceattend_test"
)

# Güvenlik: testler tabloları boşaltır; yanlışlıkla gerçek veritabanında çalışmasın.
if not make_url(TEST_DATABASE_URL).database.endswith("_test"):
    raise RuntimeError("TEST_DATABASE_URL adı '_test' ile biten bir veritabanını göstermelidir.")

# Uygulama modülleri içe aktarılmadan önce ayarlanmalı (motor içe aktarılırken oluşturulur).
os.environ["DATABASE_URL"] = TEST_DATABASE_URL
os.environ["ENVIRONMENT"] = "test"
# Testlere özel geçici yüz şifreleme anahtarı (gerçek anahtar değildir, hiçbir yerde saklanmaz).
os.environ.setdefault("FACE_ENCRYPTION_KEY", Fernet.generate_key().decode())

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.core.security import hash_password  # noqa: E402
from app.database.connection import Base, SessionLocal  # noqa: E402
from app.database.migrate import run_migrations  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Student, Teacher, User  # noqa: E402
from app.models.enums import UserRole  # noqa: E402

DEFAULT_PASSWORD = "TestParola123"  # noqa: S105 (yalnızca test kullanıcıları)


def ensure_database(url: str) -> None:
    target = make_url(url)
    admin_engine = create_engine(target.set(database="postgres"), isolation_level="AUTOCOMMIT")
    try:
        with admin_engine.connect() as connection:
            exists = connection.scalar(
                text("SELECT 1 FROM pg_database WHERE datname = :name"), {"name": target.database}
            )
            if not exists:
                connection.execute(text(f'CREATE DATABASE "{target.database}"'))
    finally:
        admin_engine.dispose()


def drop_database(url: str) -> None:
    target = make_url(url)
    admin_engine = create_engine(target.set(database="postgres"), isolation_level="AUTOCOMMIT")
    try:
        with admin_engine.connect() as connection:
            connection.execute(text(f'DROP DATABASE IF EXISTS "{target.database}" WITH (FORCE)'))
    finally:
        admin_engine.dispose()


@pytest.fixture(scope="session", autouse=True)
def _migrated_database():
    ensure_database(TEST_DATABASE_URL)
    run_migrations(TEST_DATABASE_URL)


@pytest.fixture(autouse=True)
def _clean_tables(_migrated_database):
    tables = ", ".join(f'"{t.name}"' for t in Base.metadata.sorted_tables)
    with SessionLocal() as session:
        session.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
        session.commit()


@pytest.fixture
def db():
    with SessionLocal() as session:
        yield session


@pytest.fixture
def client():
    with TestClient(app) as test_client:
        yield test_client


def create_user(db, username: str, role: UserRole, password: str = DEFAULT_PASSWORD, profile=None) -> User:
    user = User(username=username, email=f"{username}@example.com", hashed_password=hash_password(password), role=role)
    db.add(user)
    db.flush()
    if profile is not None:
        profile.user_id = user.id
    db.commit()
    db.refresh(user)
    return user


def auth_headers(client: TestClient, username: str, password: str = DEFAULT_PASSWORD) -> dict[str, str]:
    response = client.post("/api/v1/auth/login", data={"username": username, "password": password})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


@pytest.fixture
def admin_headers(client, db):
    create_user(db, "admin", UserRole.ADMIN)
    return auth_headers(client, "admin")


@pytest.fixture
def make_teacher(client, db):
    """Öğretmen profili + hesabı oluşturur; (teacher, headers) döndürür."""

    def factory(name: str = "ogretmen"):
        teacher = Teacher(full_name=f"Öğretmen {name}", email=f"{name}.teacher@example.com")
        db.add(teacher)
        db.flush()
        create_user(db, name, UserRole.TEACHER, profile=teacher)
        return teacher, auth_headers(client, name)

    return factory


@pytest.fixture
def make_student_account(client, db):
    """Öğrenci profili + hesabı oluşturur; (student, headers) döndürür."""

    def factory(name: str = "ogrenci", number: str = "S001"):
        student = Student(full_name=f"Öğrenci {name}", student_number=number)
        db.add(student)
        db.flush()
        create_user(db, name, UserRole.STUDENT, profile=student)
        return student, auth_headers(client, name)

    return factory


@pytest.fixture
def fake_engine():
    """Gerçek model yerine sahte yüz motoru (birim/API testleri için)."""
    from app.face.engine import override_face_engine
    from tests.face_fakes import FakeFaceEngine

    engine = FakeFaceEngine()
    override_face_engine(engine)
    yield engine
    override_face_engine(None)


@pytest.fixture(autouse=True)
def _reset_warn_once():
    """Öğrenci kimlikleri her testte 1'den başladığı için 'bir kez uyar' durumu testler arasında sıfırlanır."""
    from app.services import recognition_service

    recognition_service._warned.clear()
    yield
