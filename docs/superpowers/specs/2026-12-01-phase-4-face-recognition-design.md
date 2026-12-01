# Faz 4 — Gerçek zamanlı yüz tanıma: tasarım

Tarih: 2026-12-01 · Dal: `feature/phase-4-face-recognition` · Durum: **onaylandı (2026-12-01)**

> Kaynak: kullanıcının Faz 4 şartnamesi, bölüm 1–11. Test planı (§6) için şartnamede ayrı bir
> bölüm yok; **[varsayım]** olarak işaretlidir.
> "Benim kararım" diye işaretli maddeler kullanıcının değil, tasarımcının seçimidir.

## 1. Amaç ve neden

FaceAttend, bir bitirme projesi olarak, sınıftaki kameradan gelen görüntülerle öğrencinin yüzünü
tanıyıp yoklamayı kendiliğinden almayı hedefliyor. Faz 4'te bunun **backend kısmı** yapılır:
yüz kaydı (enrollment) API'si, YuNet + SFace tanıma hattı, WebSocket ucu, üç seviyeli karar
politikası ve öğretmenin onayladığı "inceleme bekleyen" eşleşmeler. Tarayıcı kamerası ve React
arayüzü Faz 5'tedir; bu fazda doğrulama otomatik testler ve bir komut satırı test istemcisiyle yapılır.

## 2. Hedefler, hedef dışı olanlar, başarısızlık sayılacaklar

**Hedefler**
- Yüz kaydı yaşam döngüsü: rıza → örnek toplama → etkinleştirme → durum → iptal → silme.
- WebSocket üzerinden kare alma, her karede birden çok yüzü bağımsız işleme.
- Üç seviyeli karar: yüksek puan → `record_attendance()`; sınır puan → inceleme kuyruğu; düşük → bilinmiyor.
- Öğretmenin bekleyen adayları listelemesi, onaylaması, reddetmesi.
- Eşik ayarı için tekrarlanabilir değerlendirme betiği (FAR / FRR ayrı ayrı).

**Hedef dışı**
- React arayüzü, tarayıcı kamerası (Faz 5).
- GPU desteği, canlılık (liveness / sahte yüz) tespiti — sınırlılık olarak belgelenir.
- Model eğitme veya ince ayar.

**Başarısızlık sayılacaklar (çalışsa bile)**
- Ham kare veya yüz görüntüsünün diske, veritabanına ya da loga yazılması.
- Şifreli/çözülmüş yüz temsilinin herhangi bir API cevabında görünmesi.
- Kimliği doğrulanmamış bir istemcinin yoklama kaydı oluşturabilmesi.
- `record_attendance()` / `arrival_status()` dışında ikinci bir yoklama yazma yolu
  (`record_attendance()`'a yalnızca §8'deki geriye uyumlu ekler yapılır).
- Mevcut öğrenci, ders ve yoklama kayıtlarının bozulması.

## 3. Mevcut durum (kodda bulunanlar)

- `face_enrollments` tablosu (migration 0002): `student_id` (UNIQUE — öğrenci başına tek satır),
  `encrypted_face_representation` (bytea), `embedding_model`, `sample_count`,
  `enrollment_status` (pending/active/revoked), `consent_given_at`, `consent_recorded_by`,
  `created_at`, `updated_at`. Tablo yeniden oluşturulmaz.
- `attendance_service.record_attendance(db, session, student_id, status, method, actor, confidence=None, allow_ended=False)`:
  oturumun `active` olduğunu ve öğrencinin derse kayıtlı olduğunu denetler, tekrar kaydı önler
  (`UNIQUE(student_id, attendance_session_id)` + IntegrityError yakalama), denetim kaydı yazar, commit eder.
- `arrival_status(session, at)`: `LATE_AFTER_MINUTES` (varsayılan 15) sonrası `late`.
- Yetki: `access.can_manage_course(user, course)` (admin veya dersin öğretmeni), JWT + `UserSession` doğrulaması `deps.get_auth_context` içinde.
- `.gitignore` zaten `.env`, `face_data/`, `*.jpg/*.png/*.mp4` içeriyor.

## 4. Yaklaşımlar

Temel teknoloji (YuNet + SFace, OpenCV, WebSocket, Fernet, PostgreSQL) şartnamede sabit. Açık kalan
"nasıl" seçimleri ve verilen kararlar:

