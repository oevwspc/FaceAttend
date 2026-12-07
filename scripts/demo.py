"""Akademik sunum için ayrı bir demo veritabanı kurar, demo API'sini çalıştırır ve kurgusal veri yükler.

Demo, geliştirme veritabanından AYRI bir veritabanında çalışır (varsayılan: `faceattend_demo`, aynı PostgreSQL
sunucusunda). Gerçek veritabanına dokunulmaz. Bağlantı bilgileri `.env` dosyasındaki DATABASE_URL'den alınır;
yalnızca veritabanı adı değiştirilir.

Tüm demo hesapları aynı parolayı kullanır. Parola DEMO_PASSWORD ortam değişkeninden okunur, yoksa sorulur.
Parola hiçbir yere yazılmaz ve ekrana basılmaz.

Kullanım (proje kök klasöründen, sırayla):
    python scripts/demo.py reset            # demo veritabanını SİLİP yeniden oluşturur + demo_admin hesabı
    python scripts/demo.py serve            # demo API'si: http://127.0.0.1:8001 (ayrı bir terminalde açık kalır)
    python scripts/demo.py seed             # kurgusal ders/öğrenci/öğretmen verisini API üzerinden yükler
"""

import argparse
import getpass
import os
import re
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

DEFAULT_DATABASE = "faceattend_demo"
DEFAULT_PORT = 8001
DEMO_NAME_PATTERN = re.compile(r"^[a-z0-9_]+_demo$")
MIN_PASSWORD_LENGTH = 8

ADMIN_USERNAME = "demo_admin"
TEACHER_USERNAME = "demo_hoca"
OTHER_TEACHER_USERNAME = "demo_hoca2"
STUDENT_USERNAME = "demo_ogrenci"

# Tamamen kurgusal veri. Gerçek kişilere ait değildir; e-postalar ayrılmış example.com alan adını kullanır.
CLASSROOMS = [("DEMO-A101", 40), ("DEMO-B202", 25)]
TEACHERS = [("Dr. Selin Demo", "selin.demo@example.com"), ("Dr. Kerem Örnek", "kerem.ornek@example.com")]
STUDENTS = [
    ("Ada Örnek", "DEMO001"),
    ("Bora Deneme", "DEMO002"),
    ("Cem Kurgu", "DEMO003"),
    ("Deniz Örnek", "DEMO004"),
    ("Ece Deneme", "DEMO005"),
    ("Fırat Kurgu", "DEMO006"),
]


class DemoError(Exception):
    pass


def demo_database_url(source_url: str, database: str):
    """Kaynak bağlantı adresinden yalnızca veritabanı adı değiştirilmiş demo adresini döndürür.

    Gerçek veritabanını yanlışlıkla silmemek için ad `_demo` ile bitmeli ve kaynak veritabanından farklı olmalıdır.
    """
    from sqlalchemy.engine import make_url

    if not DEMO_NAME_PATTERN.fullmatch(database):
        raise DemoError(f"Demo veritabanı adı küçük harf/rakam/_ içermeli ve '_demo' ile bitmelidir: {database!r}")
    source = make_url(source_url)
    if source.database == database:
        raise DemoError("Demo veritabanı, .env'deki ana veritabanıyla aynı olamaz.")
    return source.set(database=database)


def _target(database: str):
    from app.core.config import get_settings

    return demo_database_url(get_settings().database_url, database)


def _password(confirm: bool) -> str:
    password = os.environ.get("DEMO_PASSWORD")
    if not password:
        password = getpass.getpass("Demo hesapları için parola: ")
        if confirm and getpass.getpass("Parola (tekrar): ") != password:
            raise DemoError("Parolalar eşleşmedi.")
    if len(password) < MIN_PASSWORD_LENGTH:
        raise DemoError(f"Demo parolası en az {MIN_PASSWORD_LENGTH} karakter olmalıdır.")
    return password


# --- reset ---------------------------------------------------------------------------------------------------


