# Faz 4 — Gerçek Zamanlı Yüz Tanıma: Uygulama Planı

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** FastAPI backend'ine YuNet + SFace yüz tanıma hattı, yüz kaydı API'si, WebSocket ile canlı tanıma, üç seviyeli karar politikası ve öğretmen onaylı inceleme adaylarını eklemek.

**Architecture:** Model ve görüntü işleme `app/face/` paketinde, rotalardan ayrı durur; testler aynı arayüzü uygulayan sahte bir motorla (gerçek model olmadan) çalışır. Yoklama yazmanın tek yolu mevcut `record_attendance()`'tır; ona yalnızca geriye uyumlu üç ek yapılır. WebSocket ucu her bağlantıda tek kare işler, ağır işi iş parçacığı havuzunda süreç geneli bir sınırlayıcıyla yürütür.

**Tech Stack:** Python (yerel venv 3.14, Docker 3.12), FastAPI, SQLAlchemy 2, Alembic, PostgreSQL 16, OpenCV (`opencv-python-headless`), NumPy, `cryptography` (Fernet), pytest + Starlette TestClient.

**Spec:** `docs/superpowers/specs/2026-12-01-phase-4-face-recognition-design.md` (onaylı). Uygulayıcı planla birlikte okur.

## Global Constraints