| Konu | Seçenekler | Seçilen | Neden |
|---|---|---|---|
| Sınır puan ne olsun | A) hemen yaz · B) öğretmen onayı | **B** (kullanıcı, şartname §9) | Yanlış kişiye "var" yazmak kaçırmaktan kötü |
| Kayıt örneklerinin taşınması | HTTP multipart · WebSocket | **HTTP multipart, istek başına tek görüntü** (benim kararım) | Kayıt seyrek ve tek tek yapılır; hata mesajı her örnek için net döner; WebSocket canlı tanıma için ayrılır |
| Örneklerin saklanması | ortalama vektör · tüm örnek vektörleri | **Tüm örnekler, tek şifreli blob içinde** (benim kararım) | Mevcut tek-satır tablosuna uyar; eşleşmede en iyi örnek alınır (farklı açı/ışık daha iyi tutulur) |
| WebSocket kimlik doğrulama | sorgu dizesinde token · ilk mesajda token | **İlk mesajda token** (benim kararım) | Tarayıcı WebSocket'i başlık gönderemez; sorgu dizesi loglara düşer |
| Model dosyalarının konteynere girişi | imajda indirme · klasör bağlama | **`./models` salt okunur bağlama** (benim kararım) | Derleme sırasında ağ gerekmez; dosyalar bir kez onaylı indirilir |

## 5. Bileşenler

```
app/face/
  models.py        YuNet/SFace yükleme, dosya ve OpenCV sürüm denetimi (rotalardan ayrı)
  engine.py        detect(frame) → yüzler; embed(frame, face) → 128 boyutlu vektör; havuz + eşzamanlılık sınırı
  crypto.py        Fernet ile vektör listesini şifrele/çöz (FACE_ENCRYPTION_KEY)
  quality.py       kayıt örneği kalite denetimleri
  matcher.py       kosinüs benzerliği, en iyi aday, üç seviyeli karar
  image.py         bellek içi çözme, boyut/byte sınırları
app/services/
  enrollment_service.py    kayıt yaşam döngüsü
  recognition_service.py   karar → record_attendance() veya inceleme adayı
app/models/recognition_candidate.py
app/api/routes/face_enrollments.py
app/api/routes/recognition.py      (WebSocket + inceleme uçları)
app/database/migrations/versions/0004_recognition_candidates.py
scripts/download_models.py         onaylı indirme + SHA256 doğrulama
scripts/ws_test_client.py          komut satırı WebSocket test istemcisi
scripts/evaluate_thresholds.py     FAR/FRR değerlendirmesi
models/                            .onnx dosyaları (git'e girmez)
```

### 5.1 Modeller

- **YuNet**: `face_detection_yunet_2023mar.onnx` (fp32) — MIT lisansı, telif: Shiqi Yu.
  (2026may sürümü dinamik giriş şekilli ve OpenCV 5 ONNX Runtime motoruna yönelik; 4.x ile denenmiş
  olan 2023mar seçildi — benim kararım.)
- **SFace**: `face_recognition_sface_2021dec.onnx` (fp32) — Apache-2.0.
- Kaynak: `github.com/opencv/opencv_zoo`, `models/face_detection_yunet/` ve `models/face_recognition_sface/`.
- OpenCV Zoo **sağlama toplamı yayımlamıyor**. Bu nedenle: indirmeden önce boyutlar raporlanır ve
  kullanıcı onayı alınır; ilk onaylı indirmede SHA256 hesaplanıp `scripts/download_models.py` içine
  sabitlenir ve README'ye yazılır; uygulama açılışında dosya SHA256'sı bu değerle karşılaştırılır.
- Yükleme: süreç başına bir kez, tembel (ilk kullanımda). OpenCV `FaceDetectorYN` /
  `FaceRecognizerSF` nesneleri iş parçacığı güvenli kabul edilmez → **N adet model çifti içeren havuz**
  (N = `FACE_MAX_CONCURRENT_INFERENCES`, varsayılan 2). Dosya yoksa veya bozuksa: yüz uçları
  503 ve Türkçe açıklayıcı hata; sağlık ucunda `face_engine: "unavailable"`; diğer API'ler çalışmaya devam eder.
- Gerekli paketler: `opencv-python-headless`, `numpy`, `cryptography`. Yerel venv Python 3.14,
  Docker Python 3.12 — iki ortam için de tekerlek (wheel) varlığı kurulumdan önce doğrulanır.
- Bağımlılık eklemek ve model indirmek **kullanıcı onayından sonra** yapılır.