def reset(args: argparse.Namespace) -> int:
    from sqlalchemy import create_engine, text
    from sqlalchemy.orm import Session

    target = _target(args.database)
    shown = target.render_as_string(hide_password=True)
    if not args.yes:
        answer = input(f"'{shown}' veritabanı SİLİNİP yeniden oluşturulacak. Devam? [e/H] ")
        if answer.strip().lower() not in {"e", "evet", "y", "yes"}:
            print("İptal edildi.")
            return 1
    password = _password(confirm=True)

    admin_engine = create_engine(target.set(database="postgres"), isolation_level="AUTOCOMMIT")
    try:
        with admin_engine.connect() as connection:
            # Ad DEMO_NAME_PATTERN ile doğrulandı; tırnak içinde güvenle kullanılabilir.
            connection.execute(text(f'DROP DATABASE IF EXISTS "{args.database}" WITH (FORCE)'))
            connection.execute(text(f'CREATE DATABASE "{args.database}"'))
    finally:
        admin_engine.dispose()
    print(f"Veritabanı yeniden oluşturuldu: {shown}")

    from app.database.migrate import run_migrations

    url = target.render_as_string(hide_password=False)
    run_migrations(url)
    print("Migration'lar uygulandı (Alembic head).")

    from app.core.security import hash_password
    from app.models.enums import UserRole
    from app.models.user import User

    engine = create_engine(url)
    try:
        with Session(engine) as db:
            db.add(
                User(
                    username=ADMIN_USERNAME,
                    email="demo.admin@example.com",
                    hashed_password=hash_password(password),
                    role=UserRole.ADMIN,
                )
            )
            db.commit()
    finally:
        engine.dispose()
    print(f"Yönetici hesabı oluşturuldu: {ADMIN_USERNAME}")
    print("Sonraki adım: python scripts/demo.py serve   (ardından başka bir terminalde: python scripts/demo.py seed)")
    return 0


# --- serve ---------------------------------------------------------------------------------------------------


def serve(args: argparse.Namespace) -> int:
    from sqlalchemy import create_engine, text

    target = _target(args.database)
    url = target.render_as_string(hide_password=False)
    engine = create_engine(url)
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1 FROM alembic_version"))
    except Exception:
        raise DemoError("Demo veritabanı hazır değil. Önce: python scripts/demo.py reset") from None
    finally:
        engine.dispose()

    env = {**os.environ, "DATABASE_URL": url}
    print(f"Demo API: http://127.0.0.1:{args.port}  (Swagger: http://127.0.0.1:{args.port}/docs). Durdurmak: Ctrl+C")
    command = [
        sys.executable, "-m", "uvicorn", "app.main:app",
        "--host", "127.0.0.1", "--port", str(args.port), "--ws-max-size", "2400000",
    ]
    try:
        return subprocess.call(command, cwd=PROJECT_ROOT, env=env)  # noqa: S603 (sabit komut)
    except KeyboardInterrupt:
        return 0


# --- seed ----------------------------------------------------------------------------------------------------


class Api:
    def __init__(self, base_url: str):
        import httpx

        self.client = httpx.Client(base_url=base_url.rstrip("/"), timeout=30)
        self.headers: dict[str, str] = {}

    def login(self, username: str, password: str) -> None:
        response = self.client.post("/api/v1/auth/login", data={"username": username, "password": password})
        if response.status_code != 200:
            raise DemoError(f"{username} ile giriş yapılamadı (HTTP {response.status_code}).")
        self.headers = {"Authorization": f"Bearer {response.json()['access_token']}"}

    def call(self, method: str, path: str, json=None, expected=(200, 201)):
        response = self.client.request(method, path, json=json, headers=self.headers)
        if response.status_code not in expected:
            raise DemoError(f"{method} {path} → HTTP {response.status_code}: {response.text}")
        return response.json() if response.content else None


