# Katkıda bulunma

Katkılarınız için teşekkürler. FaceAttend bir bitirme projesidir; büyük değişikliklerden önce lütfen bir issue açıp
fikrinizi paylaşın.

## Geliştirme ortamı

1. README'deki [Hızlı başlangıç](README.md#hızlı-başlangıç-windows--docker-desktop) adımlarını izleyin.
2. Testler gerçek bir PostgreSQL test veritabanında (`faceattend_test`) çalışır. Veritabanı konteyneri açık olmalı.
   Yerel parolanız farklıysa `TEST_DATABASE_URL` ortam değişkenini ayarlayın.

```powershell
.venv\Scripts\python.exe -m pytest
.venv\Scripts\python.exe -m ruff check --select F,E9,B,S --ignore S101 app scripts tests
.venv\Scripts\python.exe -m pip_audit -r requirements.txt
```

## Kurallar

- **Dal ve pull request:** Her değişiklik ayrı bir dalda ve pull request ile gelir; `main`'e doğrudan push
  yapılmaz.
- **Testler:** Yeni davranış testle gelir. Önce başarısız olan testi yazın.
- **Dil:** Kullanıcıya dönen mesajlar Türkçe, kod tanımlayıcıları İngilizce.
- **Yoklama yazımı:** Yoklama yalnızca `attendance_service.record_attendance()` ile yazılır; ikinci bir yazma yolu
  eklemeyin.
- **Veritabanı şeması:** Şema değişiklikleri Alembic migration'ı ile yapılır; mevcut veriler korunmalıdır.

## Kişisel ve biyometrik veri

Aşağıdakileri **asla** depoya, issue'lara veya pull request'lere eklemeyin:

- gerçek kişilere ait yüz fotoğrafları veya videoları,
- veritabanı yedekleri ve dökümleri,
- `.env` dosyaları, parolalar, anahtarlar ve token'lar,
- gerçek öğrenci adları, numaraları veya iletişim bilgileri.

Testler yalnızca sentetik veri kullanır. Gerçek yüzlerle deneme yapacaksanız fotoğrafları yalnızca kendi
bilgisayarınızda tutun ve `FACEATTEND_TEST_FACES_DIR` ile verin. Bu fotoğraflarda kişilerin açık rızası olmalıdır.