- Ham kare, kırpılmış yüz, yüz vektörü hiçbir zaman diske, veritabanına (şifreli `encrypted_face_representation` dışında) veya loga yazılmaz; API/WS cevaplarında görüntü veya vektör yoktur.
- Kullanıcıya dönen tüm hata mesajları Türkçe; kod tanımlayıcıları İngilizce.
- `FACE_ENCRYPTION_KEY` asla otomatik üretilmez, koda gömülmez, loglanmaz.
- Yoklama yalnızca `attendance_service.record_attendance()` ile yazılır; `end_session()` ve `arrival_status()` değişmez.
- `record_attendance()` varsayılan parametrelerle bugünkü davranışını aynen korur; mevcut tüm testler değişmeden geçer.
- `face_enrollments` tablosu yeniden oluşturulmaz; yeni şema yalnızca migration `0004` ile gelir.
- Benzerlik: kosinüs, yüksek = daha benzer; puanlar olasılık olarak sunulmaz.
- Sonuç türleri tam olarak: `recognized_and_recorded`, `pending_review`, `unknown_face`, `duplicate_attendance`, `no_face_detected`, `processing_busy`, `invalid_frame`, `session_closed`, `error`.
- WS kapatma kodları: 4401 kimlik, 4403 yetki, 4404 oturum yok, 4409 oturum aktif değil/bitti, 4503 yüz tanıma kullanılamıyor.
- Varsayılan ayarlar: LOW 0.363 (Görev 0'da OpenCV kaynağından doğrulanır), HIGH 0.50 (**kalibre edilmemiş, geçici**), algılama ≥ 0.9, yüz kısa kenarı ≥ 80 px, netlik ≥ 50.0, örnek 3–10, kare ≤ 2 MB, en büyük 1920×1080 (uzun×kısa kenar), en küçük 160×120, uzun kenarı 1280'den büyük kare 1280'e küçültülür, eşzamanlı çıkarım 2.
- WS kare sıklığı: bağlantı başına iki kare arasında en az `FACE_WS_MIN_FRAME_INTERVAL_MS` (varsayılan 200 ms, en fazla ~5 kare/sn); daha sık gelen kare `processing_busy` ile atılır.
- WS yeniden denetimi şunların hepsini kapsar: oturum `active`, `UserSession` geçerli, kullanıcı `is_active`, kullanıcı hâlâ `can_manage_course` (ders başka öğretmene verilirse 4403).
- Test kategorileri `pytest.ini`'de kayıtlı işaretlerle ayrılır: `real_models` (gerçek YuNet/SFace dosyaları gerekir; yoksa atlanır), `websocket`, `security`; işaretsiz testler birim/veritabanı testleridir. Sahte motorla geçen testler "gerçek tanıma çalışıyor" kanıtı sayılmaz.
- Testler gerçek PostgreSQL `faceattend_test` üzerinde: `.venv/Scripts/python.exe -m pytest` (Docker'daki `faceattend-db` çalışıyor olmalı).
- Her görevin sonunda tüm test paketi geçer; commit mesajları Türkçe, `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>` satırıyla biter.

## Review Focus

1. **Sıkıştırma bombası:** 2 MB altında ama başlığında 30000×30000 boyut bildiren PNG/JPEG → tam çözülmeden `invalid_frame` / `too_large`. (Test: Görev 3)
2. **Bozuk protokol:** JSON olmayan `auth` mesajı, `auth` yerine ikili veri, kimlik doğrulamadan sonra gelen metin mesajı → `error` mesajı, sunucu çökmez, bağlantı kuralına göre kapanır/sürer. (Test: Görev 10)
3. **Bağlantı sırasında değişen kayıt:** öğrencinin yüz kaydı iptal edilir veya dersten çıkarılırsa, sonraki karelerde yoklama yazılmaz (`unknown_face`). (Test: Görev 8)
4. **Anahtar değişmiş:** eski anahtarla şifrelenmiş kayıt çözülemezse galeriden atlanır, örnek yükleme 500 değil Türkçe 409 döner. (Test: Görev 6 ve 8)
5. **Çıkış yapan öğretmen:** WS açıkken öğretmenin `UserSession`'ı iptal edilirse sonraki denetimde `error`/`unauthorized` + 4401. (Test: Görev 10)

---

## Dosya yapısı

| Dosya | Sorumluluk |
|---|---|
| `app/core/config.py` (değişir) | `FACE_*` ayarları ve doğrulamaları |
| `app/face/__init__.py` | boş |
| `app/face/crypto.py` | Fernet ile örnek vektör listesini şifreleme/çözme |
| `app/face/image.py` | bayt sınırı, başlıktan boyut okuma, bellek içi çözme, küçültme |
| `app/face/engine.py` | `FaceEngine` protokolü, `FaceAnalysis`, OpenCV motoru (model havuzu), motor sağlayıcı |
| `app/face/models.py` | model dosya adları, SHA256 sabitleri, dosya doğrulama |
| `app/face/quality.py` | kayıt örneği kalite denetimi |
| `app/face/matcher.py` | galeri, en iyi eşleşme, aynı öğrenciye iki yüz çözümü, karar |
| `app/models/recognition_candidate.py` | `RecognitionCandidate` modeli |
| `app/models/enums.py` (değişir) | `CandidateStatus` |
| `app/database/migrations/versions/0004_recognition_candidates.py` | yeni tablo + kısmi benzersiz indeks |
| `app/services/attendance_service.py` (değişir) | `record_attendance()` ekleri |
| `app/services/enrollment_service.py` | yüz kaydı yaşam döngüsü |
| `app/services/recognition_service.py` | galeri yükleme, kararları uygulama, aday onay/ret/expire |
| `app/api/deps.py` (değişir) | `authenticate_token()` ayrıştırması |
| `app/api/routes/face_enrollments.py` | yüz kaydı uçları |
| `app/api/routes/candidates.py` | inceleme adayı uçları |
| `app/api/routes/recognition_ws.py` | WebSocket ucu |
| `app/api/routes/attendance.py` (değişir) | oturum bitirmede bekleyen aday denetimi |
| `app/schemas/face.py` | yüz kaydı ve aday şemaları |
| `app/main.py` (değişir) | rotalar, etiketler, sağlık alanı, sürüm |
| `scripts/download_models.py`, `scripts/ws_test_client.py`, `scripts/evaluate_thresholds.py` | araçlar |
| `tests/face_fakes.py` | `FakeFaceEngine`, `make_frame()`, `unit_vector()` |
| `tests/test_face_*.py`, `tests/test_candidates.py`, `tests/test_recognition_ws.py` | testler |
| `docs/websocket-protocol.md`, `README.md`, `.env.example`, `compose.yaml`, `.gitignore`, `requirements.txt` | belge ve yapılandırma |

---

### Task 0: Bağımlılıklar ve model dosyaları — ONAY DURAĞI

**Files:**
- Modify: `requirements.txt`, `.gitignore`, `compose.yaml`
- Create: `scripts/download_models.py`, `models/.gitkeep`

**Interfaces:**
- Produces: `models/face_detection_yunet_2023mar.onnx`, `models/face_recognition_sface_2021dec.onnx`; `scripts/download_models.py` içinde `MODELS: dict[str, tuple[str, str]]` (dosya adı → (URL, sha256)).

- [ ] **Step 1: Araştır ve raporla (hiçbir şey kurma/indirme)**
  - PyPI'de `opencv-python-headless`, `numpy`, `cryptography` için en güncel kararlı sürümler; cp314 (Windows) ve cp312 (manylinux x86_64) tekerlekleri var mı (`pip download --no-deps --only-binary=:all: --python-version 3.12 --platform manylinux2014_x86_64 ... -d <scratchpad>` ile doğrulanabilir — bu da indirme sayılır, önce sor).
  - Model URL'leri: `https://github.com/opencv/opencv_zoo/raw/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx` ve `.../face_recognition_sface/face_recognition_sface_2021dec.onnx`; `curl -sIL` ile boyut (Content-Length) ve son yönlendirme.
  - OpenCV kaynak kodundaki SFace eşiğini doğrula: `opencv/opencv` deposunda `samples/dnn/face_detect.py` (veya `.cpp`) içinde `cosine_similarity_threshold` değeri. 0.363 değilse Global Constraints'teki LOW varsayılanı buna göre değişir.
  - Lisanslar: YuNet MIT (Shiqi Yu), SFace Apache-2.0; yayımlanmış SHA256 yok.
- [ ] **Step 2: Kullanıcıya tek mesajla sun ve onay bekle:** paketler + sürümler + tekerlek durumu, iki model dosyası (ad, kaynak, lisans, boyut, hedef `models/`), sağlama toplamı olmadığı ve ilk indirmede SHA256 sabitleneceği. **Onay gelmeden Step 3'e geçme.** Onay beklenirken yalnızca Görev 2 yapılabilir (yeni paket gerektirmez); diğer tüm görevler `cv2`/`numpy`/`cryptography` gerektirir.
- [ ] **Step 3: Onaydan sonra:** sürümleri `requirements.txt`'e sabitle (onaylanan rapordaki değerler: `opencv-python-headless==4.14.0.94`, `numpy==2.5.5`, `cryptography==50.0.2`; `websockets` zaten `uvicorn[standard]` ile geliyor, eklenmez), `.venv/Scripts/python.exe -m pip install -r requirements-dev.txt`.
- [ ] **Step 4: `scripts/download_models.py` yaz:** argümansız çalışınca `models/` yoksa oluşturur, her dosyayı indirir (dosya zaten varsa ve SHA256 tutuyorsa atlar), SHA256'yı `MODELS` sabitiyle karşılaştırır, tutmazsa dosyayı siler ve hata koduyla çıkar. Yalnızca standart kütüphane (`urllib.request`, `hashlib`). SHA256 değerleri **indirmeden önce** opencv_zoo deposundaki Git LFS işaretçilerinden (`oid sha256:`) alınıp sabitlenir — ilk indirmeye güvenme yok:
  - `face_detection_yunet_2023mar.onnx` — 232 589 bayt — `8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4`
  - `face_recognition_sface_2021dec.onnx` — 38 696 353 bayt — `0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79`
- [ ] **Step 5: İndirme:** `python scripts/download_models.py` → iki dosya için "doğrulandı" çıktısı; ikinci çalıştırma indirmeden atlar.
- [ ] **Step 6:** `.gitignore`'a `models/*.onnx` ekle; `compose.yaml` `api` servisine `- ./models:/app/models:ro` ekle.
- [ ] **Step 7: Doğrula:** `.venv/Scripts/python.exe -c "import cv2; print(cv2.__version__, hasattr(cv2,'FaceDetectorYN'), hasattr(cv2,'FaceRecognizerSF'))"` → sürüm, `True True`. `git status` → `.onnx` dosyaları listelenmez.
- [ ] **Step 8: Commit** — `requirements.txt .gitignore compose.yaml scripts/download_models.py models/.gitkeep`, mesaj: `chore: yüz tanıma bağımlılıkları ve model indirme betiği`.

---

### Task 1: Ayarlar ve Fernet şifreleme

**Files:**
- Modify: `app/core/config.py`, `.env.example`, `compose.yaml`, `tests/conftest.py`
- Create: `app/face/__init__.py`, `app/face/crypto.py`
- Test: `tests/test_face_crypto.py`

**Interfaces:**
- Produces (config): `Settings` alanları `face_encryption_key: str | None = None`, `face_models_dir: str = "models"`, `face_match_low_threshold: float = 0.363`, `face_match_high_threshold: float = 0.50`, `face_detection_min_score: float = 0.9`, `face_min_face_size: int = 80`, `face_min_sharpness: float = 50.0`, `face_enroll_min_samples: int = 3`, `face_enroll_max_samples: int = 10`, `face_max_frame_bytes: int = 2_097_152`, `face_max_concurrent_inferences: int = 2` (1–16), `face_ws_auth_timeout_seconds: float = 5.0`, `face_ws_recheck_seconds: float = 10.0`, `face_gallery_refresh_seconds: float = 30.0`, `face_ws_min_frame_interval_ms: int = 200` (0–5000).
- Produces (crypto):
  - `class FaceCryptoUnavailable(Exception)` — anahtar yok.
  - `class UndecryptableRepresentation(Exception)` — çözülemeyen blob.
  - `class EmbeddingCipher: __init__(key: str); encrypt(samples: list[np.ndarray], model: str) -> bytes; decrypt(blob: bytes) -> list[np.ndarray]`
  - `def get_cipher() -> EmbeddingCipher` (anahtar yoksa `FaceCryptoUnavailable`).
  - `def face_crypto_configured() -> bool`

- [ ] **Step 1: Failing testler (`tests/test_face_crypto.py`)**

```python
def test_roundtrip_preserves_vectors():
    cipher = EmbeddingCipher(Fernet.generate_key().decode())
    samples = [unit_vector(0), unit_vector(1)]
    blob = cipher.encrypt(samples, "sface_2021dec")
    assert b"sface" not in blob  # içerik açık metin değil
    out = cipher.decrypt(blob)
    assert len(out) == 2 and out[0].dtype == np.float32 and out[0].shape == (128,)
    assert np.allclose(out[1], samples[1])

def test_decrypt_with_other_key_raises():
    blob = EmbeddingCipher(Fernet.generate_key().decode()).encrypt([unit_vector(0)], "m")
    with pytest.raises(UndecryptableRepresentation):
        EmbeddingCipher(Fernet.generate_key().decode()).decrypt(blob)

def test_invalid_key_format_rejected_by_settings():
    with pytest.raises(ValidationError):
        Settings(face_encryption_key="not-a-fernet-key")

def test_missing_key_rejected_in_production():
    with pytest.raises(ValidationError):
        Settings(environment="production", jwt_secret_key="x" * 40, face_encryption_key=None)

def test_low_threshold_must_be_below_high():
    with pytest.raises(ValidationError):
        Settings(face_match_low_threshold=0.6, face_match_high_threshold=0.5)

def test_get_cipher_without_key_raises(monkeypatch):
    monkeypatch.setattr(crypto, "get_settings", lambda: Settings(face_encryption_key=None))
    with pytest.raises(FaceCryptoUnavailable):
        crypto.get_cipher()
```

`unit_vector(i: int, dim: int = 128) -> np.ndarray` (float32, `i`. eksende 1) `tests/face_fakes.py` içinde tanımlanır (bu görevde dosyayı oluştur, Görev 4'te genişler).

- [ ] **Step 2:** `.venv/Scripts/python.exe -m pytest tests/test_face_crypto.py -v` → FAIL (modül yok).
- [ ] **Step 3: Uygula.** Şifreli içerik: `Fernet(key).encrypt(json.dumps({"v": 1, "model": model, "dim": 128, "samples": [base64(float32.tobytes()) ...]}).encode())`. `decrypt`: `InvalidToken` veya biçim hatası → `UndecryptableRepresentation`. Settings doğrulayıcıları: anahtar verilmişse `Fernet(key)` ile denenir (hata → "FACE_ENCRYPTION_KEY geçerli bir Fernet anahtarı değil."); `production` + anahtar yok → hata; LOW < HIGH; eşikler −1..1. `tests/conftest.py`'de uygulama içe aktarılmadan önce `os.environ.setdefault("FACE_ENCRYPTION_KEY", Fernet.generate_key().decode())`. `.env.example`'a `FACE_*` blokları (anahtar boş, üretme komutu yorumda, HIGH için "kalibre edilmemiş" notu); `compose.yaml` ortamına aynı değişkenler `${VAR:-varsayılan}` biçiminde. `lifespan`'de anahtar yoksa uyarı logu.
- [ ] **Step 4:** Aynı komut → PASS; ardından tüm paket → PASS.
- [ ] **Step 5: Commit** — `feat: yüz verisi için Fernet şifreleme ve FACE_* ayarları`.

---

### Task 2: `record_attendance()` geriye uyumlu ekler

**Files:**
- Modify: `app/services/attendance_service.py:123-169`
- Test: `tests/test_attendance.py` (yeni testler sona eklenir)

**Interfaces:**
- Produces: `record_attendance(db, session, student_id, status, method, actor, confidence=None, allow_ended=False, *, commit: bool = True, reviewed_by: int | None = None) -> RecordResult`

- [ ] **Step 1: Failing testler**

```python
def test_record_without_commit_keeps_caller_changes_on_duplicate(db, setup):
    # mevcut kayıt varken commit=False ile çağrı: çağıranın aynı işlemdeki değişikliği geri alınmaz
    session = _active_session(db, setup)            # yardımcı: oturumu oluşturup başlatır
    sid = setup["students"][0]["id"]
    attendance_service.record_attendance(db, session, sid, AttendanceStatus.PRESENT, RecognitionMethod.MANUAL, None)
    marker = AuditLog(action="marker", entity_type="test", description="x")  # çağıranın değişikliği
    db.add(marker); db.flush()
    result = attendance_service.record_attendance(
        db, session, sid, AttendanceStatus.PRESENT, RecognitionMethod.FACE, None, commit=False)
    assert result.created is False
    db.commit()
    assert db.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.action == "marker")) == 1

def test_record_without_commit_is_rolled_back_with_caller(db, setup):
    session = _active_session(db, setup)
    sid = setup["students"][1]["id"]
    result = attendance_service.record_attendance(
        db, session, sid, AttendanceStatus.PRESENT, RecognitionMethod.FACE, None, confidence=0.7, commit=False)
    assert result.created is True and result.record.id is not None
    db.rollback()
    assert db.scalar(select(func.count()).select_from(AttendanceRecord)) == 0

def test_reviewed_by_is_written_for_face_records(db, setup):
    session = _active_session(db, setup)
    teacher_user_id = _teacher_user_id(db, setup)
    result = attendance_service.record_attendance(
        db, session, setup["students"][2]["id"], AttendanceStatus.PRESENT, RecognitionMethod.FACE, None,
        reviewed_by=teacher_user_id)
    assert result.record.reviewed_by == teacher_user_id
```

`AuditLog` alan adlarını `app/models/audit_log.py`'den doğrula; `_active_session`/`_teacher_user_id` küçük yardımcıları bu test dosyasına ekle.

- [ ] **Step 2:** `.venv/Scripts/python.exe -m pytest tests/test_attendance.py -v` → yeni 3 test FAIL, eskiler PASS.
- [ ] **Step 3: Uygula.** Kayıt ekleme `with db.begin_nested():` savepoint'i içinde `flush`; `IntegrityError` → yalnızca savepoint geri alınır (dış `db.rollback()` kaldırılır), mevcut kayıt döner. `reviewed_by` verilmişse o yazılır, verilmemişse bugünkü kural (`actor.id if actor and method == MANUAL`). `commit=False` ise denetim kaydı eklenir, `db.flush()` yapılır, commit edilmez.
- [ ] **Step 4:** Tüm paket → PASS (özellikle `test_database_blocks_duplicate_records`, `test_service_returns_existing_record_for_face_recognition`).
- [ ] **Step 5: Commit** — `feat: record_attendance için savepoint, commit ve reviewed_by seçenekleri`.

---

### Task 3: Bellek içi görüntü çözme ve sınırlar

**Files:**
- Create: `app/face/image.py`
- Test: `tests/test_face_image.py`

**Interfaces:**
- Produces:
  - `class InvalidImage(Exception): code: str; message: str` — kodlar `decode_failed | unsupported_format | too_large | too_small`.
  - `def read_dimensions(data: bytes) -> tuple[int, int] | None` — PNG IHDR / JPEG SOF0–SOF3, SOF5–SOF7, SOF9–SOF11, SOF13–SOF15 işaretlerinden (genişlik, yükseklik); okunamazsa `None`.
  - `def decode_frame(data: bytes) -> np.ndarray` — BGR `uint8`; ayarlardaki sınırları uygular; uzun kenar > 1280 ise `cv2.INTER_AREA` ile 1280'e küçültür.

- [ ] **Step 1: Failing testler**

```python
def test_decodes_png_and_jpeg(): ...            # make_frame(…, fmt="png"/"jpg") → shape (240, 320, 3)
def test_rejects_unknown_format():               # b"GIF89a..." → code == "unsupported_format"
def test_rejects_garbage_with_png_signature():   # PNG imzası + çöp → "decode_failed"
def test_rejects_oversized_bytes():              # face_max_frame_bytes + 1 bayt → "too_large"
def test_rejects_header_declaring_huge_dimensions():
    data = png_header_only(30000, 30000)         # yalnızca imza + IHDR, birkaç yüz bayt
    with pytest.raises(InvalidImage) as e:
        decode_frame(data)
    assert e.value.code == "too_large"           # cv2.imdecode çağrılmadan (monkeypatch ile doğrula)
def test_rejects_too_small():                    # 100x80 → "too_small"
def test_portrait_1080x1920_allowed_and_downscaled():  # sonuç uzun kenarı 1280
def test_read_dimensions_jpeg_progressive():     # cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_PROGRESSIVE, 1]) → doğru boyut
```

`png_header_only(w, h)` ve `make_frame` yardımcıları `tests/face_fakes.py`'de. Boyut sınırı: `max(w,h) <= 1920 and min(w,h) <= 1080`; alt sınır: `max(w,h) >= 160 and min(w,h) >= 120`. Başlıktan boyut okunamıyorsa çözülür ve sınırlar çözülen dizide denetlenir (2 MB bayt sınırı en kötü durumu zaten kısıtlar).

- [ ] **Step 2:** `pytest tests/test_face_image.py -v` → FAIL.
- [ ] **Step 3: Uygula** (`cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)`; magic bayt: JPEG `FF D8 FF`, PNG `89 50 4E 47 0D 0A 1A 0A`).
- [ ] **Step 4:** PASS + tüm paket.
- [ ] **Step 5: Commit** — `feat: kareleri bellek içinde güvenli çözme ve boyut sınırları`.

---

### Task 4: Yüz motoru (OpenCV + sahte motor)

**Files:**
- Create: `app/face/models.py`, `app/face/engine.py`
- Modify: `tests/face_fakes.py`, `app/main.py` (sağlık alanı)
- Test: `tests/test_face_engine.py`

**Interfaces:**
- Produces:
  - `@dataclass(frozen=True) class FaceAnalysis: box: tuple[int, int, int, int]; score: float; embedding: np.ndarray` — `embedding` float32 `(128,)`, L2-normalize.
  - `class FaceEngine(Protocol): model_name: str; def analyze(self, image: np.ndarray) -> list[FaceAnalysis]`
  - `class FaceEngineUnavailable(Exception)` (Türkçe mesaj taşır).
  - `class OpenCVFaceEngine: __init__(models_dir: Path, pool_size: int)`; `model_name = "sface_2021dec"`; `analyze()` havuzdan bir (detector, recognizer) çifti alır (`queue.Queue`), `detector.setInputSize((w, h))`, `detect`, her yüz için `alignCrop` + `feature`, L2-normalize, çifti geri koyar.
  - `def get_face_engine() -> FaceEngine` — süreç başına tembel tek örnek (kilitle); model dosyası yoksa / SHA256 tutmazsa `FaceEngineUnavailable`.
  - `def override_face_engine(engine: FaceEngine | None) -> None` — testler için.
  - `def face_engine_status() -> str` — `"ready" | "not_loaded" | "unavailable"` (yüklemeyi tetiklemez; dosya varlığı + anahtar varlığına bakar).
  - `app/face/models.py`: `YUNET_FILE`, `SFACE_FILE`, `MODEL_SHA256: dict[str, str]` (Görev 0'daki değerler), `def verify_model_files(models_dir: Path) -> None` (`FaceEngineUnavailable` fırlatır).
  - `tests/face_fakes.py`: `make_frame(token: int, size=(320, 240), fmt="png") -> bytes` (gürültü dokulu, sabit tohumlu; piksel (0,0) mavi-yeşil-kırmızı = (0, 0, token)); `class FakeFaceEngine` — `script(token: int, faces: list[FaceAnalysis])`, `analyze()` görüntünün (0,0) pikselinden token'ı okur, kayıtlı listeyi döner (kayıt yoksa `[]`); `gate: threading.Event | None` verilirse `analyze` set edilene kadar bekler; `vector_with_similarity(base: np.ndarray, s: float, other_axis: int) -> np.ndarray`.

- [ ] **Step 1: Failing testler**

```python
def test_missing_model_files_make_engine_unavailable(tmp_path):
    with pytest.raises(FaceEngineUnavailable):
        OpenCVFaceEngine(tmp_path, pool_size=1)

def test_wrong_hash_is_rejected(tmp_path):
    (tmp_path / YUNET_FILE).write_bytes(b"x"); (tmp_path / SFACE_FILE).write_bytes(b"y")
    with pytest.raises(FaceEngineUnavailable):
        verify_model_files(tmp_path)

def test_health_reports_face_status(client):
    body = client.get("/api/v1/health").json()
    assert body["face_recognition"] in {"ready", "not_loaded", "unavailable"}

def test_fake_engine_returns_scripted_faces():
    fake = FakeFaceEngine(); fake.script(5, [FaceAnalysis((10, 10, 100, 100), 0.95, unit_vector(0))])
    assert fake.analyze(decode_frame(make_frame(5)))[0].score == 0.95
    assert fake.analyze(decode_frame(make_frame(6))) == []

@requires_models   # models/ içinde iki dosya yoksa skip
def test_real_engine_finds_no_face_in_noise():
    engine = OpenCVFaceEngine(Path("models"), pool_size=1)
    assert engine.analyze(decode_frame(make_frame(1))) == []

@requires_models
@pytest.mark.skipif(not os.environ.get("FACEATTEND_TEST_FACES_DIR"), reason="yerel yüz klasörü yok")
def test_real_engine_embeds_local_face():
    # klasördeki ilk görüntü: en az bir yüz, embedding şekli (128,), normu ~1
```

- [ ] **Step 2:** `pytest tests/test_face_engine.py -v` → FAIL.
- [ ] **Step 3: Uygula.** `cv2.FaceDetectorYN.create(str(yunet), "", (320, 320), score_threshold=0.6, nms_threshold=0.3, top_k=50)` (algılama alt eşiği 0.6; kayıt için ayrıca `face_detection_min_score` uygulanır — benim kararım); `cv2.FaceRecognizerSF.create(str(sface), "")`. Yüz satırı: `[x, y, w, h, 10 landmark, score]`; kutu tam sayıya yuvarlanır ve görüntü sınırına kırpılır. Sağlık cevabına `face_recognition` alanı eklenir (durum 200/503 kararını etkilemez). Loglarda yalnızca sayı ve süre.
- [ ] **Step 4:** PASS + tüm paket (modeller varsa iki gerçek test de çalışır).
- [ ] **Step 5: Commit** — `feat: YuNet + SFace yüz motoru ve sahte test motoru`.

---

### Task 5: Eşleştirici ve karar politikası

**Files:**
- Create: `app/face/matcher.py`
- Test: `tests/test_face_matcher.py`

**Interfaces:**
- Produces:
  - `class Decision(StrEnum): RECORD = "record"; REVIEW = "review"; UNKNOWN = "unknown"`
  - `class Gallery: student_ids: np.ndarray; matrix: np.ndarray` — `@classmethod from_samples(cls, samples: dict[int, list[np.ndarray]]) -> Gallery`; `__len__` = öğrenci sayısı; boş galeri desteklenir.
  - `@dataclass(frozen=True) class Match: student_id: int | None; similarity: float | None; decision: Decision`
  - `def match_faces(gallery: Gallery, embeddings: list[np.ndarray], low: float, high: float) -> list[Match]`

- [ ] **Step 1: Failing testler**

```python
def test_score_is_best_sample_cosine():          # öğrencinin 2 örneği; sorgu birine 0.8, diğerine 0.2 → similarity ≈ 0.8
def test_decision_boundaries():                  # low=0.363, high=0.5: 0.5→RECORD, 0.4999→REVIEW, 0.363→REVIEW, 0.3629→UNKNOWN
def test_unknown_has_no_identity():              # UNKNOWN Match: student_id is None and similarity is None
def test_empty_gallery_gives_unknown():
def test_two_faces_same_student_keeps_best():
    # iki yüz de öğrenci 7'ye en yakın (0.9 ve 0.7) → ilk Match(7, 0.9, RECORD), ikinci Match(None, None, UNKNOWN)
def test_second_face_does_not_fall_back_to_next_student():
    # tasarım: kaybeden yüz başka öğrenciye atanmaz, UNKNOWN olur
```

- [ ] **Step 2:** FAIL. - [ ] **Step 3:** Uygula: vektörler normalize olduğundan benzerlik = `matrix @ q`; öğrenci başına en yüksek örnek (`np.maximum.reduceat` veya döngü). Gerçek modelle (Görev 4 gerçek testi varsa) `FaceRecognizerSF.match(..., FR_COSINE)` ile aynı değeri verdiğini bir `@requires_models` testinde karşılaştır (tolerans 1e-4). - [ ] **Step 4:** PASS. - [ ] **Step 5: Commit** — `feat: kosinüs eşleştirme ve üç seviyeli karar`.

---

### Task 6: Yüz kaydı servisi, kalite denetimi ve API

**Files:**
- Create: `app/face/quality.py`, `app/services/enrollment_service.py`, `app/schemas/face.py`, `app/api/routes/face_enrollments.py`
- Modify: `app/main.py` (rota + `Face Enrollment` etiketi)
- Test: `tests/test_face_enrollments.py`

**Interfaces:**
- Consumes: `decode_frame`, `get_face_engine`, `get_cipher`, `match_faces`/kosinüs, `audit_service.record`.
- Produces:
  - `class SampleRejected(Exception): code: str; message: str` — kodlar `no_face | multiple_faces | low_detection_score | face_too_small | blurry | inconsistent_sample | too_many_samples`.
  - `def check_sample(image: np.ndarray, faces: list[FaceAnalysis], existing: list[np.ndarray]) -> FaceAnalysis` (`quality.py`); netlik = yüz kutusundaki gri tonlu bölgenin `cv2.Laplacian(..., cv2.CV_64F).var()`.
  - `enrollment_service`: `create(db, student, actor) -> FaceEnrollment`; `add_sample(db, enrollment, image_bytes, actor) -> FaceEnrollment`; `activate(db, enrollment, actor)`; `revoke(db, enrollment, actor)`; `delete(db, enrollment, actor)`; `class EnrollmentError(Exception): message, status_code`.
  - Şema `FaceEnrollmentResponse`: `student_id, enrollment_status, sample_count, embedding_model, consent_given_at, consent_recorded_by, created_at, updated_at` — `encrypted_face_representation` **yok**. `FaceEnrollmentCreate`: `consent_confirmed: Literal[True]`.
  - Uçlar (`/api/v1/face-enrollments`): spec §5.4 tablosu. Yazma uçları `AdminUser`; `GET /students/{id}` admin veya o öğrencinin kendisi; `GET /` admin, `Pagination` + `status` filtresi.
  - HTTP kodları: öğrenci yok 404; kayıt yok 404; zaten var 409; yanlış durum 409 ("Kayıt bekleme durumunda değil."); kalite 422 (`detail` Türkçe); görüntü hatası 422; motor/anahtar yok 503; çözülemeyen mevcut veri 409 ("Mevcut yüz verisi çözülemedi; kaydı silip yeniden oluşturun.").

- [ ] **Step 1: Failing testler** (fixture: `FakeFaceEngine` ile `override_face_engine`, testten sonra `None`)

```python
def test_create_requires_consent(client, admin_headers, student):   # consent_confirmed eksik/false → 422
def test_full_lifecycle(client, admin_headers, student, fake_engine):
    # create → 3 geçerli örnek (birbirine ≥ LOW) → activate → GET: status active, sample_count 3
def test_responses_never_contain_biometric_fields(...):
    # tüm cevap gövdelerinde "encrypted" ve "embedding" anahtarı yok (embedding_model hariç), bayt/base64 değer yok
def test_activate_needs_min_samples(...):         # 2 örnekle → 409
def test_sample_quality_errors(...):              # yüz yok / 2 yüz / skor 0.8 / kutu 60px / bulanık (düz renk kare) / tutarsız örnek → 422 ve doğru mesaj
def test_sample_limit(...):                       # 10'dan sonra → 422 too_many_samples
def test_samples_only_while_pending(...):         # active iken örnek → 409
def test_revoke_clears_representation(db, ...):   # revoke → DB'de encrypted_face_representation None, sample_count 0
def test_delete_removes_row(db, ...):             # DELETE → satır yok; audit_logs açıklamasında vektör yok
def test_permissions(...):                        # öğretmen yazamaz (403); öğrenci kendi durumunu görür, başkasınınkini göremez (403)
def test_engine_unavailable_returns_503(...):     # override_face_engine(None) + models_dir boş → 503
def test_sample_with_rotated_key_returns_409(...):# blob başka anahtarla yazılmış → 409, 500 değil
def test_no_image_written_to_disk(tmp_path, monkeypatch, ...):
    # cwd'yi tmp_path'e al, örnek yükle → tmp_path altında yeni dosya yok
```

Kalite denetimi testlerinde `make_frame` gürültüsü netliği sağlar; bulanık örnek için `make_frame(..., flat=True)` (düz renk).

- [ ] **Step 2:** FAIL. - [ ] **Step 3:** Uygula. Örnek yükleme: `UploadFile`'dan en fazla `face_max_frame_bytes + 1` bayt oku; analiz `run_in_threadpool` ile; görüntü ve dizi değişkenleri işlem sonunda `del`. Mevcut örnekler çözülür, yeni vektör eklenir, tamamı yeniden şifrelenir; `embedding_model = engine.model_name`. Denetim açıklamaları: "Yüz kaydı oluşturuldu (rıza alındı)", "Yüz örneği eklendi (n/10)", "etkinleştirildi", "iptal edildi", "silindi". - [ ] **Step 4:** PASS + tüm paket. - [ ] **Step 5: Commit** — `feat: rızaya dayalı yüz kaydı API'si ve örnek kalite denetimi`.

---

### Task 7: İnceleme adayı modeli ve migration 0004

**Files:**
- Create: `app/models/recognition_candidate.py`, `app/database/migrations/versions/0004_recognition_candidates.py`
- Modify: `app/models/enums.py`, `app/models/__init__.py`
- Test: `tests/test_health_and_migrations.py` (ekleme)

**Interfaces:**
- Produces: `class CandidateStatus(StrEnum): PENDING="pending"; APPROVED="approved"; REJECTED="rejected"; SUPERSEDED="superseded"; EXPIRED="expired"`; model `RecognitionCandidate` — spec §5.6 alanları: `id, attendance_session_id (FK CASCADE, index), student_id (FK CASCADE, index), similarity: float, status, detected_at, last_seen_at, seen_count: int = 1, decided_by (FK users SET NULL), decided_at, attendance_record_id (FK attendance_records SET NULL)`; ilişkiler `session`, `student`. Kısmi benzersiz indeks adı `uq_recognition_candidates_pending` on `(attendance_session_id, student_id) WHERE status = 'pending'`.

- [ ] **Step 1: Failing testler**

```python
def test_migration_creates_candidates_table(db):          # alembic_version == "0004"; tablo ve indeks var (pg_indexes)
def test_only_one_pending_candidate_per_student(db, ...):  # ikinci pending insert → IntegrityError; biri rejected iken yeni pending → OK
def test_downgrade_and_upgrade_roundtrip():                # mevcut migration testi kalıbına uy: 0004→0003→0004
```

Mevcut `test_health_and_migrations.py`'deki sürüm beklentisi `0003` ise `0004` olarak güncellenir.

- [ ] **Step 2:** FAIL. - [ ] **Step 3:** Uygula (migration elle yazılır, `enum_column` CHECK kısıtı dahil; `downgrade` tabloyu düşürür). - [ ] **Step 4:** PASS + tüm paket. - [ ] **Step 5: Commit** — `feat: inceleme adayları tablosu (migration 0004)`.

---

### Task 8: Tanıma servisi (kararları uygulama)

**Files:**
- Create: `app/services/recognition_service.py`
- Test: `tests/test_recognition_service.py`

**Interfaces:**
- Consumes: `Gallery`, `match_faces`, `get_cipher`, `record_attendance(..., commit=False)`, `arrival_status`.
- Produces:
  - `def load_gallery(db, course_id: int) -> Gallery` — derse kayıtlı + `active` + çözülebilen kayıtlar; çözülemeyen kayıt atlanır ve `logger.warning("... student_id=%s", id)`.
  - `@dataclass class FaceOutcome: result: str; box: tuple[int,int,int,int]; detection_score: float; student: Student | None = None; similarity: float | None = None; attendance_status: AttendanceStatus | None = None; record_id: int | None = None; candidate_id: int | None = None` ve `def to_message(self) -> dict` (spec §5.7 örnek şekli; `unknown_face`'te yalnızca `result, box, detection_score`; benzerlik 4 basamağa yuvarlanır).
  - `def apply_matches(db, session_id: int, actor_id: int, faces: list[FaceAnalysis], matches: list[Match]) -> list[FaceOutcome]` — tek commit; oturum aktif değilse `SessionClosed` fırlatır (yazma yapmadan).
  - `class SessionClosed(Exception)`.

- [ ] **Step 1: Failing testler**

```python
def test_high_match_records_with_face_method_and_confidence(db, ...):   # result recognized_and_recorded; kayıt method=face, confidence=0.71
def test_high_match_is_late_after_threshold(db, ...):                  # start_time 20 dk önce → attendance_status late
def test_second_high_match_is_duplicate(db, ...):                      # duplicate_attendance, record_id aynı, yeni satır yok
def test_borderline_creates_single_pending_candidate(db, ...):         # iki kez REVIEW → tek satır, seen_count 2, similarity max
def test_borderline_after_record_is_duplicate(db, ...):                # kayıt varken REVIEW → duplicate_attendance, aday yok
def test_high_match_supersedes_pending_candidate(db, ...):             # önce REVIEW sonra RECORD → aday superseded, attendance_record_id dolu
def test_unknown_creates_nothing(db, ...):                             # tablo sayıları değişmez
def test_revoked_or_unenrolled_student_not_recorded(db, ...):          # Review Focus 3: galeri yüklendikten sonra iptal/dersten çıkarma → unknown_face
def test_undecryptable_enrollment_skipped_in_gallery(db, ...):         # Review Focus 4
def test_ended_session_raises_session_closed(db, ...):
def test_concurrent_recognition_creates_single_record(...):
    # iki ayrı SessionLocal + threading.Barrier ile aynı öğrenci için eşzamanlı apply_matches (RECORD)
    # → DB'de tek kayıt; bir sonuç recognized_and_recorded, diğeri duplicate_attendance
def test_concurrent_borderline_creates_single_candidate(...):
    # aynı şekilde eşzamanlı REVIEW → tek pending satır, seen_count 2
```

- [ ] **Step 2:** FAIL. - [ ] **Step 3:** Uygula. Bekleyen aday upsert'i: PostgreSQL `insert(...).on_conflict_do_update(index_elements=[attendance_session_id, student_id], index_where=status == 'pending', set_={similarity: greatest(...), last_seen_at: now, seen_count: +1})` (eşzamanlı bağlantılar için). `record_attendance` `AttendanceError("invalid")` → `unknown_face`; `"conflict"` → `SessionClosed`. - [ ] **Step 4:** PASS + tüm paket. - [ ] **Step 5: Commit** — `feat: tanıma sonuçlarını yoklamaya ve inceleme kuyruğuna uygulama`.

---

### Task 9: İnceleme adayı uçları ve oturum bitirme kuralı

**Files:**
- Create: `app/api/routes/candidates.py`
- Modify: `app/services/recognition_service.py`, `app/schemas/face.py`, `app/schemas/attendance.py` (`SessionEndResponse.expired_candidates: int = 0`), `app/api/routes/attendance.py:160-177`, `app/main.py`
- Test: `tests/test_candidates.py`

**Interfaces:**
- Produces:
  - Servis: `approve_candidate(db, candidate_id: int, user: User) -> RecognitionCandidate`, `reject_candidate(db, candidate_id: int, user: User) -> RecognitionCandidate`, `count_pending(db, session_id) -> int`, `expire_pending(db, session_id) -> int`; `class CandidateError(Exception): message, status_code`.
  - Şema `CandidateResponse`: `id, attendance_session_id, student: {id, student_number, full_name}, similarity, status, detected_at, last_seen_at, seen_count, decided_by, decided_at, attendance_record_id`.
  - Uçlar spec §5.6; yetki `access.can_manage_course` (öğrenci → 403). Liste `?status=pending` varsayılan.
  - `POST /sessions/{id}/end`: yeni sorgu parametresi `force: bool = False`; bekleyen aday varsa ve `force` değilse 409 "N aday onay bekliyor; önce onaylayın/reddedin veya force=true ile bitirin."; `force` ise `end_session()` sonra `expire_pending()`, cevapta `expired_candidates`.

- [ ] **Step 1: Failing testler**

```python
def test_list_and_detail(client, ...):                       # öğretmen görür; başka öğretmen 403; öğrenci 403
def test_approve_records_attendance_with_reviewer(client, db, ...):
    # approve → 200 status approved, decided_by=öğretmen user id; kayıt method=face, confidence=aday puanı, reviewed_by=öğretmen
def test_approve_uses_detection_time_for_late(client, db, ...):  # aday detected_at start+5dk, onay start+30dk → present
def test_double_approve_conflict(client, ...):               # ikinci approve → 409
def test_reject_then_approve_conflict(client, ...):          # reject → 200 rejected; approve → 409
def test_approve_when_already_recorded_supersedes(client, ...):  # elle kayıt sonra approve → 200, status superseded, yeni kayıt yok
def test_approve_requires_active_enrollment_and_open_session(client, ...):  # revoked → 409; oturum bitti → 409
def test_concurrent_approvals_only_one_wins(db, ...):
    # iki ayrı SessionLocal, threading.Barrier ile aynı anda approve_candidate → biri approved, diğeri CandidateError(409); tek kayıt
def test_end_blocked_with_pending_candidates(client, ...):   # 409, mesajda sayı
def test_end_force_expires_candidates(client, ...):          # force=true → 200, expired_candidates 1, aday expired, öğrenci absent/system
def test_end_without_candidates_unchanged(client, ...):      # mevcut davranış, expired_candidates 0
```

- [ ] **Step 2:** FAIL. - [ ] **Step 3:** Uygula (onay: `select(...).with_for_update()`; denetimler sırası spec §5.6; `record_attendance(..., status=arrival_status(session, at=candidate.detected_at), method=FACE, actor=user, confidence=similarity, commit=False, reviewed_by=user.id)`; aday güncelle; tek commit; hata → rollback). - [ ] **Step 4:** PASS + tüm paket. - [ ] **Step 5: Commit** — `feat: inceleme adayı onay/ret uçları ve bekleyen adaylı oturum bitirme kuralı`.

---

### Task 10: WebSocket tanıma ucu

**Files:**
- Create: `app/api/routes/recognition_ws.py`
- Modify: `app/api/deps.py` (`authenticate_token`), `app/main.py`
- Test: `tests/test_recognition_ws.py`

**Interfaces:**
- Consumes: `authenticate_token`, `decode_frame`, `get_face_engine`, `get_cipher`, `load_gallery`, `match_faces`, `apply_matches`, `FaceOutcome.to_message`.
- Produces:
  - `def authenticate_token(db: Session, token: str) -> AuthContext` (`deps.py`; mevcut `get_auth_context` bunu çağırır, davranış aynı).
  - `WS /api/v1/attendance/sessions/{session_id}/recognize` — protokol spec §5.7.
  - Modül düzeyi `inference_limiter = anyio.CapacityLimiter(settings.face_max_concurrent_inferences)`.

Uygulama kuralları (testlerin belirlemediği):
- Bağlantı başına iki görev: alıcı döngü ve en fazla bir işleme görevi. Alıcı ikili mesaj aldığında işleme görevi sürüyorsa `processing_busy` gönderir ve mesajı atar; değilse yeni işleme görevini başlatır. Gönderimler `asyncio.Lock` ile sıralanır.
- `decode_frame` + `engine.analyze` aynı fonksiyonda `anyio.to_thread.run_sync(..., limiter=inference_limiter)`; `load_gallery`/`apply_matches`/yeniden denetimler `anyio.to_thread.run_sync` içinde, her biri kendi kısa ömürlü `SessionLocal()` ile.
- Yeniden denetim (oturum aktif mi, `UserSession` geçerli mi) en geç `face_ws_recheck_seconds`'ta bir; galeri `face_gallery_refresh_seconds`'ta bir yenilenir.
- Bağlantı içi `recorded: dict[int, tuple[record_id, status]]`: bu öğrenci için yüksek eşleşme → DB'ye gitmeden `duplicate_attendance`.
- `SessionClosed` → `session_closed` + kapatma 4409. Beklenmeyen istisna → `logger.exception` (kare içeriği yok) + `error`/`internal`, bağlantı sürer.
- `WebSocketDisconnect` → görevler iptal, değişkenler bırakılır, log yalnızca bilgi düzeyinde.

- [ ] **Step 1: Failing testler** (TestClient `websocket_connect`; fixture `fake_engine`, aktif oturum, aktif yüz kayıtları DB'ye doğrudan `EmbeddingCipher` ile yazılır)

```python
def test_auth_timeout_closes_4401(...):              # face_ws_auth_timeout_seconds=0.2 (monkeypatch), hiçbir şey gönderme → error + 4401
def test_invalid_token_closes_4401(...):
def test_non_json_auth_message_is_error(...):        # Review Focus 2: "merhaba" metni → error + 4401
def test_binary_before_auth_is_error(...):           # Review Focus 2
def test_other_teacher_closes_4403(...); def test_student_closes_4403(...)
def test_unknown_session_closes_4404(...); def test_planned_session_sends_session_closed_4409(...)
def test_engine_unavailable_closes_4503(...)
def test_ready_message(...):                         # type ready, candidate_count = aktif kayıt sayısı, limits alanları
def test_recognized_and_recorded(...):               # faces[0].result, student.student_number, attendance_status, record_id; DB'de kayıt
def test_duplicate_attendance(...):                  # aynı kare iki kez → ikinci duplicate_attendance, DB'de tek kayıt
def test_pending_review(...):                        # candidate_id döner; DB'de pending aday
def test_unknown_face_has_no_identity(...):          # "student" ve "similarity" anahtarı yok
def test_no_face_detected(...):                      # frame_id ve processing_ms var
def test_multiple_faces_in_one_frame(...):           # 3 yüz → 3 sonuç, sırası analiz sırasıyla aynı
def test_invalid_frame_keeps_connection(...):        # çöp bayt → invalid_frame/decode_failed; ardından geçerli kare işlenir
def test_processing_busy(...):                       # gate'li sahte motor: kare1, kare2 → processing_busy; gate.set() → kare1 frame_result
def test_text_message_after_auth_is_error(...):      # Review Focus 2: error, bağlantı sürer
def test_session_end_closes_with_session_closed(...):# HTTP ile oturumu bitir (force) → sonraki kare session_closed + 4409
def test_logout_closes_4401(...):                    # Review Focus 5: recheck 0 sn; POST /api/v1/auth/logout → sonraki kare error/unauthorized + 4401
def test_deactivated_user_closes_4401(...):          # admin kullanıcıyı pasifleştirir → 4401
def test_course_reassigned_closes_4403(...):         # ders başka öğretmene atanır → sonraki denetimde error/forbidden + 4403
def test_frame_rate_limit(...):                      # min aralık 1000 ms (monkeypatch): kare1 sonucu sonrası hemen kare2 → processing_busy
def test_closed_session_accepts_no_attendance(...):  # oturum bittikten sonra işlenen karede DB'de yeni kayıt yok
def test_client_disconnect_is_clean(...):            # kare gönder, hemen kapat → sunucu logunda exception yok (caplog)
def test_frames_not_logged(caplog, ...):             # caplog metninde ham bayt/base64 yok
```

Not: `/auth/logout` ucunun gerçek yolunu `app/api/routes/authentication.py`'den doğrula.

- [ ] **Step 2:** FAIL. - [ ] **Step 3:** Uygula. - [ ] **Step 4:** PASS + tüm paket. `tests/test_recognition_ws.py`'yi 3 kez üst üste çalıştır; üçü de geçmeli (zamanlamaya bağlı kararsızlık olmamalı). - [ ] **Step 5: Commit** — `feat: canlı yüz tanıma WebSocket ucu`.

---

### Task 11: Test istemcisi ve eşik değerlendirme betiği

**Files:**
- Create: `scripts/ws_test_client.py`, `scripts/evaluate_thresholds.py`
- Test: `tests/test_scripts.py`

**Interfaces:**
- `ws_test_client.py`: `--base-url` (varsayılan `ws://localhost:8000`), `--session-id`, `--username`, `--password` (yoksa `getpass`), `--images <klasör veya dosyalar>`, `--fps` (varsayılan 2). HTTP ile giriş yapar, WS'e bağlanır, her `result` sonrası sıradaki görüntüyü gönderir, her cevabı tek satır JSON yazar. Bağımlılık: `httpx` (dev) + `websockets`? — **yeni bağımlılık ekleme**: `httpx` ile giriş, WS için Starlette'in kullandığı `websockets` paketi `uvicorn[standard]` ile zaten kurulu; `import websockets` kullan.
- `evaluate_thresholds.py`: `--faces-dir` (yapı: `kişi_adı/*.jpg|png`), `--enroll-count 3`, `--models-dir models`. Her kişinin ilk `enroll-count` görüntüsü kayıt, kalanı sorgu. Aynı kişi (genuine) ve farklı kişi (impostor) puanlarını üretir; 0.20–0.80 arası 0.01 adımla FAR ve FRR tablosu, EER yaklaşığı ve FAR ≤ %0.1 sağlayan en düşük eşik. Görüntüleri kopyalamaz; çıktı yalnızca sayılar. Saf hesaplama `compute_rates(genuine: list[float], impostor: list[float], thresholds: list[float]) -> list[tuple[float, float, float]]`.

- [ ] **Step 1: Failing test** — `test_compute_rates_separates_far_and_frr`: genuine `[0.9, 0.6, 0.4]`, impostor `[0.1, 0.45]`, eşik 0.5 → FAR 0.5, FRR 1/3.
- [ ] **Step 2:** FAIL. - [ ] **Step 3:** Uygula. - [ ] **Step 4:** PASS; `python scripts/ws_test_client.py --help` ve `python scripts/evaluate_thresholds.py --help` hatasız. - [ ] **Step 5: Commit** — `feat: WebSocket test istemcisi ve eşik değerlendirme betiği`.

---

### Task 12: Belgeler

**Files:**
- Create: `docs/websocket-protocol.md`
- Modify: `README.md`, `app/main.py` (`app_version` → `0.5.0` `config.py`'de; etiket açıklamaları)

- [ ] **Step 1:** `docs/websocket-protocol.md`: bağlantı adresi, `auth`/`ready`, dokuz sonuç türünün her biri için örnek mesaj (spec §5.7), kapatma kodları tablosu, istemci akışı (sonuç gelmeden yeni kare gönderme), sınırlar.
- [ ] **Step 2:** README: kurulum (paketler, `python scripts/download_models.py`, anahtar üretme ve `.env`), yüz kaydı akışı, inceleme akışı ve `force=true`, eşiklerin anlamı ve **kalibre edilmemiş HIGH** uyarısı, `evaluate_thresholds.py` kullanımı (rıza vermiş katılımcılar, görüntüler depoya konmaz), CPU gereksinimi (Görev 13'te ölçülen ortalama `processing_ms` ile), sınırlılıklar (canlılık tespiti yok, ışık/açı/maske, demografik farklar, puan ≠ olasılık, anahtar döndürme yok, anahtar kaybolursa tüm kayıtların yeniden alınması gerekir).
- [ ] **Step 3:** `python -m pytest` tümü PASS; README'deki her komutu bir kez çalıştırarak doğrula.
- [ ] **Step 4: Commit** — `docs: Faz 4 yüz tanıma, WebSocket protokolü ve sınırlılıklar`.

---

### Task 13: Faz sonu doğrulaması (kontrol listesi)

- [ ] **Step 1:** Tam pytest (gerçek modellerle; `FACEATTEND_TEST_FACES_DIR` varsa o da), `ruff check --select F,E9,B,S app scripts tests`, `pip-audit -r requirements.txt`.
- [ ] **Step 2:** İzole Docker yığını (ayrı proje adı/portlar/birim, `.env` yok, `FACE_ENCRYPTION_KEY` komut satırında geçici): sıfırdan kurulum, `opencv` içe aktarma, sağlıkta `face_recognition: ready`, down/up kalıcılık, `down -v`.
- [ ] **Step 3:** İzole yığına karşı uçtan uca betik (sentetik veri): admin → öğrenci, ders, oturum → `ws_test_client.py` ile yüzsüz kare → `no_face_detected`; yüz kaydı uçlarının hata yolları; aday ucu boş liste; `force` ile bitirme. Ortalama `processing_ms` ölç (README'ye).
- [ ] **Step 4:** Gerçek yığın: **önce yedek** — `docker exec faceattend-db pg_dump -U faceattend -Fc faceattend` çıktısı `C:\Users\User\Desktop\Claude Code\FaceAttendBackups\faceattend-<tarih>-pre-phase4.dump` dosyasına (proje kopyasının **dışında**; içinde kişisel veriler ve şifreli yüz verisi var). Dosyanın var ve boş olmadığı, `pg_restore --list` ile okunabildiği doğrulanır. Sonra güncelle; sağlık, alembic `0004`, mevcut kayıt sayıları (yedek öncesiyle karşılaştırmalı) korunmuş, loglar temiz.
- [ ] **Step 5:** `docs/backup-restore.md`: yedek alma, geri yükleme (`pg_restore --clean --if-exists`), `FACE_ENCRYPTION_KEY` kaybolursa yüz kayıtlarının yeniden alınması gerektiği, anahtarın yedekten ayrı saklanması. Commit.
- [ ] **Step 6:** `C:\Users\User\Desktop\Claude Code\FaceAttendCopyPhase4` kopyası (robocopy; `.git` dahil; `.venv`, `__pycache__`, `.pytest_cache`, `.ruff_cache`, **`.env` hariç**; `models/*.onnx` dahil — biyometrik veri değil). Kopyada `app/`, `tests/`, `scripts/`, `docs/`, `requirements*.txt`, `compose.yaml`, `Dockerfile`, `alembic.ini` ve iki model dosyasının varlığını, `.env`'in yokluğunu doğrula.
- [ ] **Step 7:** Bağımsız inceleme: en yetenekli modelde tek, taze bir inceleyici tüm dalı (`main...HEAD`) inceler — değişen her dosya, migration, API/WS davranışı, yetki, şifreleme, yoklama entegrasyonu, test sonuçları. Kritik/yüksek bulgular düzeltilip testler yeniden çalıştırılır; orta/düşük olanlar raporda listelenir.
- [ ] **Step 8:** 12 maddelik faz raporu (kullanıcının Faz 4 onay mesajındaki liste), PR aç; birleştirme ve Faz 5 için onay bekle.