### 5.2 Görüntü işleme ve gizlilik

- Kare yalnızca bellekte çözülür (`cv2.imdecode`), kabul edilen biçimler JPEG ve PNG.
- Sınırlar (ayarlanabilir): en fazla 2 MB/kare; en fazla 1920×1080; en az 160×120.
  Daha büyük kare gerekirse en uzun kenar 1280'e küçültülür (CPU tasarrufu — benim kararım).
- İşlemden sonra tampon ve dizi referansları bırakılır; hiçbir yerde kare, kırpılmış yüz veya
  vektör loglanmaz. Loglarda yalnızca sayılar (yüz sayısı, süre, karar türü) yer alır.
- API cevapları görüntü döndürmez; yalnızca yüz kutusu koordinatları, karar ve benzerlik puanı.

### 5.3 Şifreleme

- `FACE_ENCRYPTION_KEY`: Fernet anahtarı (`python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`).
  `.env.example`'a boş değerle ve üretme komutuyla eklenir; `compose.yaml` ortamına geçirilir.
- Anahtar **biçimce geçersizse** uygulama açılmaz (ayar doğrulaması). Anahtar **yoksa**:
  `production`'da açılış hatası; `development`/`test`'te uygulama açılır, yüz uçları 503 döner
  ve açılışta uyarı loglanır. Anahtar hiçbir zaman otomatik üretilmez.
- Şifrelenen içerik: `{"v": 1, "model": "sface_2021dec", "dim": 128, "samples": [[...float32...], ...]}`
  benzeri ikili/JSON paket (biçim uygulayıcıya bırakıldı). Çözülemeyen kayıt (anahtar değişmiş)
  eşleşmeye katılmaz ve uyarı loglanır (öğrenci kimliği ile, içerik olmadan).
- Anahtar döndürme (rotation) bu fazda yok; sınırlılık olarak belgelenir.

### 5.4 Yüz kaydı API'si (`/api/v1/face-enrollments`)

Yetki: **yalnızca admin** (benim kararım — biyometrik veri; gerekirse sonra dersin öğretmenine açılabilir).
Öğrenci kendi kaydının yalnızca **durumunu** görebilir. Hiçbir cevapta şifreli veya çözülmüş temsil yok.

| Uç | İşlem |
|---|---|
| `POST /students/{student_id}` | Bekleyen kayıt oluştur. Gövde: `consent_confirmed: true` zorunlu (açık rıza beyanı). `consent_given_at=now`, `consent_recorded_by=admin`. Zaten varsa 409 (iptal edilmişse yeniden başlatma için önce silinmeli). |
| `POST /students/{student_id}/samples` | multipart tek görüntü. Kalite denetimi → vektör → mevcut listeye eklenir, şifrelenip yazılır, `sample_count` artar. Görüntü işlendikten sonra atılır. Yalnızca `pending` durumda. |
| `POST /students/{student_id}/activate` | Rıza var mı, en az `FACE_ENROLL_MIN_SAMPLES` (3) örnek var mı, örnekler birbiriyle tutarlı mı → `active`. |
| `GET /students/{student_id}` | Durum, örnek sayısı, model adı, rıza zamanı, tarihler. |
| `GET /` | Sayfalı liste (durum filtresi). |
| `POST /students/{student_id}/revoke` | `revoked`; tanımada artık kullanılmaz. Şifreli veri hemen silinir (benim kararım: iptal edilen biyometrik veriyi tutmanın gerekçesi yok). |
| `DELETE /students/{student_id}` | Satır tamamen silinir (biyometrik veri dahil). Denetim kaydına yalnızca "silindi" yazılır. |

Örnek kalite denetimleri (`quality.py`), Türkçe hata kodlarıyla 422:
- karede **tam olarak bir** yüz (0 → "yüz bulunamadı", >1 → "birden fazla yüz");
- YuNet algılama puanı ≥ `FACE_DETECTION_MIN_SCORE` (varsayılan 0.9 — benim kararım, ayarlanabilir);
- yüz kutusunun kısa kenarı ≥ 80 px;
- netlik: yüz bölgesinde Laplace varyansı ≥ eşik (bulanık örnek reddi; eşik ayarlanabilir);
- tutarlılık: ikinci ve sonraki örnekler önceki örneklerin en az birine ≥ `FACE_MATCH_LOW_THRESHOLD`
  benzerlikte olmalı (aynı kayda başka birinin yüzü karışmasın);