def seed(args: argparse.Namespace) -> int:
    password = _password(confirm=False)
    api = Api(args.base_url)
    try:
        api.client.get("/api/v1/health")
    except Exception:
        raise DemoError(f"Demo API'sine ulaşılamadı: {args.base_url}. Önce: python scripts/demo.py serve") from None
    api.login(ADMIN_USERNAME, password)

    existing = api.client.get("/api/v1/students?limit=1", headers=api.headers).headers.get("X-Total-Count")
    if existing and int(existing) > 0:
        raise DemoError("Demo veritabanında zaten veri var. Baştan kurmak için: python scripts/demo.py reset")

    rooms = [api.call("POST", "/api/v1/classrooms", {"classroom_name": n, "capacity": c}) for n, c in CLASSROOMS]
    teachers = [api.call("POST", "/api/v1/teachers", {"full_name": n, "email": e}) for n, e in TEACHERS]
    students = [
        api.call("POST", "/api/v1/students", {"full_name": n, "student_number": s, "email": f"{s.lower()}@example.com"})
        for n, s in STUDENTS
    ]
    ids = [s["id"] for s in students]

    accounts = [
        (TEACHER_USERNAME, "teacher", {"teacher_id": teachers[0]["id"]}),
        (OTHER_TEACHER_USERNAME, "teacher", {"teacher_id": teachers[1]["id"]}),
        (STUDENT_USERNAME, "student", {"student_id": ids[0]}),
    ]
    for username, role, link in accounts:
        api.call(
            "POST",
            "/api/v1/users",
            {"username": username, "email": f"{username}@example.com", "password": password, "role": role, **link},
        )

    se = api.call(
        "POST", "/api/v1/courses",
        {"course_name": "Yazılım Mühendisliği", "course_code": "DEMO101", "teacher_id": teachers[0]["id"]},
    )
    db_course = api.call(
        "POST", "/api/v1/courses",
        {"course_name": "Veritabanı Sistemleri", "course_code": "DEMO102", "teacher_id": teachers[1]["id"]},
    )
    api.call("POST", f"/api/v1/courses/{se['id']}/students", {"student_ids": ids[:5]})
    api.call("POST", f"/api/v1/courses/{db_course['id']}/students", {"student_ids": ids[3:]})
    api.call(
        "POST", f"/api/v1/courses/{se['id']}/schedules",
        {"classroom_id": rooms[0]["id"], "weekday": 0, "start_time": "09:00", "end_time": "10:50"},
    )
    api.call(
        "POST", f"/api/v1/courses/{db_course['id']}/schedules",
        {"classroom_id": rooms[1]["id"], "weekday": 2, "start_time": "13:00", "end_time": "14:50"},
    )

    # Raporlarda veri görünsün diye bir oturum öğretmen hesabıyla, MANUEL yoklamayla tamamlanır.
    api.login(TEACHER_USERNAME, password)
    past = api.call("POST", "/api/v1/attendance/sessions", {"course_id": se["id"], "classroom_id": rooms[0]["id"]})
    base = f"/api/v1/attendance/sessions/{past['id']}"
    api.call("POST", f"{base}/start")
    for student_id, status in ((ids[0], "present"), (ids[1], "late"), (ids[2], "excused")):
        api.call("POST", f"{base}/records", {"student_id": student_id, "attendance_status": status})
    ended = api.call("POST", f"{base}/end")
    live = api.call("POST", "/api/v1/attendance/sessions", {"course_id": se["id"], "classroom_id": rooms[0]["id"]})

    print("Demo verisi yüklendi (tamamen kurgusal):")
    print(f"  Hesaplar: {ADMIN_USERNAME} (admin), {TEACHER_USERNAME} (DEMO101 öğretmeni), "
          f"{OTHER_TEACHER_USERNAME} (DEMO102 öğretmeni), {STUDENT_USERNAME} (öğrenci: {STUDENTS[0][0]})")
    print(f"  Dersler: DEMO101 (id {se['id']}, 5 öğrenci), DEMO102 (id {db_course['id']}, 3 öğrenci)")
    print(f"  Tamamlanmış oturum: id {past['id']} — 3 manuel kayıt, {ended['marked_absent']} öğrenci otomatik devamsız")
    print(f"  Canlı demo için planlanmış oturum: id {live['id']} (DEMO101, {CLASSROOMS[0][0]})")
    return 0


# --- giriş noktası -------------------------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)

    p_reset = sub.add_parser("reset", help="Demo veritabanını silip yeniden oluşturur, demo_admin hesabını ekler")
    p_reset.add_argument("--database", default=DEFAULT_DATABASE)
    p_reset.add_argument("--yes", action="store_true", help="Onay sormadan devam et")
    p_reset.set_defaults(func=reset)

    p_serve = sub.add_parser("serve", help="Demo API'sini demo veritabanıyla çalıştırır")
    p_serve.add_argument("--database", default=DEFAULT_DATABASE)
    p_serve.add_argument("--port", type=int, default=DEFAULT_PORT)
    p_serve.set_defaults(func=serve)

    p_seed = sub.add_parser("seed", help="Kurgusal demo verisini API üzerinden yükler")
    p_seed.add_argument("--base-url", default=f"http://127.0.0.1:{DEFAULT_PORT}")
    p_seed.set_defaults(func=seed)
    return parser


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    args = build_parser().parse_args()
    try:
        return args.func(args)
    except DemoError as error:
        print(f"Hata: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
