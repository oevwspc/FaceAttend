# FaceAttend — Mimari ve UML diyagramları

Bu belge sunumda gösterilecek mimari ve UML diyagramlarını içerir. Diyagramlar `main` dalındaki koddan
(`app/models`, `app/api/routes`, `app/services`, `app/face`, `frontend/`) çıkarılmıştır. Planlanan ama henüz yazılmamış
bileşenler **kesik çizgiyle** ve "planlanan" etiketiyle gösterilir.

Diyagramlar [Mermaid](https://mermaid.js.org/) ile yazılmıştır. GitHub bunları doğrudan çizer. Tek istisna kullanım
durumu diyagramıdır (§2): standart UML şekilleri için ayrı bir SVG dosyasıdır. Sunum için
https://mermaid.live adresine yapıştırıp PNG/SVG olarak dışa aktarabilirsiniz.

İlgili belgeler: [sunum-rehberi.md](sunum-rehberi.md) · [canli-demo-senaryosu.md](canli-demo-senaryosu.md) ·
[../websocket-protocol.md](../websocket-protocol.md)

---

## 1. Sistem mimarisi (bileşen / dağıtım)

```mermaid
flowchart LR
    subgraph Istemci["İstemciler"]
        FE["React web arayüzü<br/>(frontend/, Vite)"]
        SW["Swagger UI<br/>(/docs)"]
        WSC["scripts/ws_test_client.py<br/>(komut satırı WebSocket istemcisi)"]
    end

    subgraph API["FastAPI uygulaması (app/)"]
        R["api/routes<br/>REST uçları + WebSocket"]
        D["api/deps<br/>JWT doğrulama, roller, sayfalama"]
        S["services<br/>iş kuralları: yoklama, erişim,<br/>yüz kaydı, tanıma, raporlar"]
        F["face<br/>YuNet + SFace (OpenCV),<br/>görüntü denetimi, Fernet şifreleme"]
        M["models<br/>SQLAlchemy ORM"]
    end

    DB[("PostgreSQL 16<br/>Alembic migration'ları")]
    MOD[["models/*.onnx<br/>(git'e eklenmez, salt okunur)"]]

    FE -- "HTTP + JSON (JWT Bearer)<br/>Vite /api yönlendirmesi" --> R
    FE -. "WebSocket: tarayıcı kamerası<br/>(PLANLANAN)" .-> R
    SW -- "HTTP + JSON (JWT Bearer)" --> R
    WSC -- "WebSocket: JSON + ikili kare" --> R
    R --> D --> S
    R --> S
    S --> F
    S --> M --> DB
    F --> MOD
```

- **Docker Compose** iki servis çalıştırır: `api` (FastAPI + uvicorn) ve `db` (PostgreSQL 16). Portlar yalnızca
  yerel bilgisayara açıktır (`127.0.0.1`).
- **Canlı demoda** aynı uygulama kodu, `scripts/demo.py serve` ile yerel sanal ortamdan (`.venv`) port 8001'de
  çalışır. Veritabanı yine Docker'daki PostgreSQL'dir, ama ayrı bir demo veritabanı (`faceattend_demo`)
  kullanılır. Bunun nedeni demo verisini geliştirme verisinden ayırmaktır.
- **Katmanlar:** route'lar HTTP ve yetkiyi, servisler iş kurallarını, modeller veriyi yönetir. Yoklama tek bir
  yerden yazılır: `attendance_service.record_attendance()`.
- **Web arayüzü** (`frontend/`, React + Vite) REST API'ye bağlı çalışır. Ekranlar:
  - giriş ve pano;
  - yoklama oturumları, elle yoklama ve onay bekleyen adaylar;
  - öğrenciler ve yüz kaydı, dersler ve program;
  - raporlar ve yönetim ekranları.

  Arayüzün `/api` istekleri Vite üzerinden API'ye yönlendirilir. Tarayıcı aynı kaynakla konuştuğu için CORS
  gerekmez. API tipleri, API'nin OpenAPI şemasından üretilir.
- **Henüz bağlı değil:** tarayıcı kamerasıyla canlı tanıma (kesik çizgi). WebSocket ucu backend'de hazırdır ve
  `scripts/ws_test_client.py` ile test edilir. Arayüz tarafı geliştirme aşamasındadır. Kapı ekranı şimdilik yalnızca
  aktif oturumu gösterir.

## 2. Kullanım durumları (use case)

![FaceAttend kullanım durumu diyagramı](use-case.svg)

Diyagram standart UML gösterimiyle çizilmiştir: çöp adam aktörler, elips kullanım durumları ve sistem sınırı.
Mermaid'de bu şekiller olmadığı için diyagram ayrı bir SVG dosyasıdır: [use-case.svg](use-case.svg). Dosyayı slayta
doğrudan ekleyebilirsiniz.

**Nasıl okunur:**

- **Roller:** roller bir hiyerarşi oluşturur. Üç bant, üç yetki düzeyine karşılık gelir:
  - **Kullanıcı:** giriş yapmış herkes.
  - **Personel:** admin veya öğretmen.
  - **Admin.**

  Bu hiyerarşi koddaki `CurrentUser`, `StaffUser` ve `AdminUser` bağımlılıklarıyla aynıdır (`app/api/deps.py`). Üçgen
  uçlu oklar genellemedir: alt rol, üst rolün yapabildiği her şeyi yapar. Örneğin öğretmen, hem yoklama bandını hem de
  hesap bandını kullanır.
- **«include»:** bir işin her zaman parçası olan adımdır.
  - Canlı tanıma ve elle yoklama, kaydı aynı yerden yazar: `attendance_service.record_attendance()`.
  - Bir kaydın düzeltilmesi, düzeltme geçmişine de yazılır.
  - Yüz kaydı, öğrencinin açık rızası olmadan başlatılamaz.
- **«extend»:** koşula bağlı ek adımdır. Benzerlik puanı sınır bölgede kalırsa yoklama otomatik alınmaz; öğrenci aday
  listesine düşer ve öğretmen onaylar ya da reddeder.
- **Kapsam:** aynı kullanım durumu her rolde farklı veri görür. Bu kurallar `app/services/access.py` içindedir.

| Rol | Kapsam (`app/services/access.py`) |
|---|---|
| Admin | her şey |
| Öğretmen | yalnızca kendisine atanmış dersler ve bu derslere kayıtlı öğrenciler |
| Öğrenci | yalnızca kendi profili, kayıtlı olduğu dersler ve kendi yoklama geçmişi |

## 3. Veritabanı tasarımı (ER diyagramı)

14 tablo, 4 Alembic migration'ı (`0001`–`0004`). Tablolar, ilişkiler ve anahtar sütunlar `app/models` ile
uyumludur. Okunabilirlik için diyagram **sadeleştirilmiştir**:
- Zaman damgası sütunları (`created_at`, `updated_at` vb.) gösterilmez.
- Kullanıcıya işaret eden denetim alanlarının bir kısmı (`created_by`, `decided_by` vb.) ilişki çizgisi olarak
  çizilmez.

Tam liste için `app/models/*.py` dosyalarına bakın.

```mermaid
erDiagram
    users ||--o{ user_sessions : "açar"
    users |o--o| teachers : "hesap bağlantısı"
    users |o--o| students : "hesap bağlantısı"
    users ||--o{ audit_logs : "işlem yapar"
    teachers |o--o{ courses : "verir"
    courses ||--o{ course_enrollments : ""
    students ||--o{ course_enrollments : "kayıtlıdır"
    courses ||--o{ course_schedules : "haftalık program"
    classrooms ||--o{ course_schedules : ""
    courses ||--o{ attendance_sessions : ""
    classrooms ||--o{ attendance_sessions : ""
    attendance_sessions ||--o{ attendance_records : ""
    students ||--o{ attendance_records : ""
    attendance_records ||--o{ attendance_corrections : "düzeltme geçmişi"
    students ||--o| face_enrollments : "en fazla bir"
    attendance_sessions ||--o{ recognition_candidates : ""
    students ||--o{ recognition_candidates : ""
    recognition_candidates |o--o| attendance_records : "onaylanınca"

    users {
        int id PK
        string username UK
        string email UK
        string hashed_password "Argon2"
        enum role "admin | teacher | student"
        bool is_active
    }
    user_sessions {
        string id PK "UUID; JWT 'sid'"
        int user_id FK
        datetime expires_at
        datetime revoked_at "çıkışta dolar"
    }
    students {
        int id PK
        string full_name
        string student_number UK
        string email UK
        int user_id FK, UK
    }
    teachers {
        int id PK
        string full_name
        string email UK
        int user_id FK, UK
    }
    courses {
        int id PK
        string course_code UK
        string course_name
        int teacher_id FK "ON DELETE SET NULL"
    }
    classrooms {
        int id PK
        string classroom_name UK
        int capacity "CHECK > 0"
    }
    course_enrollments {
        int id PK
        int student_id FK
        int course_id FK
    }
    course_schedules {
        int id PK
        int course_id FK
        int classroom_id FK
        smallint weekday "0-6"
        time start_time
        time end_time "CHECK end > start"
    }
    attendance_sessions {
        int id PK
        int course_id FK
        int classroom_id FK
        enum status "planned | active | ended"
        datetime start_time
        datetime end_time
    }
    attendance_records {
        int id PK
        int attendance_session_id FK
        int student_id FK
        enum attendance_status "present | late | absent | excused"
        enum recognition_method "face | manual | system"
        float confidence "0-1 veya null"
        int reviewed_by FK
    }
    attendance_corrections {
        int id PK
        int attendance_record_id FK
        enum previous_status
        enum new_status
        string reason
        int corrected_by FK
    }
    face_enrollments {
        int id PK
        int student_id FK, UK
        bytes encrypted_face_representation "Fernet ile şifreli"
        enum enrollment_status "pending | active | revoked"
        int sample_count
        datetime consent_given_at
        int consent_recorded_by FK
    }
    recognition_candidates {
        int id PK
        int attendance_session_id FK
        int student_id FK
        float similarity "kosinüs, olasılık değil"
        enum status "pending | approved | rejected | superseded | expired"
        int attendance_record_id FK
    }
    audit_logs {
        int id PK
        int actor_user_id FK
        string action
        string entity_type
        string description
    }
```

**Veritabanı düzeyindeki bütünlük kuralları:**
- Bir öğrencinin bir oturumda en fazla **bir** yoklama kaydı olabilir: `UNIQUE(student_id, attendance_session_id)`.
- Bir öğrenci bir derse bir kez kaydolabilir: `UNIQUE(student_id, course_id)`.
- Bir öğrencinin en fazla bir yüz kaydı olabilir: `UNIQUE(student_id)`.
- Bir oturumda bir öğrenci için en fazla bir **bekleyen** aday olabilir: `status = 'pending'` koşullu kısmi
  benzersiz indeks.
- Yoklaması olan ders, derslik ve öğrenci silinemez (`ON DELETE RESTRICT`).
- `CHECK` kısıtları: derslik kapasitesi, ders saati sırası, hafta günü aralığı, güven puanı aralığı.

## 4. Durum diyagramları

### Yoklama oturumu

```mermaid
stateDiagram-v2
    [*] --> planned: POST /attendance/sessions
    planned --> [*]: DELETE (yalnızca planned)
    planned --> active: POST .../start<br/>(aynı ders/derslikte açık oturum yoksa)
    active --> ended: POST .../end<br/>(kaydı olmayanlar 'absent' işaretlenir)
    ended --> [*]
    note right of active
        Yüz tanıma ve manuel kayıt açık.
        Bekleyen aday varsa bitirme 409 döner;
        ?force=true ile adaylar 'expired' olur.
    end note
    note right of ended
        Manuel kayıt ve düzeltme hâlâ yapılabilir.
    end note
```

### Yüz kaydı

```mermaid
stateDiagram-v2
    [*] --> pending: POST (consent_confirmed = true)
    pending --> pending: POST .../samples (en fazla 10)
    pending --> active: POST .../activate (en az 3 geçerli örnek)
    pending --> revoked: POST .../revoke
    active --> revoked: POST .../revoke (yüz verisi hemen silinir)
    pending --> [*]: DELETE
    active --> [*]: DELETE
    revoked --> [*]: DELETE
```

### Tanıma adayı (öğretmen incelemesi)

```mermaid
stateDiagram-v2
    [*] --> pending: LOW ≤ benzerlik < HIGH
    pending --> approved: öğretmen onaylar → yoklama yazılır
    pending --> rejected: öğretmen reddeder
    pending --> superseded: öğrencinin kaydı zaten var
    pending --> expired: oturum force=true ile bitirildi
```

## 5. Sıra diyagramları

### Giriş ve yetkilendirme

```mermaid
sequenceDiagram
    actor K as Kullanıcı
    participant API as FastAPI
    participant DB as PostgreSQL
    K->>API: POST /auth/login (form: username, password)
    API->>DB: kullanıcıyı bul (ad veya e-posta)
    API->>API: Argon2 parola doğrulama
    API->>DB: user_sessions satırı aç (UUID)
    API-->>K: 200 {access_token (JWT: sub, sid, exp), expires_at, user}
    K->>API: GET /students (Authorization: Bearer …)
    API->>API: JWT imzası ve süresi
    API->>DB: oturum iptal edilmemiş mi? kullanıcı aktif mi?
    API->>API: rol ve kayıt görünürlüğü
    API-->>K: 200 (rolüne göre filtrelenmiş liste) veya 401 / 403
    K->>API: POST /auth/logout
    API->>DB: revoked_at = şimdi
    API-->>K: 204 — aynı token artık 401 alır
```

### Yoklama oturumu (manuel yol)

```mermaid
sequenceDiagram
    actor O as Öğretmen
    participant API as FastAPI
    participant AS as attendance_service
    participant DB as PostgreSQL
    O->>API: POST /attendance/sessions {course_id, classroom_id}
    API-->>O: 201 status = planned
    O->>API: POST /sessions/{id}/start
    API->>AS: start_session
    AS->>DB: aynı ders veya derslikte açık oturum var mı?
    AS-->>API: yoksa status = active (varsa 409)
    API-->>O: 200 status = active, start_time
    O->>API: POST /sessions/{id}/records {student_id, attendance_status}
    API->>AS: record_attendance (derse kayıtlı mı? zaten kaydı var mı?)
    AS->>DB: INSERT (UNIQUE kısıtı tekrarı engeller)
    API-->>O: 201 created = true (tekrarında 200 created = false)
    O->>API: PATCH /attendance/records/{id} {attendance_status, reason}
    API->>DB: kayıt + attendance_corrections satırı
    API-->>O: 200 correction_count = 1
    O->>API: POST /sessions/{id}/end
    API->>AS: end_session (kaydı olmayanlara absent / system)
    API-->>O: 200 status = ended, marked_absent = N
```

### Canlı yüz tanıma (WebSocket)

```mermaid
sequenceDiagram
    actor O as Öğretmen istemcisi
    participant WS as WebSocket ucu
    participant FE as face (YuNet + SFace)
    participant RS as recognition_service
    participant DB as PostgreSQL
    O->>WS: bağlan /attendance/sessions/{id}/recognize
    O->>WS: {"type":"auth","token":"<JWT>"} (ilk mesaj, ≤ 5 sn)
    WS->>DB: oturum, rol, ders yetkisi, oturum aktif mi?
    WS->>DB: galeri: derse kayıtlı + yüz kaydı aktif öğrenciler (şifre çözülür, bellekte)
    WS-->>O: {"type":"ready", candidate_count, limits}
    loop her kare (bir seferde tek kare, ≥ 200 ms aralık)
        O->>WS: ikili JPEG/PNG (≤ 2 MB)
        WS->>FE: boyut/biçim denetimi → YuNet ile yüz algılama → SFace vektörü
        FE-->>WS: yüzler + vektörler (yalnızca bellekte)
        WS->>RS: kosinüs benzerliği → eşik kararı
        RS->>DB: ≥ HIGH: yoklama (face) / LOW–HIGH: aday / < LOW: hiçbir şey
        WS-->>O: frame_result (yüz başına sonuç) veya no_face_detected / invalid_frame
    end
    Note over WS,FE: Kare diske, veritabanına veya loga yazılmaz.
```

### Aday onayı

```mermaid
sequenceDiagram
    actor O as Öğretmen
    participant API as FastAPI
    participant RS as recognition_service
    participant DB as PostgreSQL
    O->>API: GET /sessions/{id}/candidates?status=pending
    API-->>O: [{id, student, similarity, seen_count, …}]
    O->>API: POST /sessions/{id}/candidates/{cid}/approve
    API->>RS: approve_candidate
    RS->>DB: oturum (paylaşımlı kilit) → aday (kilit)
    RS->>DB: oturum aktif mi? yüz kaydı aktif mi? derse kayıtlı mı?
    RS->>DB: yoklama (face, reviewed_by = öğretmen) + aday approved
    API-->>O: 200 status = approved, attendance_record_id
```

## 6. Yüz tanıma hattı (özet)

```mermaid
flowchart LR
    K["Kamera karesi<br/>(JPEG/PNG baytları)"] --> V["Denetim<br/>boyut ≤ 2 MB, çözünürlük,<br/>biçim, sıkıştırma bombası"]
    V --> Y["YuNet<br/>yüz algılama<br/>(kutu + puan + 5 nokta)"]
    Y --> H["Hizalama + SFace<br/>128 boyutlu yüz vektörü"]
    H --> C["Kosinüs benzerliği<br/>galerideki öğrencilerle"]
    C --> D{"Eşik kararı"}
    D -- "≥ HIGH (0.50)" --> R["Yoklama yazılır<br/>(present / late)"]
    D -- "LOW (0.363) – HIGH" --> P["Öğretmen onayına aday"]
    D -- "< LOW" --> U["unknown_face<br/>kimlik verilmez"]
```

- **Yüz kaydı:** 3–10 örnek fotoğrafın her birinden normalize edilmiş bir SFace vektörü çıkarılır. Vektörlerin
  listesi tek bir paket hâlinde **Fernet** (AES-128-CBC + HMAC-SHA256) ile şifrelenip
  `face_enrollments.encrypted_face_representation` sütununa yazılır (`app/face/crypto.py`). Tanımada bir yüz,
  öğrencinin tüm örnekleriyle karşılaştırılır ve en yüksek benzerlik kullanılır (`app/face/matcher.py`). Anahtar
  `FACE_ENCRYPTION_KEY` ortam değişkenindedir ve veritabanında bulunmaz.
- **Kareler:** yalnızca bellekte işlenir; diske, veritabanına veya loga yazılmaz. Cevaplarda görüntü veya vektör yer
  almaz.
- **Eşikler:** `LOW = 0.363` OpenCV'nin SFace örneğindeki değerdir. `HIGH = 0.50` **kalibre edilmemiş** geçici bir
  değerdir.
