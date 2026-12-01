from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url

from app.core.config import Settings
from app.database.migrate import run_migrations
from app.models.enums import UserRole
from app.models.user import User
from app.services.user_service import ensure_first_admin
from tests.conftest import TEST_DATABASE_URL, drop_database, ensure_database


def test_health_reports_database_ok(client):
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["database"] == "ok"


def test_swagger_docs_available(client):
    assert client.get("/docs").status_code == 200
    schema = client.get("/openapi.json").json()
    assert "/api/v1/students" in schema["paths"]
    assert "OAuth2PasswordBearer" in schema["components"]["securitySchemes"]


def test_legacy_database_keeps_existing_students():
    """İlk sürümde (Alembic öncesi) oluşturulmuş veritabanı taşınırken öğrenci kayıtları korunmalı."""
    legacy_url = str(make_url(TEST_DATABASE_URL).set(database="faceattend_legacy_test").render_as_string(hide_password=False))
    drop_database(legacy_url)
    ensure_database(legacy_url)
    engine = create_engine(legacy_url)
    try:
        with engine.begin() as connection:
            # İlk sürümdeki create_all çıktısının birebir aynısı
            connection.execute(text("""
                CREATE TABLE students (
                    id SERIAL PRIMARY KEY,
                    full_name VARCHAR(150) NOT NULL,
                    student_number VARCHAR(30) NOT NULL,
                    email VARCHAR(150) UNIQUE,
                    created_at TIMESTAMP WITH TIME ZONE DEFAULT now()
                )
            """))
            connection.execute(text("CREATE INDEX ix_students_id ON students (id)"))
            connection.execute(text("CREATE UNIQUE INDEX ix_students_student_number ON students (student_number)"))
            connection.execute(text(
                "INSERT INTO students (full_name, student_number) VALUES ('Eski Kayıt 1', 'L1'), ('Eski Kayıt 2', 'L2')"
            ))

        run_migrations(legacy_url)
        run_migrations(legacy_url)  # ikinci çalıştırma hiçbir şeyi bozmamalı

        with engine.connect() as connection:
            names = connection.execute(text("SELECT full_name FROM students ORDER BY id")).scalars().all()
            version = connection.scalar(text("SELECT version_num FROM alembic_version"))
        assert names == ["Eski Kayıt 1", "Eski Kayıt 2"]
        assert version == "0004"
        tables = set(inspect(engine).get_table_names())
        assert {"users", "teachers", "courses", "attendance_records", "face_enrollments"} <= tables
        assert "user_id" in {c["name"] for c in inspect(engine).get_columns("students")}
    finally:
        engine.dispose()
        drop_database(legacy_url)


def test_first_admin_created_only_once(db):
    settings = Settings(first_admin_password="IlkAdmin12345", first_admin_username="kurucu")  # noqa: S106 (test verisi)
    ensure_first_admin(db, settings)
    ensure_first_admin(db, settings)
    admins = db.query(User).filter(User.role == UserRole.ADMIN).all()
    assert [a.username for a in admins] == ["kurucu"]
    assert admins[0].hashed_password != "IlkAdmin12345"  # noqa: S105 (test verisi)


def test_first_admin_skipped_without_password(db):
    ensure_first_admin(db, Settings(first_admin_password=None))
    assert db.query(User).count() == 0