- en fazla `FACE_ENROLL_MAX_SAMPLES` (10) örnek.

### 5.5 Eşleştirme ve karar politikası

- Benzerlik: SFace özellik vektörleri arasında **kosinüs benzerliği** (`FaceRecognizerSF.match`,
  `FR_COSINE`). Yüksek = daha benzer. Öğrencinin puanı = kayıtlı örneklerinden en yükseği.
- Aday kümesi: yalnızca **o derse kayıtlı** ve kaydı **active** olan öğrenciler.
- Karar (her yüz için ayrı):
  - puan ≥ `FACE_MATCH_HIGH_THRESHOLD` → **recognized** → `record_attendance(..., status=arrival_status(session), method=FACE, actor=<öğretmen>, confidence=puan)`.
    `created=False` dönerse sonuç **already_recorded**.
  - `LOW ≤ puan < HIGH` → **pending_review** → inceleme adayı (aşağıda). Yoklama yazılmaz.
  - puan < LOW veya aday yok → **unknown**. Kimlik verilmez, hiçbir şey saklanmaz.
- Aynı karede iki yüz aynı öğrenciye eşleşirse yalnızca en yüksek puanlı yüz o öğrenciye atanır,
  diğeri **unknown** sayılır (benim kararım).
- Eşikler: `FACE_MATCH_LOW_THRESHOLD`, `FACE_MATCH_HIGH_THRESHOLD`, ayar doğrulaması `LOW < HIGH`.
  Başlangıç değerleri: LOW = OpenCV'nin SFace örnek kodundaki kosinüs eşiği (0.363 olarak biliniyor;
  **uygulamadan önce OpenCV kaynak kodundan doğrulanacak**). HIGH için yayımlanmış bir değer yok:
  varsayılan geçici bir değer konur, README'de "**kalibre edilmemiş**" diye açıkça yazılır ve
  `scripts/evaluate_thresholds.py` ile belirlenmesi istenir. Puanlar olasılık olarak sunulmaz.
- Değerlendirme betiği: rıza vermiş katılımcıların klasör yapısındaki fotoğrafları (`kişi/*.jpg`,
  depoya girmez) okur, kayıt/sorgu ayrımı yapar, tüm eşleşme puanlarını üretir; farklı eşiklerde
  FAR (başkasını kabul) ve FRR (kendini reddetme) tablosunu ayrı ayrı yazar. Görüntüleri kopyalamaz, saklamaz.

### 5.6 İnceleme adayları (yeni tablo, migration 0004)

`recognition_candidates`:
`id`, `attendance_session_id` (FK, CASCADE), `student_id` (FK, CASCADE), `similarity` (float),
`status` (pending / approved / rejected / superseded / expired), `detected_at`, `last_seen_at`,
`seen_count`, `decided_by` (FK users, SET NULL), `decided_at`, `attendance_record_id` (FK, SET NULL).
Kısmi benzersiz indeks: `(attendance_session_id, student_id) WHERE status = 'pending'` — aynı öğrenci
için oturumda tek bekleyen aday; yeni sınır eşleşme gelirse mevcut aday güncellenir
(`similarity = max`, `last_seen_at`, `seen_count++`), yeni satır açılmaz. Görüntü saklanmaz.

Kurallar:
- Öğrencinin zaten yoklaması varsa aday açılmaz (sonuç `already_recorded`).
- Sonradan yüksek puanlı eşleşme gelirse yoklama yazılır, bekleyen aday `superseded` olur.
- Bekleyen aday varken oturum bitirme isteği 409 ile reddedilir; `force=true` ile bitirilirse
  adaylar `expired` olur (ayrıntı §8; `end_session()` servisinin kendisi değişmez).

Uçlar (`/api/v1/attendance/sessions/{session_id}/candidates`, admin veya dersin öğretmeni):
- `GET` — liste (varsayılan `status=pending`).
- `GET /{candidate_id}` — ayrıntı (öğrenci adı/numarası, puan, zamanlar; görüntü yok).
- `POST /{candidate_id}/approve` — satır `SELECT ... FOR UPDATE` ile kilitlenir; aday `pending` mi,
  kayıt hâlâ `active` mi, öğrenci derse kayıtlı mı, oturum `active` mi denetlenir; sonra
  `record_attendance(..., status=arrival_status(session, at=candidate.detected_at), method=FACE,
  actor=onaylayan, confidence=similarity)`. Aday `approved`, `decided_by`, `decided_at`,
  `attendance_record_id` yazılır. Tekrar onay 409. Kayıt zaten varsa aday `superseded`, 409 değil
  bilgi dönülür.
