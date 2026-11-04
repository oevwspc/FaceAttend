
from sqlalchemy import text
from app.database.connection import engine

try:
    with engine.connect() as connection:
        result = connection.execute(text("SELECT 1"))
        print("PostgreSQL bağlantısı başarılı:", result.scalar())
except Exception as error:
    print("Veritabanı bağlantı hatası:", error)
