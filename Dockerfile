FROM python:3.12-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

COPY requirements.txt .

RUN pip install --no-cache-dir -r requirements.txt

COPY alembic.ini .
COPY app ./app

# Uygulama root olmayan bir kullanıcıyla çalışır.
RUN useradd --create-home --uid 10001 --shell /usr/sbin/nologin faceattend
USER faceattend

EXPOSE 8000

# Önce veritabanı şeması güncellenir (mevcut veriler korunur), sonra API başlar.
CMD ["sh", "-c", "python -m app.database.migrate && exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --ws-max-size 2400000"]