- `POST /{candidate_id}/reject` — aynı kilitle; `rejected`, `decided_by`, `decided_at`; sonra onaylanamaz.
- Öğrenci rolü bu uçlara erişemez (kendi tanımasını onaylayamaz).

Not: onayın tek işlemde yapılması için `record_attendance()`'a eklenen `commit=False` ve
`reviewed_by` parametreleri ve savepoint kullanımı kullanılır — ayrıntı §8. Eşzamanlı iki onayın
yalnızca birinin başarılı olduğu testle doğrulanır.

### 5.7 WebSocket ucu (şartname §11)

Şartname şunları ister: öğretmeni doğrula, oturumu doğrula, kareleri sırayla işle, yapılandırılmış
sonuç dön; bilinmeyen yüz, inceleme bekleyen, başarılı kayıt, tekrar kayıt, hata ve kopma durumlarını
ele al; açık bir JSON şeması tanımla; protokolü örnek mesajlarla belgele. Sonuç türleri şartnamede
sabittir: `recognized_and_recorded`, `pending_review`, `unknown_face`, `duplicate_attendance`,
`no_face_detected`, `processing_busy`, `invalid_frame`, `session_closed`, `error`.

**Türlerin yerleşimi (benim kararım):** ilk dördü **yüz başına** sonuçtur (bir karede birden çok yüz
olabileceği için), kalan beşi **kare veya bağlantı** düzeyindedir:

| Tür | Düzey | Ne zaman |
|---|---|---|
| `recognized_and_recorded` | yüz | puan ≥ HIGH, `record_attendance()` yeni kayıt açtı |
| `duplicate_attendance` | yüz | puan ≥ HIGH (veya sınır puan) ama öğrencinin bu oturumda zaten kaydı var |
| `pending_review` | yüz | LOW ≤ puan < HIGH, inceleme adayı açıldı/güncellendi |
| `unknown_face` | yüz | puan < LOW veya aday yok |
| `no_face_detected` | kare | karede yüz yok |
| `invalid_frame` | kare | çözülemeyen, desteklenmeyen biçim, çok büyük/küçük kare |
| `processing_busy` | kare | önceki kare işlenirken gelen kare (atıldı) |
| `session_closed` | bağlantı | oturum aktif değil / bitti; ardından bağlantı kapanır |
| `error` | kare/bağlantı | kimlik doğrulama, yetki, model yok, beklenmeyen hata (Türkçe mesaj, iç ayrıntı yok) |

Kontrol mesajları (sonuç türü değil): istemci → `auth`; sunucu → `ready`.

`WS /api/v1/attendance/sessions/{session_id}/recognize`

Akış:
1. İstemci bağlanır; sunucu 5 sn içinde ilk metin mesajını bekler:
   `{"type": "auth", "token": "<JWT>"}`. Token `get_auth_context` ile aynı kurallarla doğrulanır
   (imza, süre, `UserSession` iptal edilmemiş, kullanıcı aktif). Kullanıcı admin veya dersin öğretmeni
   olmalı. Kimlik/yetki hatasında `error` (+ kapatma 4401 / 4403 / 4404); oturum aktif değilse
   `session_closed` (+ kapatma 4409).
2. Sunucu `{"type": "ready", "session_id": 12, "candidate_count": 28, "limits": {"max_frame_bytes": 2097152, "max_width": 1920, "max_height": 1080}}` gönderir.
   Bağlantıya özel aday vektör matrisi bellekte tutulur, 30 sn'de bir veya kayıt değişikliğinde yenilenir.
3. İstemci kareyi **ikili (binary) mesaj** olarak gönderir (JPEG/PNG baytları). `frame_id`
   sunucunun bağlantı içinde artırdığı sayaçtır (istemci kendi kimliğini gönderemez — basitlik; benim kararım).
4. Bağlantı başına tek kare işlenir: işlem sürerken gelen kare kuyruğa alınmaz, atılır ve
   `processing_busy` döner. İstemci her cevaptan sonra yeni kare gönderir.
