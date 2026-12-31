# FaceAttend — Canlı demo senaryosu

Hocaya yapılacak canlı gösterimin adım adım senaryosu. Süre: **yaklaşık 15–20 dakika**. Belge yalnızca kodda var
olan ve **2026-12-07'de demo ortamında gerçekten çalıştırılmış** adımları içerir. Beklenen sonuçlar o çalıştırmanın
gerçek çıktılarıdır.

- Sunumun bölüm bölüm anlatımı: [sunum-rehberi.md](sunum-rehberi.md)
- Diyagramlar: [mimari-ve-uml.md](mimari-ve-uml.md)

> **Dürüstlük kuralı:** Bu senaryo API'yi göstermek için Swagger UI ve komut satırıyla yazılmıştır. Web arayüzü
> (React, `frontend/`) de demo API'sine bağlanabilir. Arayüz, `$env:VITE_API_PROXY = "http://127.0.0.1:8001"`
> ile başlatılır ve http://localhost:5173 adresinden açılır. Tarayıcı kamerası arayüze **henüz bağlı değil**. Gerçek bir
> yüzle tanıma **bu projede henüz doğrulanmadı**. Bölüm 6'daki isteğe bağlı adım dışında yüz tanıma, gerçek
> kodun yüz bulunmayan bir görüntüye verdiği gerçek cevaplarla gösterilir. Sahte "tanındı" sonucu gösterilmez.

---

## 0. Hazırlık (sunumdan önce, ~10 dk)

Demo, geliştirme veritabanından **ayrı** bir veritabanında (`faceattend_demo`) ve ayrı bir portta (`8001`) çalışır.
Asıl geliştirme veritabanına (`faceattend`, port `8000`) dokunulmaz. Tüm demo verisi kurgusaldır.

**Gerekenler:** Docker Desktop, `.env` dosyası (README → Hızlı başlangıç), `.venv` sanal ortamı ve
`models/` klasöründeki iki model dosyası (`scripts\download_models.py`).

1. **Veritabanı konteynerini başlatın** ve geliştirme API'sinin sağlıklı olduğunu görün:

   ```powershell
   docker compose up -d
   ```

   ```powershell
   curl.exe -s http://localhost:8000/api/v1/health
   ```

   Beklenen: `"status":"ok"`, `"database":"ok"`.

2. **Demo parolasını belirleyin.** Tüm demo hesapları bu parolayı kullanır. Parola hiçbir dosyaya yazılmaz.
   Yazarken ekranda görünmez, bu yüzden projeksiyon açıkken de güvenlidir. Bu pencereyi (**1. pencere**) demo
   boyunca açık tutun:

   ```powershell
   $env:DEMO_PASSWORD = [System.Net.NetworkCredential]::new("", (Read-Host -AsSecureString "Demo parolası (en az 8 karakter)")).Password
   ```

3. **Demo veritabanını sıfırlayın.** Veritabanını siler, yeniden oluşturur, migration'ları uygular ve `demo_admin`
   hesabını açar:

   ```powershell
   .venv\Scripts\python.exe scripts\demo.py reset --yes
   ```

4. **Demo API'sini ayrı bir PowerShell penceresinde (2. pencere) başlatın** ve pencereyi açık bırakın. Bu
   pencere sunucu loglarını gösterir; içinde başka komut çalıştırmayın:

   ```powershell
   .venv\Scripts\python.exe scripts\demo.py serve
   ```

   Swagger: http://127.0.0.1:8001/docs

5. **Kurgusal veriyi yükleyin** (1. pencerede; `$env:DEMO_PASSWORD` orada tanımlı):

   ```powershell
   .venv\Scripts\python.exe scripts\demo.py seed
   ```

   Beklenen çıktı:

   ```
   Hesaplar: demo_admin (admin), demo_hoca (DEMO101 öğretmeni), demo_hoca2 (DEMO102 öğretmeni), demo_ogrenci (öğrenci: Ada Örnek)
   Dersler: DEMO101 (id 1, 5 öğrenci), DEMO102 (id 2, 3 öğrenci)
   Tamamlanmış oturum: id 1 — 3 manuel kayıt, 2 öğrenci otomatik devamsız
   Canlı demo için planlanmış oturum: id 2 (DEMO101, DEMO-A101)
   ```

