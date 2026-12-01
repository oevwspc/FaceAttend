# FaceAttend

Yüz tanıma destekli yoklama yönetim sistemi (bitirme projesi).

> Proje geliştirme aşamasındadır. Backend temeli (kimlik doğrulama, roller, öğrenci/öğretmen/ders/derslik
> yönetimi), yoklama sistemi (oturumlar, kayıtlar, düzeltme geçmişi, raporlar, CSV) ve yüz tanıma backend'i
> (rızaya dayalı yüz kaydı, WebSocket ile canlı tanıma, öğretmen onaylı inceleme) tamamdır.
> Web arayüzü (tarayıcı kamerası dahil) sonraki fazda eklenecektir.

## Hızlı başlangıç (Windows + Docker Desktop)

```powershell
Copy-Item .env.example .env
```

`.env` dosyasında en azından `JWT_SECRET_KEY` (rastgele, en az 32 karakter), `FIRST_ADMIN_PASSWORD` ve
`FACE_ENCRYPTION_KEY` değerlerini doldurun (bkz. [Yüz tanıma](#yüz-tanıma)). Yüz tanıma modellerini bir kez indirin:

```powershell
.venv\Scripts\python.exe scripts\download_models.py
```

Sonra:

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

Test türleri işaretlerle ayrılır:

| Tür | Nasıl çalışır | Komut |
|---|---|---|
| Birim ve veritabanı | sahte yüz motoru, gerçek PostgreSQL | `pytest -m "not real_models"` |
| Gerçek model | `models/` içindeki YuNet/SFace dosyaları (yoksa atlanır) | `pytest -m real_models` |
| WebSocket protokolü | TestClient ile uçtan uca, sahte motor | `pytest -m websocket` |
| Güvenlik / gizlilik | boyut bombası, bozuk mesaj, yetki, çıkış, anahtar değişimi | `pytest -m security` |

Sahte motorla geçen testler gerçek yüz tanımanın çalıştığını **kanıtlamaz**. Gerçek bir yüzle uçtan uca deneme
için, rıza vermiş kişilerin fotoğraflarını içeren yerel bir klasör verin (bu klasör depoya **eklenmez**):

```powershell
$env:FACEATTEND_TEST_FACES_DIR = "D:\rizali-fotograflar"; .venv\Scripts\python.exe -m pytest -m real_models -v
```

## Yüz tanıma

Ayrıntılı WebSocket protokolü: [docs/websocket-protocol.md](docs/websocket-protocol.md).
Yedekleme ve geri yükleme: [docs/backup-restore.md](docs/backup-restore.md).

### Kurulum

1. **Paketler:** `opencv-python-headless` 4.14, `numpy` ve `cryptography`; hepsi `requirements.txt` içinde.
2. **Modeller:** `python scripts/download_models.py` iki dosyayı `models/` klasörüne indirir ve SHA256 ile doğrular.
   Model dosyaları git'e eklenmez; Docker'da `./models` klasörü salt okunur bağlanır.

   | Model | Dosya | Boyut | Lisans |
   |---|---|---|---|
   | YuNet (yüz algılama) | `face_detection_yunet_2023mar.onnx` | 232 589 bayt | MIT, © 2020 Shiqi Yu |
   | SFace (yüz tanıma) | `face_recognition_sface_2021dec.onnx` | 38 696 353 bayt | Apache-2.0 |

   Kaynak: [opencv/opencv_zoo](https://github.com/opencv/opencv_zoo) (`models/face_detection_yunet` ve
   `models/face_recognition_sface`). SHA256 değerleri bu depodaki Git LFS işaretçilerinden alınmıştır; uygulama
   modelleri yüklerken dosyaları bu değerlerle doğrular. OpenCV 5.x bu YuNet sürümüyle (sabit giriş boyutu) uyumlu
   olmadığı için OpenCV 4.14'e sabitlenmiştir.
3. **Şifreleme anahtarı:** Yüz vektörleri veritabanında Fernet ile şifrelenir. Anahtarı **bir kez** üretin ve
   `.env` dosyasına `FACE_ENCRYPTION_KEY=...` olarak yazın:

   ```powershell
   .venv\Scripts\python.exe -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
   ```

   - Anahtar hiçbir zaman otomatik üretilmez ve git'e eklenmez.
   - Biçimi geçersiz bir anahtarla uygulama açılmaz.
   - Anahtar yoksa: `production` ortamında uygulama açılmaz; geliştirme ortamında açılır ama yüz uçları
     **503** döner.
   - Anahtarı veritabanı yedeklerinden **ayrı** ve güvenli bir yerde saklayın. Anahtar kaybolur veya değişirse eski
     yüz kayıtları çözülemez, tanımada kullanılmaz ve yeniden alınmaları gerekir.
   - Anahtar döndürme (rotation) bu sürümde yoktur.

Sağlık ucu (`/api/v1/health`), `face_recognition` alanında `ready`, `not_loaded` veya `unavailable` döndürür.

### Donanım (CPU)

GPU gerekmez. Aşağıdaki süreler 16 iş parçacıklı bir Intel dizüstü bilgisayarda, OpenCV 4.14 ve tek model örneğiyle
ölçülmüştür:

| İş | Süre |
|---|---|
| Yüz algılama, 640×480 kare | ~14 ms |
| Yüz algılama, 1280×720 kare | ~41 ms |
| Yüz başına SFace özellik çıkarma | ~9 ms |

Örneğin 1280×720 boyutunda, 5 yüzlü bir kare yaklaşık 90 ms'de işlenir. Eşzamanlı çıkarım sayısı
`FACE_MAX_CONCURRENT_INFERENCES` (varsayılan 2) ile sınırlıdır ve her model örneği yaklaşık 40 MB bellek kullanır.
Daha yavaş makinelerde `FACE_WS_MIN_FRAME_INTERVAL_MS` değerini artırın.

### Yüz kaydı (yalnızca admin)

1. **Kayıt başlatma:** `POST /api/v1/face-enrollments/students/{id}` ile başlatılır. Gövde
   `{"consent_confirmed": true}` olmalıdır; bu, öğrencinin **açık rızasının** beyanıdır. Rıza zamanı ve kaydeden
   admin saklanır.
2. **Örnek yükleme:** `POST .../students/{id}/samples` ile fotoğraflar tek tek yüklenir (en az 3, en fazla 10).
   İstek gövdesi doğrudan fotoğrafın kendisidir: `Content-Type: image/jpeg` veya `image/png` (multipart değil),
   en fazla 2 MB. Gövde yalnızca bellekte, kimlik doğrulamasından sonra okunur.
   Her fotoğraf için şu koşullar aranır:
   - tam olarak bir yüz,
   - algılama puanı ≥ 0.9,
   - yüz boyutu ≥ 80 piksel,
   - net görüntü,
   - önceki örneklerle tutarlılık.

   Fotoğraflar saklanmaz; yalnızca şifreli vektör saklanır.
3. **Etkinleştirme:** `POST .../activate` ile yapılır. Durum `GET .../students/{id}` ile görülür; öğrenci kendi
   kaydının durumunu görebilir.
4. **İptal:** `POST .../revoke` kaydı iptal eder ve yüz verisini hemen siler. `DELETE .../students/{id}` ise kaydı
   tamamen siler.

### Canlı tanıma ve karar politikası

Öğretmen, aktif oturum için WebSocket'e bağlanır ve kareleri gönderir. Her yüz ayrı ayrı değerlendirilir:

| Puan (kosinüs benzerliği) | Sonuç |
|---|---|
| ≥ `FACE_MATCH_HIGH_THRESHOLD` (0.50) | Yoklama `face` yöntemiyle hemen yazılır (`recognized_and_recorded`); 15 dk sonra gelen öğrenci `late` sayılır |
| `LOW` (0.363) ≤ puan < `HIGH` | Yoklama yazılmaz; öğretmen onayı için aday açılır (`pending_review`) |
| < `LOW` veya eşleşme yok | `unknown_face`; kimlik verilmez, hiçbir şey saklanmaz |

Aynı öğrenciye ikinci kayıt açılmaz (`duplicate_attendance`). Tanıma yalnızca **derse kayıtlı** ve yüz kaydı
**aktif** öğrencileri arar.

### İnceleme (öğretmen onayı)

- `GET /api/v1/attendance/sessions/{id}/candidates`: bekleyen adayları listeler.
- `POST .../candidates/{cid}/approve`: yoklamayı yazar. Onaylayan öğretmen `reviewed_by` alanına kaydedilir; geç
  kalma, adayın ilk görüldüğü zamana göre hesaplanır.
- `POST .../candidates/{cid}/reject`: adayı reddeder.

Kurallar:
- Bir aday yalnızca bir kez karara bağlanabilir.
- Reddedilen öğrenci için aynı oturumda sınır puanlı eşleşmeler yeniden aday açmaz (`unknown_face` döner).
  Yüksek puanlı eşleşme ise yine yoklama yazar.
- Öğrencinin kaydı zaten varsa aday `superseded` olur.
- Bekleyen aday varken `POST .../sessions/{id}/end` isteği **409** döner. `?force=true` ile bitirilirse adaylar
  `expired` olur ve bu öğrenciler `absent` sayılır.

### Eşiklerin anlamı ve kalibrasyon

- **`LOW = 0.363`:** OpenCV'nin SFace örnek kodundaki kosinüs eşiğidir (`cosine >= 0.363` → "aynı kişi"). Hangi
  veriyle türetildiği yayımlanmamıştır.
- **`HIGH = 0.50`:** **Kalibre edilmemiş, geçici bir değerdir.** Gerçek kullanımdan önce rıza vermiş katılımcılarla
  ölçülmelidir:

```powershell
.venv\Scripts\python.exe scripts\evaluate_thresholds.py --faces-dir D:\rizali-fotograflar --enroll-count 3
```

Betik, her kişi için ayrı bir klasör (`kişi/*.jpg`) bekler. Çıktısı:
- her eşik için **FAR** (başka birini kabul etme) ve **FRR** (kişinin kendisini reddetme) oranları, ayrı ayrı,
- yaklaşık EER,
- FAR ≤ %0.1 sağlayan en düşük eşik,
- `FAR@N`: dersteki öğrenci sayısına göre yanlış kabul tahmini (`--gallery-size N`, varsayılan 40).

Fotoğraflar kopyalanmaz ve saklanmaz. `HIGH` düşük FAR'a göre, `LOW` ise kabul edilebilir FRR'ye göre seçilir.

**FAR neden tek başına yetmez:** Betiğin FAR değeri 1:1 bir karşılaştırma içindir (bir yüz ↔ bir kişi). Canlı tanıma
ise bir yüzü derse kayıtlı **tüm** öğrencilerle karşılaştırır ve en iyisini seçer. Kayıtlı olmayan birinin en az bir
öğrenciyle yanlışlıkla eşleşme riski öğrenci sayısıyla artar; kabaca `1 − (1 − FAR)^N`. Örneğin 1:1 FAR %0,1 iken
40 kişilik bir derste bu risk yaklaşık %3,9'dur. Eşiği seçerken `FAR@N` sütununa, gerçek ders büyüklüğüyle bakın.
Bu tahmin karşılaştırmaların bağımsız olduğunu varsayar; birbirine benzeyen kişiler (örneğin ikizler) riski
artırabilir. Betik fotoğrafları canlı tanımadaki gibi 1280 piksele küçültmez.

### Sınırlılıklar

- **Gerçek bir yüzle tanıma henüz doğrulanmadı.** Faz 4 testleri gerçek YuNet ve SFace modellerini yüz olmayan
  görüntülerde ve OpenCV'nin kendi eşleştirme fonksiyonuyla karşılaştırarak denedi. Rıza vermiş bir katılımcının
  fotoğrafıyla uçtan uca deneme (kayıt → yüksek / sınır / bilinmeyen yollar) yapılmadı. Bu deneme
  `FACEATTEND_TEST_FACES_DIR` ve `scripts/evaluate_thresholds.py` ile yapılmalıdır.
- **Canlılık (liveness) tespiti yoktur.** Sistem basılı bir fotoğrafla veya ekrandaki bir görüntüyle kandırılabilir;
  bu yüzden öğretmen gözetiminde kullanılmalıdır.
- Işık, açı, maske, gözlük ve düşük çözünürlük doğruluğu düşürür. YuNet yaklaşık 10–300 piksellik yüzler için
  eğitilmiştir.
- Yüz tanıma modellerinin başarımı demografik gruplar arasında farklılık gösterebilir; eşikleri hedef kullanıcı
  kitlesiyle ölçün.
- Benzerlik puanları **olasılık değildir**.
- Şifreleme anahtarı döndürme (rotation) yoktur.
- Kareler saklanmadığı için bir tanıma sonradan görüntüyle doğrulanamaz. Denetim yalnızca yoklama kayıtları,
  adaylar ve işlem günlüğü üzerinden yapılabilir.