5. Kare sonucu (en az bir yüz varsa):
   ```json
   {"type": "frame_result", "frame_id": 41, "processing_ms": 87, "faces": [
     {"result": "recognized_and_recorded", "box": [412, 120, 96, 118], "detection_score": 0.97,
      "student": {"id": 7, "student_number": "20210042", "full_name": "Ayşe Yılmaz"},
      "similarity": 0.71, "attendance_status": "present", "record_id": 305},
     {"result": "pending_review", "box": [120, 140, 88, 104], "detection_score": 0.93,
      "student": {"id": 9, "student_number": "20210057", "full_name": "Mehmet Kaya"},
      "similarity": 0.41, "candidate_id": 18},
     {"result": "duplicate_attendance", "box": [700, 132, 90, 110], "detection_score": 0.95,
      "student": {"id": 3, "student_number": "20210011", "full_name": "Elif Demir"},
      "similarity": 0.68, "attendance_status": "late", "record_id": 297},
     {"result": "unknown_face", "box": [900, 150, 80, 96], "detection_score": 0.91}
   ]}
   ```
   `unknown_face` için öğrenci ve benzerlik puanı **dönülmez** (en yakın adayın kimliği sızmasın).
   Yüz yoksa: `{"type": "no_face_detected", "frame_id": 42, "processing_ms": 35}`.
6. Kare hataları bağlantıyı koparmaz:
   `{"type": "invalid_frame", "frame_id": 43, "code": "decode_failed|unsupported_format|too_large|too_small", "message": "<Türkçe>"}`,
   `{"type": "processing_busy", "message": "<Türkçe>"}`,
   `{"type": "error", "code": "engine_unavailable|internal", "message": "<Türkçe>"}` — iç hata ayrıntısı, yığın izi, vektör yok.
7. Her karede oturum ve kullanıcı oturumu hâlâ geçerli mi denetlenir (en geç her 10 sn'de bir);
   oturum bitmişse `{"type": "session_closed", "message": "<Türkçe>"}` + kapatma (4409);
   kullanıcı oturumu iptal edilmişse `error` (`code: "unauthorized"`) + kapatma (4401).
   İstemci kopması (`WebSocketDisconnect`) sessizce ele alınır, bağlantı durumu bırakılır.
8. Ağır iş (`detect`/`embed`) iş parçacığı havuzunda çalışır; süreç genelinde eşzamanlı çıkarım
   `FACE_MAX_CONCURRENT_INFERENCES` ile sınırlıdır. Bağlantı kopunca durum ve vektörler bırakılır.
9. Aynı öğrenci için bağlantı içi kısa bellek: yoklaması yazılmış öğrenci tekrar görüldüğünde
   veritabanına gitmeden `already_recorded` döner.

Sabit mesaj boyutu sınırı: ikili mesaj > `FACE_MAX_FRAME_BYTES` → `too_large`.

### 5.8 Yeni ayarlar (`.env.example` ve `compose.yaml`)

`FACE_ENCRYPTION_KEY`, `FACE_MODELS_DIR` (varsayılan `models`), `FACE_MATCH_LOW_THRESHOLD`,
`FACE_MATCH_HIGH_THRESHOLD`, `FACE_DETECTION_MIN_SCORE`, `FACE_ENROLL_MIN_SAMPLES`,
`FACE_ENROLL_MAX_SAMPLES`, `FACE_MAX_FRAME_BYTES`, `FACE_MAX_CONCURRENT_INFERENCES`.

## 6. Test planı **[varsayım: şartnamede test bölümü yok]**

- **Birim (model gerektirmez):** karar politikası, eşik sınırları, aynı kişiye iki yüz, şifreleme
  gidiş-dönüş, bozuk anahtar, kalite denetimleri (sahte motorla), görüntü boyut/byte sınırları.
- **API (gerçek PostgreSQL `faceattend_test`, sahte motor):** kayıt yaşam döngüsü ve yetkiler, rıza
  olmadan etkinleştirme reddi, cevaplarda biyometrik alan olmaması, inceleme onay/ret, çift onay,
  bitmiş oturumda onay reddi, `superseded`/`expired` geçişleri, eşzamanlı iki onay (yarış).
- **WebSocket (TestClient):** şartnamedeki dokuz sonuç türünün her biri en az bir testle;
  kimliksiz/yanlış rol/pasif oturum kapatma kodları, kopan istemci, `unknown_face` cevabında
  öğrenci/puan olmaması, sonuçtan yoklama kaydı oluşması.
- **Gerçek modelle duman testi:** model dosyaları yoksa atlanır. Yüzsüz sentetik görüntüde
  `faces: []`; yüzlü görüntü depoya konmaz — `FACEATTEND_TEST_FACES_DIR` ortam değişkeniyle
  verilen yerel klasör varsa uçtan uca tanıma testi çalışır.
- **Mevcut testlerin tümü** geçmeye devam etmeli.
- Faz sonu kontrol listesi (izole Docker, uçtan uca betik, gerçek yığının sağlığı, rapor, kopya) aynen uygulanır.

## 7. Belgeler

README'ye (veya `docs/websocket-protocol.md`'ye, README'den bağlantıyla): kurulum (paketler, model
indirme, anahtar üretme), CPU gereksinimleri (çıkarım süresi ölçülüp yazılır), WebSocket protokolü —
**tüm mesaj türleri için örnek mesajlar ve kapatma kodları** (şartname §11), eşik değerlendirme yöntemi, sınırlılıklar (canlılık tespiti
yok, ışık/açı/maske etkisi, demografik başarım farkları olabilir, puanlar olasılık değil,
anahtar döndürme yok).

