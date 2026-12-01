# Canlı yüz tanıma — WebSocket protokolü

Adres: `ws://<sunucu>:8000/api/v1/attendance/sessions/{session_id}/recognize`
(TLS arkasında `wss://`). Yalnızca **admin** veya **dersin öğretmeni**, yalnızca **aktif** (`active`)
oturum için bağlanabilir.

Kareler yalnızca sunucu belleğinde işlenir. Diske, veritabanına veya loga yazılmaz. Cevaplarda görüntü ya da yüz
vektörü yer almaz. `similarity`, kosinüs benzerliğidir (yüksek değer daha benzer demektir). **Olasılık değildir.**

## Akış

```
İstemci                                   Sunucu
  | -- bağlan ------------------------------> |
  | -- {"type":"auth","token":"<JWT>"} ----> |  (en geç 5 sn içinde; ilk mesaj olmalı)
  | <------------------------ {"type":"ready"} |
  | -- <ikili kare: JPEG/PNG baytları> ----> |
  | <-------- frame_result / no_face_detected  |
  | -- <sonraki kare> ----------------------> |  (cevabı aldıktan sonra)
  | ...                                       |
```

- **Kimlik doğrulama:** Token, `POST /api/v1/auth/login` ile alınan JWT'dir. URL'ye değil, ilk mesaja yazılır;
  böylece loglara düşmez.
- **Kare sırası:** Bağlantı başına aynı anda **tek kare** işlenir. Bir sonraki kareyi göndermek için önceki karenin
  cevabını bekleyin. Önceki kare işlenirken ya da iki kare arasındaki en kısa süre (`min_frame_interval_ms`,
  varsayılan 200 ms) dolmadan gelen kare kuyruğa alınmaz, atılır ve `processing_busy` döner.
- **Yeniden denetim:** Bağlantı açıkken, kare gönderilmese bile, en geç 10 sn'de bir şunlar yeniden denetlenir:
  - kullanıcı oturumu (çıkış yapılmış mı, süresi dolmuş mu),
  - kullanıcının aktifliği,
  - ders yetkisi,
  - oturumun durumu.

  Tanıma galerisi (derse kayıtlı, yüz kaydı aktif öğrenciler) 30 sn'de bir yenilenir. Ayrıca her yoklama yazımında
  öğrencinin yüz kaydı ve ders kaydı yeniden denetlenir.

## Sınırlar

| Sınır | Değer (ayar) |
|---|---|
| Kare boyutu | ≤ 2 MB (`FACE_MAX_FRAME_BYTES`) |
| Çözünürlük | uzun kenar ≤ 1920, kısa kenar ≤ 1080; uzun kenar ≥ 160, kısa kenar ≥ 120 |
| İşleme | uzun kenarı 1280'den büyük kare 1280'e küçültülür |
| Biçim | JPEG veya PNG |
| Kare aralığı | ≥ 200 ms (`FACE_WS_MIN_FRAME_INTERVAL_MS`) |
| WebSocket mesajı | ≤ 2 400 000 bayt (uvicorn `--ws-max-size`); daha büyüğünde bağlantı 1009 ile kapanır |
| Kimlik doğrulama mesajı | ≤ 8192 karakter |

Boyutlar önce dosya başlığından okunur. Başlığında sınırı aşan boyut bildiren dosya hiç çözülmez
(sıkıştırma bombası koruması).

## Sunucu mesajları

### `ready`
```json
{"type": "ready", "session_id": 12, "candidate_count": 28,
 "limits": {"max_frame_bytes": 2097152, "max_width": 1920, "max_height": 1080, "min_frame_interval_ms": 200}}
```
`candidate_count`: tanınabilecek öğrenci sayısı (derse kayıtlı ve yüz kaydı aktif).

