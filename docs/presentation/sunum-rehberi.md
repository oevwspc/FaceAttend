# FaceAttend — Sunum hazırlık rehberi

Akademik sunum için bölüm bölüm hazırlık belgesi. Her bölümde üç başlık vardır:

- **Ekranda:** o sırada ekranda ne gösterileceği,
- **Anlatılacak:** sunucunun ne söyleyeceği,
- **Dayanak:** anlatımı destekleyen diyagram, uç (endpoint) veya dosya.

Canlı gösterim adımları ayrı belgededir: [canli-demo-senaryosu.md](canli-demo-senaryosu.md). Diyagramlar:
[mimari-ve-uml.md](mimari-ve-uml.md).

> **Temel kural:** Yalnızca çalışan ve test edilmiş özellikler "çalışıyor" diye sunulur. Planlanan işler
> "planlanan" diye söylenir. Bu belgedeki tüm sayılar koddan veya gerçekten çalıştırılmış komutlardan alınmıştır.
> Bu belgede doğruluk oranı veya başarım (performans) ölçümü **yoktur**, çünkü bunlar henüz ölçülmedi.

**Önerilen akış (~20–25 dk):** 1–5 slaytlarla (6 dk) → 6–7 diyagramlarla (4 dk) → canlı demo (12–15 dk;
8–11. bölümler demo sırasında anlatılır) → 12–14 slaytlarla (4 dk) → sorular.

---

## 1. Projeye giriş

- **Ekranda:** proje adı, ekip, bir cümlelik tanım.
- **Anlatılacak:** FaceAttend, üniversite derslerinde yoklamayı yöneten bir sistemdir. Yüz tanıma, öğretmeni
  destekleyen bir yardımcıdır. Son söz öğretmendedir: sınırda kalan eşleşmeleri öğretmen onaylar ve her kayıt elle
  düzeltilebilir. Proje iki kişilik bir bitirme projesidir: bir backend, bir frontend geliştiricisi.
- **Dayanak:** `README.md` (Özellikler, Durum).

## 2. Problem tanımı

- **Ekranda:** elle yoklamanın sorunları (madde listesi).
- **Anlatılacak:**
  - Kalabalık sınıflarda ad okuma veya imza listesi zaman alır.
  - Başkası yerine imza atılabilir.
  - Kâğıt listeler sonradan raporlanması zor, hataya açık verilerdir.
  - Yüz tanıma bunları azaltabilir, ama kendi riskleri vardır: yanlış eşleşme, biyometrik veri gizliliği, fotoğrafla
    kandırma. Proje bu riskleri baştan tasarıma katar.
- **Dayanak:** README → Sınırlılıklar, Güvenlik ve biyometrik veri işleme.

## 3. Proje hedefleri

- **Ekranda:** hedefler ve her birinin durumu.
- **Anlatılacak:**

  | Hedef | Durum |
  |---|---|
  | Rol tabanlı kimlik doğrulama (admin, öğretmen, öğrenci) | tamamlandı, test edildi |
  | Öğrenci, öğretmen, ders, derslik ve program yönetimi | tamamlandı, test edildi |
  | Oturum bazlı yoklama, tekrar önleme, düzeltme geçmişi | tamamlandı, test edildi |
  | Raporlar, CSV, pano | tamamlandı, test edildi |
  | Rızaya dayalı yüz kaydı, şifreli saklama | tamamlandı, test edildi (gerçek yüz olmadan) |
  | WebSocket ile canlı yüz tanıma ve öğretmen incelemesi | tamamlandı, test edildi (gerçek yüz olmadan) |
  | Web arayüzü (React): giriş, pano, yoklama, yönetim, raporlar | tamamlandı, API'ye bağlı (Faz 5) |
  | Tarayıcı kamerasının arayüze bağlanması | **geliştirme aşamasında** |
  | Gerçek yüzle doğruluk ölçümü ve eşik kalibrasyonu | **yapılmadı** |

- **Dayanak:** proje faz planı (7 faz: inceleme, backend temeli, yoklama, yüz tanıma, web arayüzü, entegrasyon,
  teslim). Faz 1–4 tamamlandı. Faz 5'te web arayüzü `main`'e eklendi; tarayıcı kamerası bağlantısı sürüyor.

## 4. Sistem mimarisi