## 8. İnceleme sonrası kararlar

- **Elle "absent" yazılmış öğrenci sonra yüksek puanla tanınırsa:** kayıt değişmez, sonuç
  `already_recorded` olur ve mevcut durum (`attendance_status`) cevapta gösterilir. Öğretmenin
  bilinçli girdisi tanıma tarafından ezilmez; gerekirse mevcut düzeltme ucuyla değiştirilir. (benim kararım)
- **Bağımlılık ve model indirme onayı:** uygulama planında ayrı bir durak olarak yer alır. Paket
  sürümleri, tekerlek uyumluluğu, dosya adları, boyutlar, lisanslar ve hedef klasör raporlanır;
  kullanıcı onay verene kadar gerçek model gerektiren adımlar başlamaz. (benim kararım)
- **`record_attendance()` için küçük, geriye uyumlu ekler (kullanıcı kararı, 1A):**
  - tekrar (IntegrityError) durumunda `db.rollback()` yerine `db.begin_nested()` savepoint'i geri alınır;
    çağıranın aynı işlemdeki diğer değişiklikleri ve satır kilitleri korunur;
  - yalnızca anahtar sözcükle verilen `commit: bool = True` parametresi; `False` iken fonksiyon
    `flush` eder ama commit etmez, commit çağırana kalır;
  - yalnızca anahtar sözcükle verilen `reviewed_by: int | None = None`; verilirse kayda yazılır
    (onaylanan yüz kayıtlarında onaylayan öğretmen). Verilmezse mevcut davranış aynen sürer.
  - Varsayılanlarla davranış değişmez; mevcut tüm testler değişmeden geçmelidir. Bu ekler ikinci
    bir yazma yolu değildir — tek yol yine `record_attendance()`'tır.
  - Onay akışı: aday `FOR UPDATE` ile kilitlenir → denetimler → `record_attendance(..., commit=False, reviewed_by=onaylayan)`
    → aday güncellenir (`approved`/`superseded`, `attendance_record_id`) → tek `commit`. Hata olursa hepsi geri alınır.
    WebSocket'te yüksek puanla gelen eşleşmede bekleyen adayın `superseded` yapılması da aynı işlemde olur.
- **Bekleyen aday varken oturum bitirme (kullanıcı kararı, 2A):** `POST .../sessions/{id}/end`
  bekleyen aday varsa **409** döner: "N aday onay bekliyor; önce onaylayın/reddedin veya `force=true` ile bitirin."
  `force=true` ile: `end_session()` (değişmeden) çağrılır, ardından bekleyen adaylar `expired` olur ve
  bu öğrenciler `absent` kalır. Cevaba `expired_candidates` sayısı eklenir. `end_session()` servisi değişmez;
  denetim rotada yapılır. Bu, oturum bitirme ucunun mevcut davranışını yalnızca bekleyen aday varken değiştirir
  (Faz 3'te aday hiç yok, mevcut testler etkilenmez).
  §5.6'daki "oturum bittiğinde bekleyen adaylar `expired` olur" kuralı yalnızca `force=true` yolunda uygulanır.

## 9. Uygulayıcıya bırakılanlar

İç modül yapısının ayrıntıları, şifreli paketin tam biçimi, Laplace eşiğinin başlangıç değeri,
log mesajlarının metni, Pydantic şema adları, test dosyalarının bölünmesi.