### `frame_result` — en az bir yüz bulundu
Karedeki **her yüz ayrı ayrı** değerlendirilir:
```json
{"type": "frame_result", "frame_id": 41, "frame_size": [1280, 720], "processing_ms": 87, "faces": [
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

| `result` | Anlamı |
|---|---|
| `recognized_and_recorded` | puan ≥ `FACE_MATCH_HIGH_THRESHOLD`; yoklama `face` yöntemiyle yazıldı. 15 dk sonra gelen öğrenci `late` sayılır. |
| `duplicate_attendance` | öğrencinin bu oturumda zaten kaydı var; yeni kayıt açılmadı (`attendance_status` mevcut durumdur) |
| `pending_review` | `LOW ≤ puan < HIGH`; yoklama yazılmadı, öğretmen onayı için aday açıldı/güncellendi (`candidate_id`) |
| `unknown_face` | puan < LOW veya aday yok; **öğrenci ve puan gönderilmez**, hiçbir şey saklanmaz |

`frame_size`: İstemcinin gönderdiği karenin `[genişlik, yükseklik]` değeri (piksel).

`box`: `[x, y, genişlik, yükseklik]` piksel, **gönderilen karenin** koordinatlarında. Kutu doğrudan istemcinin kendi
görüntüsü üzerine çizilebilir.
- Uzun kenarı 1280 pikselden büyük kareler sunucuda yalnızca işlem için küçültülür. Kutular küçültülmüş karede
  bulunup `frame_size`'a geri ölçeklenir; bu yüzden birkaç piksellik yuvarlama farkı olabilir.
- Kare istemcide gönderilmeden önce ölçeklendiyse (örneğin video 1920 genişliğindeyken 640 genişliğe
  çevrildiyse), kutuyu ekrandaki görüntüye taşımak istemcinin işidir: `ekran_x = box_x * ekran_genişliği /
  frame_size[0]`.

Aynı karede iki yüz aynı öğrenciye eşleşirse yalnızca en yüksek puanlı yüz o öğrenciye atanır, diğeri
`unknown_face` olur.

Her yüz, her karede veritabanında yeniden denetlenir: yüz kaydı hâlâ aktif mi, öğrenci hâlâ derse kayıtlı mı?
Kaydı iptal edilen öğrenci bir sonraki karede artık tanınmaz ve adı dönülmez.

### `no_face_detected`
```json
{"type": "no_face_detected", "frame_id": 42, "frame_size": [1280, 720], "processing_ms": 35}
```

### `invalid_frame`
Bağlantı açık kalır.
```json
{"type": "invalid_frame", "frame_id": 43, "code": "decode_failed", "message": "Görüntü çözülemedi; dosya bozuk olabilir."}
```
`code` değerleri: `decode_failed`, `unsupported_format`, `too_large`, `too_small`.

### `processing_busy`
Kare atıldı; bağlantı açık kalır.
```json
{"type": "processing_busy", "message": "Önceki kare işleniyor veya kareler çok sık gönderiliyor; bu kare atlandı."}
```

### `session_closed`
Oturum aktif değil veya bitti. Ardından bağlantı **4409** koduyla kapanır.
```json
{"type": "session_closed", "message": "Yoklama oturumu aktif değil."}
```

### `error`
```json
{"type": "error", "code": "unauthorized", "message": "Kimlik doğrulanamadı veya oturumunuz sona erdi. Lütfen tekrar giriş yapın."}
```

| `code` | Bağlantı |
|---|---|
| `unauthorized` | kapanır, 4401 (geçersiz/eksik token, 5 sn içinde `auth` gelmedi, çıkış yapıldı, kullanıcı pasif) |
| `forbidden` | kapanır, 4403 (dersin öğretmeni değil; ders başka öğretmene verildi) |
| `not_found` | kapanır, 4404 (oturum yok) |
| `engine_unavailable` | kapanır, 4503 (model dosyaları veya `FACE_ENCRYPTION_KEY` eksik) |
| `unexpected_message` | açık kalır (kimlik doğrulamadan sonra metin mesajı gönderildi) |
| `internal` | açık kalır (beklenmeyen hata; ayrıntı sunucu logunda, kare içeriği olmadan) |

## Kapatma kodları

| Kod | Neden |
|---|---|
| 4401 | kimlik doğrulama |
| 4403 | yetki |
| 4404 | oturum bulunamadı |
| 4409 | oturum aktif değil / bitti |
| 4503 | yüz tanıma kullanılamıyor |

## Komut satırı test istemcisi

```powershell
.venv\Scripts\python.exe scripts\ws_test_client.py --session-id 3 --username hoca --images .\kareler
```
`requirements-dev.txt` paketleri gerekir (`httpx`).