6. **Yüz içermeyen bir test görüntüsü hazırlayın** (WebSocket ve yüz kaydı adımları için). Bu görüntü sentetiktir
   ve kimseye ait değildir. Depo dışında bir klasöre yazılır:

   ```powershell
   New-Item -ItemType Directory -Force "$env:TEMP\faceattend-demo" | Out-Null
   ```

   ```powershell
   .venv\Scripts\python.exe -c "import numpy as np, cv2, os; img = np.full((480, 640, 3), 200, np.uint8); cv2.rectangle(img, (100, 100), (300, 300), (60, 120, 180), -1); cv2.imwrite(os.path.join(os.environ['TEMP'], 'faceattend-demo', 'bos-sahne.png'), img)"
   ```

7. **Kontrol listesi** (her biri tamam olmalı):

   | Kontrol | Nasıl | Beklenen |
   |---|---|---|
   | Demo API sağlığı | http://127.0.0.1:8001/api/v1/health | `status: ok`, `database: ok` |
   | Swagger | http://127.0.0.1:8001/docs | sayfa açılıyor |
   | Migration sürümü | `docker exec faceattend-db psql -U faceattend -d faceattend_demo -tAc "select version_num from alembic_version"` | `0004` |
   | Yüz tanıma | sağlık cevabında `face_recognition` | `not_loaded` (ilk karede `ready` olur). `unavailable` ise bkz. [Yedek planlar](#8-yedek-planlar) |
   | Demo verisi | `seed` çıktısı | yukarıdaki 4 satır |

Kurgusal veri: 2 derslik (`DEMO-A101`, `DEMO-B202`), 2 öğretmen, 6 öğrenci (`DEMO001`–`DEMO006`), 2 ders
(`DEMO101`, `DEMO102`), haftalık program, 1 tamamlanmış ve 1 planlanmış oturum. E-postalar ayrılmış `example.com`
alan adındadır.

**Swagger'da giriş:** sağ üstteki **Authorize** düğmesi → `username` ve `password` alanları → pencerenin altındaki
**Authorize** (2026-12-07'de `demo_hoca` ile doğrulandı). Rol değiştirmek için aynı pencerede **Logout**, ardından
diğer hesapla giriş.

---

## 1. Sistem tanıtımı — Senaryo A (2 dk)

| Adım | Ne açılır | Ne anlatılır |
|---|---|---|
| 1.1 | [mimari-ve-uml.md §1](mimari-ve-uml.md#1-sistem-mimarisi-bileşen--dağıtım) | Sorun: elle yoklama zaman alır ve hataya açıktır. FaceAttend yoklamayı oturum bazında tutar; yüz tanıma, öğretmen onaylı bir **yardımcıdır**. |
| 1.2 | aynı diyagram | Katmanlar: FastAPI → servisler → PostgreSQL; yüz modülü OpenCV (YuNet + SFace). İstemciler: React web arayüzü, Swagger UI, komut satırı. Arayüzden canlı tanıma **planlanan** (kesik çizgi). |
| 1.3 | [mimari-ve-uml.md §2](mimari-ve-uml.md#2-kullanım-durumları-use-case) | Üç rol: admin, öğretmen, öğrenci. |

## 2. Kimlik doğrulama ve yetki — Senaryo B (3 dk)

| Adım | Rol | Swagger'da | Beklenen | Anlatılacak |
|---|---|---|---|---|
| 2.1 | — | `GET /api/v1/students` (giriş yapmadan) | **401** "Oturum geçersiz veya süresi dolmuş…" | Korumalı uçlar token ister. |
| 2.2 | — | Authorize: `demo_admin` + yanlış parola | giriş başarısız (**401**) | Parola Argon2 ile doğrulanır; hangi alanın yanlış olduğu söylenmez. |
| 2.3 | demo_hoca | Authorize → `GET /api/v1/auth/me` | **200** `role: teacher`, `teacher_id: 1`, `full_name: Dr. Selin Demo` | JWT içinde oturum kimliği (`sid`) var; sunucu her istekte oturumu veritabanında denetler. |
| 2.4 | demo_hoca | `GET /api/v1/users` | **403** "Bu işlem için yetkiniz yok." | Rol denetimi: kullanıcı yönetimi yalnızca admin. |
| 2.5 | demo_hoca | `GET /api/v1/students` | **200**, 5 öğrenci, `X-Total-Count: 5` | Öğretmen yalnızca kendi dersindeki öğrencileri görür (admin 6 görür). |
| 2.6 | demo_hoca2 | `GET /api/v1/courses/1` | **403** "Bu kayda erişim yetkiniz yok." | Kayıt düzeyinde yetki: başka öğretmenin dersi görünmez. |
| 2.7 | demo_ogrenci | `GET /api/v1/students` | **200**, yalnızca `Ada Örnek` | Öğrenci yalnızca kendini görür. |
| 2.8 | demo_ogrenci | `GET /api/v1/dashboard` | **403** | Pano yalnızca admin ve öğretmen için. |
| 2.9 | herhangi | `GET /api/v1/auth/sessions` → `POST /api/v1/auth/logout` → `GET /api/v1/auth/me` | 200 liste → **204** → **401** | Çıkışta oturum sunucuda iptal edilir; aynı token artık çalışmaz. Swagger eski token'ı tutmaya devam eder: sonraki adımlar için **Authorize → Logout** yapıp yeniden giriş yapın. |

## 3. Ders ve öğrenci yönetimi — Senaryo C (3 dk)

Rol: **demo_admin**.

| Adım | Uç | Beklenen | Anlatılacak |
|---|---|---|---|
| 3.1 | `GET /api/v1/courses` | DEMO101, DEMO102 | Sayfalama: `skip`, `limit`, `X-Total-Count`. |
| 3.2 | `GET /api/v1/courses/1` | `student_count: 5`, `teacher: Dr. Selin Demo` | İlişkiler: ders ↔ öğretmen, ders ↔ öğrenci (kayıt tablosu). ER diyagramı: [§3](mimari-ve-uml.md#3-veritabanı-tasarımı-er-diyagramı). |
| 3.3 | `GET /api/v1/courses/1/schedules` | Pazartesi (`weekday: 0`) 09:00–10:50, derslik 1 | Ders programı ve derslik çakışma kontrolü (409). |
| 3.4 | `POST /api/v1/students` `{"full_name": "Gizem Kurgu", "student_number": "DEMO007"}` | **201** `id: 7` | Doğrulama Pydantic şemalarıyla yapılır. |
| 3.5 | aynı isteği tekrar | **409** "Bu öğrenci numarası veya e-posta zaten kayıtlı." | Veritabanı `UNIQUE` kısıtı. |
| 3.6 | `POST /api/v1/students` `{"full_name": "G", "student_number": ""}` | **422**, alan bazında hata listesi | Doğrulama hatası biçimi. |
| 3.7 | `POST /api/v1/courses/1/students` `{"student_ids": [7, 1]}` | **200** `enrolled: [7]`, `already_enrolled: [1]` | Tekrar kayıt engellenir, hata vermez. |

> 3.7 adımı DEMO101'in öğrenci sayısını 6'ya çıkarır. Sonraki adımlardaki sayılar buna göre verilmiştir.

## 4. Yoklama oturumu — Senaryo D (5 dk)

Rol: **demo_hoca**. Canlı demo oturumu: **id 2** (DEMO101, planned).

| Adım | Uç | Beklenen | Anlatılacak |
|---|---|---|---|
| 4.1 | `GET /api/v1/attendance/sessions/2` | `status: planned`, `counts.enrolled: 6` | Yaşam döngüsü: planned → active → ended ([durum diyagramı](mimari-ve-uml.md#yoklama-oturumu)). |
| 4.2 | `POST /api/v1/attendance/sessions/2/records` `{"student_id": 1}` | **409** "Oturum yoklama almaya açık değil." | Başlamamış oturuma kayıt yazılamaz. |
| 4.3 | `POST /api/v1/attendance/sessions/2/start` | **200** `status: active`, `start_time` dolu | Aynı ders veya derslikte ikinci açık oturum olamaz (409). |
| 4.4 | *(isteğe bağlı)* demo_hoca2 ile `POST .../sessions/2/start` | **403** | Başkasının dersinde oturum açılamaz. |
| 4.5 | **WebSocket — bkz. bölüm 5** (oturum aktifken yapılmalı) | | |
| 4.6 | `GET /api/v1/attendance/sessions/2/roster` | 6 öğrenci, hepsinde `record: null` | Henüz kayıt yok. |
| 4.7 | `POST .../sessions/2/records` `{"student_id": 4, "attendance_status": "present"}` | **201** `Deniz Örnek`, `recognition_method: manual`, `created: true` | Manuel yoklama. |
| 4.8 | aynı istek, `"attendance_status": "late"` | **200** `created: false`, durum hâlâ `present` | Tekrar önleme: ikinci kayıt açılmaz; durum değiştirmek için düzeltme kullanılır. |
| 4.9 | `POST .../sessions/2/records` `{"student_id": 6}` | **400** "Öğrenci bu derse kayıtlı değil." | `Fırat Kurgu` DEMO101'e kayıtlı değil. |
| 4.10 | `PATCH /api/v1/attendance/records/{4.7'deki id}` `{"attendance_status": "late", "reason": "Derse 20 dk geç geldi"}` | **200** `attendance_status: late`, `correction_count: 1` | Her düzeltme geçmişe yazılır. |
| 4.11 | `GET /api/v1/attendance/records/{id}/corrections` | `previous_status: present` → `new_status: late`, gerekçe, düzelten | Denetlenebilirlik. |
| 4.12 | `POST /api/v1/attendance/sessions/2/end` | **200** `status: ended`, `marked_absent: 5`, `counts: {late: 1, absent: 5}` | Bitirirken kaydı olmayanlar otomatik `absent` / `system` olur. |
| 4.13 | `GET /api/v1/reports/courses/1` | `session_count: 2`, `counts: {present: 1, late: 2, absent: 7, excused: 1, total: 11, attendance_rate: 0.3}` | Rapor, seed'in tamamlanmış oturumu ile bu oturumu birlikte sayar. |
| 4.14 | `GET /api/v1/reports/export.csv` | **200** `text/csv`, dosya adı `faceattend-yoklama-<tarih>.csv` | Excel uyumlu (`;` ayraçlı, UTF-8 BOM); formül enjeksiyonu engellenir. |
| 4.15 | demo_ogrenci ile `GET /api/v1/reports/students/1` ve `GET /api/v1/reports/students/2` | **200** (kendi raporu) ve **403** | Öğrenci yalnızca kendi raporunu görür. |

**Geç kalma kuralı** (canlı gösterilemez, çünkü yalnızca yüz tanımayla gelen kayıtlarda otomatik uygulanır):
oturum başladıktan `LATE_AFTER_MINUTES` (varsayılan 15) dakika sonra yüz tanımayla gelen öğrenci `late` sayılır
(`attendance_service.arrival_status`). Manuel kayıtta durumu öğretmen seçer. Kuralı gösteren birim testi
çalıştırılabilir:

```powershell
.venv\Scripts\python.exe -m pytest tests/test_attendance.py -k arrival_status -q
```

Beklenen: `1 passed` (oturumdan 5 dk sonra `present`, 16 dk sonra `late`). Not: Testler `faceattend_test`
veritabanını kullanır, demo verisine dokunmaz.

## 5. WebSocket ve yüz tanıma hattı — Senaryo G + E (4 dk)

**4.3'ten sonra, 4.12'den önce yapın** (oturum aktif olmalı). **1. pencerede** çalıştırın. 2. pencere demo
API'sini çalıştırdığı için orada komut çalıştırmayın:

```powershell
.venv\Scripts\python.exe scripts\ws_test_client.py --base-url ws://127.0.0.1:8001 --session-id 2 --username demo_hoca --images "$env:TEMP\faceattend-demo"
```

Parola sorulur (demo parolası). 2026-12-07 denemesindeki gerçek cevaplar:

```json
{"type": "ready", "session_id": 2, "candidate_count": 0, "limits": {"max_frame_bytes": 2097152, "max_width": 1920, "max_height": 1080, "min_frame_interval_ms": 200}}
{"file": "bos-sahne.png", "type": "no_face_detected", "frame_id": 1, "frame_size": [640, 480], "processing_ms": 22}
```

`processing_ms` makineye göre değişir; bir ölçüm değil, tek bir örnektir.

| Ne gösterilir | Anlatılacak |
|---|---|
| `ready` | Token URL'de değil ilk mesajdadır (loglara düşmez). `candidate_count: 0`: derste yüz kaydı **aktif** öğrenci yok. Bu yüzden kimse tanınamaz; bu doğru davranıştır. |
| `no_face_detected` | Gerçek YuNet modeli kareyi işledi ve yüz bulmadı. Kare yalnızca bellekte işlendi, hiçbir yere yazılmadı. |
| [WebSocket protokolü](../websocket-protocol.md) | Bir seferde tek kare, ≥ 200 ms aralık, ≤ 2 MB. Diğer sonuç türleri: `recognized_and_recorded`, `pending_review`, `duplicate_attendance`, `unknown_face`. Kapatma kodları 4401, 4403, 4404, 4409, 4503. |
| [Yüz tanıma hattı](mimari-ve-uml.md#6-yüz-tanıma-hattı-özet) | YuNet algılama → hizalama → SFace vektörü → kosinüs benzerliği → eşik kararı (≥ 0.50 kayıt, 0.363–0.50 öğretmen onayı, altı bilinmeyen). |

İsteğe bağlı yetki gösterimi: aynı komutu `--username demo_hoca2` ile çalıştırın. Beklenen:
`{"type":"error","code":"forbidden",…}` ve bağlantı **4403** ile kapanır (2026-12-07'de doğrulandı).

**Yüz kaydı ve rıza kuralları** (rol: **demo_admin**, Swagger):

| Adım | Uç | Beklenen | Anlatılacak |
|---|---|---|---|
| 5.1 | `POST /api/v1/face-enrollments/students/6` `{"consent_confirmed": false}` | **422** | Açık rıza beyanı olmadan kayıt başlatılamaz. |
| 5.2 | aynı uç, `{"consent_confirmed": true}` | **201** `enrollment_status: pending`, `consent_given_at` dolu | Rıza zamanı ve kaydeden admin saklanır. |
| 5.3 | `POST .../students/6/samples`, Swagger'da dosya seç: `bos-sahne.png` | **422** "Görüntüde yüz bulunamadı." | Kalite denetimi: tek yüz, yeterli boyut, netlik. Görüntü saklanmaz. |
| 5.4 | `POST .../students/6/activate` | **409** "Etkinleştirmek için en az 3 geçerli örnek gerekir." | En az 3 geçerli örnek zorunlu. |
| 5.5 | `GET /api/v1/face-enrollments` | kayıt `pending`, `sample_count: 0`; cevapta vektör **yok** | Vektörler hiçbir API cevabında dönmez. |
| 5.6 | `DELETE .../students/6` | **204** | Kayıt ve biyometrik veri silinir. |

Swagger bu uçta **Try it out** sonrası bir dosya seçici gösterir. Dosya seçici 2026-12-07'de tarayıcıda görüldü,
ama dosya seçip gönderme denenmedi. Aynı yükleme aşağıdaki `curl.exe` komutuyla doğrulandı (422 "Görüntüde yüz
bulunamadı."). Dosya seçici sorun çıkarırsa bunu kullanın. Token, Swagger'daki **Authorize** sonrası `curl`
örneğinden kopyalanır:

```powershell
curl.exe -s -X POST "http://127.0.0.1:8001/api/v1/face-enrollments/students/6/samples" -H "Authorization: Bearer <token>" -H "Content-Type: image/png" --data-binary "@$env:TEMP\faceattend-demo\bos-sahne.png"
```

**Şifreleme** (ekranda kod gösterilir: `app/face/crypto.py`): örnek vektörleri tek bir paket hâlinde Fernet
(AES-128-CBC + HMAC-SHA256) ile şifrelenir. Anahtar `FACE_ENCRYPTION_KEY` ortam değişkenindedir, veritabanında ve
depoda bulunmaz. Anahtar yoksa yüz uçları 503 döner.

## 6. İsteğe bağlı: gerçek yüzle deneme (yalnızca sunucuların kendi rızasıyla)

Bu adım **doğrulanmamıştır**. README'ye göre gerçek bir yüzle uçtan uca tanıma bu projede henüz denenmedi. Yalnızca
şu koşullarla yapılabilir:

- Yalnızca **sunum yapan öğrencilerin kendi yüzü** kullanılır ve kendileri açıkça rıza verir. Başka öğrencinin,
  hocanın veya izleyicinin yüzü kullanılmaz.
- Fotoğraflar yalnızca kendi bilgisayarınızda, depo dışında durur. **Asla commit edilmez.** Depoda `*.jpg`/`*.png`
  zaten git tarafından yok sayılır.
- Demo bitince yüz kaydı silinir (`DELETE /api/v1/face-enrollments/students/{id}`). Ardından `reset` ile demo
  veritabanı tamamen silinebilir.

Adımlar: demo_admin ile kendinizi temsil eden kurgusal bir öğrenci ekleyin ve DEMO101'e kaydedin. Rızayla yüz
kaydını başlatın, 3–10 net, tek yüzlü fotoğraf yükleyip etkinleştirin. Yeni bir oturum oluşturup başlatın ve
`ws_test_client.py` ile **başka** bir fotoğrafınızı gönderin.

Sonuç `recognized_and_recorded`, `pending_review` veya `unknown_face` olabilir. Ne çıkarsa olduğu gibi
gösterin. Eşik `HIGH = 0.50` kalibre edilmemiştir; sonuç bir doğruluk ölçümü değildir. Başarısız olursa bölüm 5
yeterlidir.

## 7. API-First ve Swagger — Senaryo F (2 dk)

| Adım | Ne açılır | Anlatılacak |
|---|---|---|
| 7.1 | http://127.0.0.1:8001/docs | 69 REST işlemi, 12 etiket; her uçta istek/cevap şeması ve hata kodları. |
| 7.2 | http://127.0.0.1:8001/openapi.json | Sözleşme koddan üretilir; frontend bu sözleşmeye göre geliştirilir. Ön yüz geliştiricisi için özet: `docs/development/api-contract.md` (açık PR #7). |
| 7.3 | Swagger'da bir şema (ör. `RecordCreateResponse`) | Pydantic şemaları hem doğrulama hem belge kaynağıdır. |
| 7.4 | Durum kodları | 200/201/204 başarı · 400 iş kuralı · 401 kimlik · 403 yetki · 404 yok · 409 çakışma/durum · 413/415 dosya · 422 doğrulama · 503 yüz motoru/anahtar yok. |

## 8. Yedek planlar

| Sorun | Belirti | Ne yapılır |
|---|---|---|
| Docker çalışmıyor | `docker compose up` hata verir | Docker Desktop'ı başlatın, ~30 sn bekleyip tekrar deneyin. |
| Demo API açılmıyor | `serve` "Demo veritabanı hazır değil" der | `reset` adımını çalıştırın. |
| Port 8001 dolu | `serve` adres kullanımda hatası | `serve --port 8002` ve `seed --base-url http://127.0.0.1:8002`. Senaryodaki adresleri buna göre değiştirin. |
| `seed` "zaten veri var" der | daha önce yüklenmiş | `reset --yes` → `serve` yeniden başlatmaya gerek yok → `seed`. |
| Yüz tanıma `unavailable` | sağlıkta `face_recognition: unavailable`, WebSocket 4503 | Model dosyaları (`scripts\download_models.py`) veya `.env`'de `FACE_ENCRYPTION_KEY` eksik. Bölüm 5'i diyagram ve protokol belgesiyle anlatın. |
| WebSocket istemcisi bağlanamıyor | bağlantı hatası | Oturumun `active` olduğunu kontrol edin (4.3). `--base-url ws://127.0.0.1:8001` verildiğinden emin olun. |
| Sayılar farklı | adımlar farklı sırayla yapıldı | `reset` + `seed` ile baştan alın. |

## 9. Demo sonrası temizlik

- Demo API penceresinde **Ctrl+C**.
- Demo veritabanını silmek için (kurgusal veri; geliştirme veritabanı etkilenmez):

  ```powershell
  docker exec faceattend-db psql -U faceattend -d postgres -c "DROP DATABASE IF EXISTS faceattend_demo WITH (FORCE)"
  ```

- `$env:TEMP\faceattend-demo` klasörünü silin. Bölüm 6 yapıldıysa kendi fotoğraflarınızı da silin.