- **Ekranda:** [mimari-ve-uml.md §1](mimari-ve-uml.md#1-sistem-mimarisi-bileşen--dağıtım) bileşen diyagramı.
- **Anlatılacak:**
  - Docker Compose ile iki servis çalışır: FastAPI uygulaması ve PostgreSQL. Canlı demoda API, demo verisini
    ayırmak için yerel sanal ortamdan port 8001'de çalışır. Veritabanı yine Docker'daki PostgreSQL'dir. Hoca
    sorarsa bu fark açıkça söylenmeli.
  - Uygulamanın katmanları: route'lar (HTTP, yetki) → servisler (iş kuralları) → SQLAlchemy modelleri.
  - Yüz modülü OpenCV ile çalışır ve GPU gerektirmez.
  - İstemciler: React web arayüzü (HTTP), Swagger UI ve komut satırı WebSocket istemcisi. Arayüzden canlı
    tanıma henüz yok (kesik çizgi).
  - Yoklama yalnızca tek bir fonksiyondan yazılır (`attendance_service.record_attendance`). Manuel kayıt, yüz
    tanıma ve öğretmen onayı aynı kuralları kullanır.
- **Dayanak:** `compose.yaml`, `app/main.py`, `app/services/attendance_service.py`.

## 5. Kullanılan teknolojiler ve gerekçeleri

- **Ekranda:** teknoloji tablosu.
- **Anlatılacak:**

  | Teknoloji | Neden |
  |---|---|
  | Python + FastAPI | Tip ipuçlarından otomatik doğrulama ve OpenAPI belgesi; REST ve WebSocket aynı çatıda. Docker imajı Python 3.12 kullanır; canlı demo yerel sanal ortamdaki Python ile çalışır. |
  | PostgreSQL 16 | İlişkisel bütünlük: yabancı anahtar, `UNIQUE`, `CHECK`, koşullu indeks, satır kilitleri. |
  | SQLAlchemy 2 + Alembic | ORM ve sürümlü şema geçişleri. Mevcut veri korunarak şema değiştirilir. |
  | Pydantic | İstek/cevap şemaları: hem doğrulama hem API belgesi. |
  | JWT + sunucu tarafı oturum tablosu | Durumsuz token, ama çıkışta ve pasifleştirmede anında iptal edilebilir. |
  | Argon2 | Güncel, yavaşlatılmış parola özetleme. |
  | OpenCV YuNet + SFace | CPU'da çalışır, açık lisanslıdır (MIT, Apache-2.0), harici bulut servisi gerekmez. Yüz verisi kurumdan çıkmaz. |
  | Fernet (cryptography) | Yüz vektörlerinin şifrelenmesi ve bütünlüğünün korunması (AES-128-CBC + HMAC-SHA256). |
  | Docker Compose | Tek komutla tekrarlanabilir kurulum. |
  | pytest (+ Ruff, pip-audit) | Testler (`requirements-dev.txt`). Statik analiz ve güvenlik denetimi (Ruff) ile bağımlılık açığı taraması (pip-audit) `CONTRIBUTING.md`'deki komutlarla yapılır; bu iki araç `requirements-dev.txt`'de yoktur, ayrıca kurulur. |

- **Dayanak:** `requirements.txt`, `THIRD_PARTY_NOTICES.md` (lisanslar).

## 6. UML diyagramları

- **Ekranda:** sırayla
  - kullanım durumu ([§2](mimari-ve-uml.md#2-kullanım-durumları-use-case)),
  - oturum durum diyagramı ([§4](mimari-ve-uml.md#4-durum-diyagramları)),
  - canlı tanıma sıra diyagramı ([§5](mimari-ve-uml.md#canlı-yüz-tanıma-websocket)).
- **Anlatılacak:** üç rol ve yetkileri; bir oturumun `planned → active → ended` yaşam döngüsü; kameradan gelen
  bir karenin sunucuda izlediği yol. Diğer diyagramlar (yüz kaydı ve aday durumları, giriş, manuel yoklama, aday
  onayı) soru gelirse açılır.
- **Dayanak:** [mimari-ve-uml.md](mimari-ve-uml.md). Diyagramlar `app/models`, `app/api/routes` ve
  `app/services` ile birebir uyumludur.

## 7. Veritabanı tasarımı

- **Ekranda:** [ER diyagramı](mimari-ve-uml.md#3-veritabanı-tasarımı-er-diyagramı).
- **Anlatılacak:**
  - 14 tablo ve 4 Alembic migration'ı.
  - Kullanıcı hesabı ile öğretmen/öğrenci profili ayrıdır. Bir profil en fazla bir hesaba bağlanır.
  - Kurallar veritabanında da korunur: bir öğrencinin bir oturumda tek kaydı olur (`UNIQUE`); yoklaması olan ders
    silinemez (`RESTRICT`); bekleyen aday tektir (koşullu indeks).
  - Her düzeltme `attendance_corrections` tablosunda saklanır; önemli işlemler `audit_logs` tablosuna yazılır.
  - Yüz verisi yalnızca şifreli olarak `face_enrollments` tablosunda bulunur.
- **Dayanak:** `app/models/*.py`, `app/database/migrations/versions/0001–0004`.

## 8. API-First mimari

- **Ekranda:** Swagger UI (`/docs`) ve `openapi.json`. Canlı demoda: [senaryo bölüm 7](canli-demo-senaryosu.md#7-api-first-ve-swagger--senaryo-f-2-dk).
- **Anlatılacak:**
  - Backend ve frontend ayrı geliştiriciler tarafından paralel geliştirilir. İkisini bağlayan şey, koddan otomatik
    üretilen API sözleşmesidir (OpenAPI).
  - 69 REST işlemi ve 1 WebSocket ucu vardır. Hepsi `/api/v1` altında sürümlüdür.
  - Hata biçimi tutarlıdır: `{"detail": "..."}`.
  - Durum kodlarının anlamları sabittir: 401 kimlik, 403 yetki, 409 çakışma, 422 doğrulama.
  - Sayfalı listeler toplam kayıt sayısını `X-Total-Count` başlığında verir.
  - Ön yüz geliştiricisi için sözleşme özeti `docs/development/api-contract.md` dosyasında hazırlandı (açık PR #7,
    henüz `main`'de değil).
- **Dayanak:** `app/schemas/*.py`, `/openapi.json`, `docs/websocket-protocol.md`.

## 9. Yoklama iş akışı

- **Ekranda:** oturum durum diyagramı, ardından canlı demo [bölüm 4](canli-demo-senaryosu.md#4-yoklama-oturumu--senaryo-d-5-dk).
- **Anlatılacak:**
  - Öğretmen oturum oluşturur ve başlatır. Aynı ders veya derslikte ikinci açık oturum olamaz.
  - Yoklama üç yoldan gelebilir: yüz tanıma, manuel kayıt veya öğretmenin onayladığı aday.
  - Bir öğrenciye ikinci kayıt açılmaz. Durum değişikliği gerekçesiyle düzeltme geçmişine yazılır.
  - Yüz tanımayla gelen öğrenci, oturum başladıktan 15 dakika sonra (`LATE_AFTER_MINUTES`) `late` sayılır.
  - Oturum bitince kaydı olmayan öğrenciler otomatik olarak `absent` olur.
  - Raporlar ve CSV, kullanıcının görme yetkisi olan kayıtlarla sınırlıdır.
- **Dayanak:** `POST /attendance/sessions`, `…/start`, `…/records`, `PATCH /attendance/records/{id}`, `…/end`,
  `GET /reports/*`.

## 10. Yüz tanıma iş akışı

- **Ekranda:** [yüz tanıma hattı](mimari-ve-uml.md#6-yüz-tanıma-hattı-özet), yüz kaydı durum diyagramı, canlı
  demo [bölüm 5](canli-demo-senaryosu.md#5-websocket-ve-yüz-tanıma-hattı--senaryo-g--e-4-dk).
- **Anlatılacak:**
  - **Kayıt:** admin, öğrencinin açık rızasını beyan ederek kaydı başlatır. 3–10 fotoğraf yüklenir; her biri
    tek yüz, boyut ve netlik denetiminden geçer. Fotoğraflar saklanmaz, yalnızca şifreli vektörler saklanır.
  - **Canlı tanıma:** öğretmen WebSocket'e bağlanır ve kareleri tek tek gönderir. Her kare için YuNet yüzleri
    bulur, SFace her yüzden bir vektör çıkarır. Vektör, derse kayıtlı ve yüz kaydı aktif öğrencilerle kosinüs
    benzerliğiyle karşılaştırılır.
  - **Karar:** ≥ 0.50 ise yoklama yazılır. 0.363–0.50 arası öğretmen onayına düşer. Altında kalan yüz
    "bilinmeyen" sayılır ve kimlik bilgisi dönülmez.
  - **Dürüst not:** 0.50 eşiği kalibre edilmemiştir. Gerçek yüzle uçtan uca doğruluk henüz ölçülmedi. Canlılık
    tespiti yoktur; basılı fotoğrafla kandırılabilir, bu yüzden öğretmen gözetiminde kullanılmalıdır. Benzerlik
    puanı olasılık değildir.
- **Dayanak:** `app/face/`, `app/services/recognition_service.py`, `docs/websocket-protocol.md`,
  `scripts/evaluate_thresholds.py` (kalibrasyon aracı; henüz rızalı veriyle çalıştırılmadı).

## 11. Güvenlik ve gizlilik

- **Ekranda:** madde listesi ve canlı demodaki 401/403/4403 örnekleri.
- **Anlatılacak:**
  - **Kimlik:**
    - Parolalar Argon2 ile özetlenir.
    - JWT, sunucudaki oturum kaydına bağlıdır. Oturumlar şu durumlarda anında iptal edilir:
      - çıkışta, o oturum;
      - kullanıcı kendi parolasını değiştirince, diğer oturumları;
      - admin parolayı sıfırlayınca veya hesabı pasifleştirince, tüm oturumları.
  - **Yetki:** her uçta rol ve kayıt düzeyinde denetim yapılır. Öğretmen yalnızca kendi dersini, öğrenci yalnızca
    kendini görür. WebSocket bağlantısı açıkken yetki düzenli olarak yeniden denetlenir.
  - **Biyometrik veri:**
    - Açık rıza zorunludur.
    - Kareler ve fotoğraflar saklanmaz.
    - Vektörler Fernet ile şifrelidir ve hiçbir API cevabında dönmez.
    - İptal edilen kaydın yüz verisi hemen silinir.
  - **Gizli bilgiler:**
    - `.env` dosyası, anahtarlar ve parolalar depoya girmez.
    - Üretim ortamında zayıf veya varsayılan gizli değerle uygulama açılmaz.
  - **Altyapı:** portlar yalnızca yerel bilgisayara açıktır; konteyner root olmayan bir kullanıcıyla çalışır.
  - **Kötüye kullanıma karşı sınırlar:**
    - kare boyutu, çözünürlük ve kare sıklığı sınırlıdır,
    - sıkıştırma bombasına karşı koruma vardır,
    - CSV dışa aktarmada formül enjeksiyonu engellenir.
  - **Mevzuat:** biyometrik veri KVKK ve GDPR kapsamında özel nitelikli kişisel veridir. Proje hukuki bir uyum
    aracı değildir.
- **Dayanak:** README → Güvenlik ve biyometrik veri işleme, `SECURITY.md`, `app/api/deps.py`,
  `app/services/access.py`, `app/face/crypto.py`.

## 12. Test stratejisi ve gerçek sonuçlar

- **Ekranda:** test komutu ve çıktısı (canlı çalıştırılabilir, ~2 dk sürer).
- **Anlatılacak:**
  - Testler gerçek bir PostgreSQL test veritabanında (`faceattend_test`) çalışır; sahte (mock) veritabanı
    kullanılmaz.
  - Yalnızca sentetik veri kullanılır, gerçek yüz fotoğrafı kullanılmaz.
  - Kapsam:
    - kimlik doğrulama ve rol sınırları,
    - CRUD ve doğrulama hataları,
    - yoklama kuralları ve eşzamanlılık (ör. aynı anda iki onay),
    - raporlar,
    - şifreleme,
    - görüntü denetimi,
    - eşleştirme,
    - WebSocket protokolü,
    - migration'lar.
  - Yüz motoru testlerin çoğunda sahte bir motorla değiştirilir. Gerçek modellerle yapılan testler yüz içermeyen
    görüntülerle sınırlıdır.
  - **Gerçek sonuç (2026-12-07, `docs/academic-demo` dalı):** `234 passed, 1 skipped`. Atlanan test, yerel ve
    rızalı yüz fotoğrafları gerektirir. Ruff (`F,E9,B,S`): `All checks passed!`.
  - Demo senaryosu da 2026-12-07'de ayrı demo veritabanında uçtan uca çalıştırıldı; senaryodaki beklenen
    sonuçlar o çalıştırmanın çıktılarıdır.
  - **Ölçülmeyenler:** gerçek yüzle tanıma doğruluğu (FAR/FRR), yük altında başarım.
- **Dayanak:** `tests/` (18 test dosyası ve yardımcı modüller), `pytest.ini`, `CONTRIBUTING.md`.

```powershell
.venv\Scripts\python.exe -m pytest -q
```

## 13. Mevcut sınırlılıklar

- **Ekranda:** madde listesi.
- **Anlatılacak:**
  - **Tarayıcı kamerası arayüze bağlı değil.** Web arayüzü yönetim ve yoklama ekranlarıyla çalışıyor, ama canlı
    tanıma bugün yalnızca komut satırı istemcisiyle gösterilebiliyor.
  - Gerçek yüzle uçtan uca tanıma doğrulanmadı; `HIGH` eşiği kalibre edilmedi.
  - Canlılık tespiti yok (fotoğraf veya ekranla kandırılabilir).
  - Işık, açı, maske ve düşük çözünürlük doğruluğu düşürür. Modellerin başarımı demografik gruplar arasında farklı
    olabilir.
  - Şifreleme anahtarı döndürme (key rotation) yok.
  - Giriş denemelerinde hız sınırı (rate limiting) yok.
  - Oturum yaşam döngüsünde üç yarış durumu bulundu: aynı anda başlatma, başlatılırken silme, bitirilirken manuel
    kayıt. Düzeltmesi açık PR #9'da; `main`'de ve demoda henüz yok. Bu durumlar ancak istekler milisaniyeler
    içinde çakışırsa ortaya çıkar.
  - CORS yapılandırması yok. Arayüz geliştirmede Vite yönlendirmesiyle aynı kaynaktan çalıştığı için bugün
    gerekmiyor; arayüz ayrı bir adresten yayınlanırsa gerekecek.
  - Kareler saklanmadığı için bir tanıma sonradan görüntüyle doğrulanamaz. Bu bilinçli bir gizlilik tercihidir.
- **Dayanak:** README → Sınırlılıklar, `docs/development/api-contract.md` → Missing capabilities (PR #7).

## 14. Gelecek planları

- **Ekranda:** yol haritası.
- **Anlatılacak:**
  1. **Faz 5 – React arayüzü (sürüyor):** giriş, pano, yönetim, yoklama, aday inceleme ve rapor ekranları
     tamamlandı. Kalan iş: tarayıcı kamerasıyla canlı tanıma.
  2. **Faz 6 – Entegrasyon:** CORS veya aynı kaynak (proxy) kararı, istemci yapılandırma ucu, uçtan uca testler.
  3. **Rızalı katılımcılarla kalibrasyon:** `scripts/evaluate_thresholds.py` ile FAR/FRR ve eşik seçimi.
  4. **Güvenlik:** giriş hız sınırı, anahtar döndürme, üretim için TLS'li ters vekil.
  5. **Araştırma konusu:** canlılık tespiti. Tasarım ve gizlilik etkileri değerlendirilmeden eklenmeyecek.
  6. **Faz 7 – Teslim:** belgeler ve kurulum kılavuzu.
- **Dayanak:** faz planı, açık PR'lar (#7 iş birliği belgeleri, #8 MIT lisansı, #9 yoklama eşzamanlılık
  düzeltmesi).

---

## Sık sorulabilecek sorular

| Soru | Kısa cevap |
|---|---|
| Doğruluk oranı nedir? | Henüz ölçülmedi. Rızalı katılımcılarla ölçüm aracı hazır (`evaluate_thresholds.py`), ama çalıştırılmadı. Bir sayı uydurmuyoruz. |
| Fotoğrafla kandırılabilir mi? | Evet; canlılık tespiti yok. Bu yüzden öğretmen gözetiminde kullanılması öneriliyor ve sınır puanlar öğretmen onayına düşüyor. |
| Yüz verisi nerede? | Yalnızca şifreli vektörler, veritabanında. Fotoğraf ve kare saklanmaz. Anahtar veritabanında değil, ortam değişkenindedir. |
| Neden bulut servisi değil? | Biyometrik veri kurum dışına çıkmasın diye. Modeller yerelde ve CPU'da çalışır. |
| İki öğretmen aynı anda aynı dersi başlatırsa? | Sırayla gelirse ikincisi 409 alır; bu `main`'de var ve test edilmiştir. **Tam aynı anda** gelirse, bugünkü `main`'de ikisi birden başlayabilir. Bu yarış durumu bulundu ve satır kilitleriyle düzeltildi, ama düzeltme **henüz birleştirilmedi** (açık PR #9). Demo `main` üzerinden yapıldığı için bu düzeltme demoda yoktur. |
| Arayüz nerede? | `frontend/` klasöründe; React ile yazıldı ve API'ye bağlı. Tipleri API'nin OpenAPI şemasından üretiliyor. Tarayıcı kamerası henüz bağlı değil; canlı tanıma komut satırı istemcisiyle gösteriliyor. |
