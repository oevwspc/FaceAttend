# FaceAttend

Yüz tanıma destekli yoklama yönetim sistemi (bitirme projesi).

> Proje geliştirme aşamasındadır. Backend temeli (kimlik doğrulama, roller, öğrenci/öğretmen/ders/derslik
> yönetimi) ve yoklama sistemi (oturumlar, kayıtlar, düzeltme geçmişi, raporlar, CSV) tamamdır.
> Yüz tanıma ve web arayüzü sonraki fazlarda eklenecektir.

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

## Yoklama akışı

1. Öğretmen (veya admin) dersi ve dersliği seçerek oturum oluşturur: `POST /api/v1/attendance/sessions` → `planned`
2. Oturumu başlatır: `POST .../sessions/{id}/start` → `active`. Aynı ders veya derslikte aynı anda tek açık oturum olabilir.
3. Yoklama alınır: manuel olarak `POST .../sessions/{id}/records` (Faz 4'te yüz tanıma da aynı servisi kullanacak).
   - Öğrenci derse kayıtlı değilse kayıt reddedilir (400).
   - Öğrencinin bu oturumda zaten kaydı varsa yeni kayıt açılmaz; mevcut kayıt döner (`created: false`).
     Veritabanındaki `UNIQUE(student_id, attendance_session_id)` kısıtı eşzamanlı isteklerde de tekrarı engeller.
4. Oturum bitirilir: `POST .../sessions/{id}/end` → `ended`. Kaydı olmayan kayıtlı öğrenciler otomatik
   `absent` (yöntem: `system`) işaretlenir (`mark_absent=false` ile kapatılabilir).
5. Öğretmen kayıtları düzeltebilir: `PATCH /api/v1/attendance/records/{id}`. Her düzeltme önceki/yeni durum,
   gerekçe ve düzelten kullanıcıyla birlikte geçmişe yazılır.

Durumlar: `present` (var), `late` (geç), `absent` (yok), `excused` (mazeretli).
Yüz tanımayla gelen öğrenci, oturum başladıktan `LATE_AFTER_MINUTES` (varsayılan 15) dakika sonra gelirse `late` sayılır.

**Katılım oranı** = (present + late) / (present + late + absent). Mazeretli kayıtlar hesaba katılmaz.

**Raporlar:** `/api/v1/reports/summary`, `/reports/courses/{id}`, `/reports/students/{id}` ve
`/reports/export.csv` (Excel uyumlu: `;` ayırıcı, UTF-8 BOM). Tarih filtreleri `Europe/Istanbul` saatine göredir.
Pano verileri `/api/v1/dashboard` ucundan veritabanından anlık hesaplanır.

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
