# FaceAttend

Yüz tanıma destekli yoklama yönetim sistemi (bitirme projesi).

> Proje geliştirme aşamasındadır. Şu an backend temeli (kimlik doğrulama, roller, öğrenci/öğretmen/ders/derslik
> yönetimi) tamamdır. Yoklama, yüz tanıma ve web arayüzü sonraki fazlarda eklenecektir.

## Hızlı başlangıç (Windows + Docker Desktop)

```powershell
Copy-Item .env.example .env
```

`.env` dosyasında en azından `JWT_SECRET_KEY` (rastgele, en az 32 karakter) ve `FIRST_ADMIN_PASSWORD` değerlerini
doldurun, sonra:

```powershell
docker compose up -d --build
```

- API: http://localhost:8000
- Swagger dokümantasyonu: http://localhost:8000/docs — sağ üstteki **Authorize** ile `admin` ve
  `FIRST_ADMIN_PASSWORD` parolasıyla giriş yapın.

Durdurmak / yeniden başlatmak / logları görmek:

```powershell
docker compose down
docker compose restart api
docker compose logs -f api
```

`docker compose down` veritabanı verisini silmez (veri `postgres_data` biriminde kalır).

## Veritabanı migration'ları

Şema Alembic ile yönetilir. API konteyneri her açılışta `python -m app.database.migrate` çalıştırır:
eksik migration'ları uygular ve hiç admin yoksa `.env`'deki bilgilerle ilk yöneticiyi oluşturur.
Alembic öncesi oluşturulmuş eski bir veritabanı otomatik tanınır; mevcut öğrenci kayıtları korunur.

Yeni bir model değişikliğinden sonra migration üretmek için:

```powershell
.venv\Scripts\python.exe -m alembic revision --autogenerate -m "aciklama"
```

## Roller

| Rol | Yetkiler |
|---|---|
| admin | Tüm kullanıcılar, öğretmenler, öğrenciler, dersler, derslikler |
| teacher | Kendisine atanmış dersler ve bu derslere kayıtlı öğrenciler |
| student | Kendi profili ve kayıtlı olduğu dersler |

## Testler

Testler Docker'daki PostgreSQL'de ayrı bir `faceattend_test` veritabanında çalışır (yoksa otomatik oluşturulur).
Veritabanı konteyneri açık olmalıdır.

```powershell
.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
```

```powershell
.venv\Scripts\python.exe -m pytest -v
```
