"""Veritabanını en son şemaya taşır ve gerekiyorsa ilk yönetici hesabını oluşturur.

Kullanım:  python -m app.database.migrate

İlk sürümde tablolar Alembic olmadan (create_all) oluşturuluyordu. Böyle bir veritabanında
"students" tablosu vardır ama "alembic_version" yoktur. Bu durumda tablo silinmez; başlangıç
sürümü (0001) uygulanmış olarak işaretlenir ve yalnızca sonraki migration'lar çalışır.
Böylece mevcut öğrenci kayıtları korunur.
"""

import logging
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect

from app.core.config import get_settings

logger = logging.getLogger("faceattend.migrate")

PROJECT_ROOT = Path(__file__).resolve().parents[2]
BASELINE_REVISION = "0001"


def _alembic_config(database_url: str) -> Config:
    config = Config(str(PROJECT_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(PROJECT_ROOT / "app" / "database" / "migrations"))
    # ConfigParser "%" karakterini özel yorumlar; paroladaki % işaretleri için kaçış gerekir.
    config.set_main_option("sqlalchemy.url", database_url.replace("%", "%%"))
    config.attributes["configure_logger"] = False
    return config


def run_migrations(database_url: str | None = None) -> None:
    url = database_url or get_settings().database_url
    config = _alembic_config(url)

    engine = create_engine(url)
    try:
        tables = set(inspect(engine).get_table_names())
    finally:
        engine.dispose()

    if "students" in tables and "alembic_version" not in tables:
        logger.info("Alembic öncesi şema bulundu; başlangıç sürümü %s olarak işaretleniyor.", BASELINE_REVISION)
        command.stamp(config, BASELINE_REVISION)

    command.upgrade(config, "head")
    logger.info("Veritabanı şeması güncel.")


def main() -> None:
    logging.basicConfig(level=get_settings().log_level, format="%(levelname)s [%(name)s] %(message)s")
    run_migrations()

    from app.database.connection import SessionLocal
    from app.services.user_service import ensure_first_admin

    with SessionLocal() as db:
        ensure_first_admin(db, get_settings())


if __name__ == "__main__":
    main()
