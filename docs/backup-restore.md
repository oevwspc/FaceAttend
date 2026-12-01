# Yedekleme ve geri yükleme

Veritabanında kişisel veriler (öğrenci adları, numaraları, yoklama kayıtları) ve **şifreli** yüz vektörleri bulunur.
Yedek dosyalarını proje klasörünün ve paylaşılan klasörlerin dışında, erişimi kısıtlı bir yerde saklayın.

## Yedek alma

Veritabanı Docker'daki `faceattend-db` konteynerinde çalışır. PostgreSQL'in özel biçimiyle (`-Fc`) yedek alın:

```powershell
$hedef = "C:\Users\User\Desktop\Claude Code\FaceAttendBackups"
New-Item -ItemType Directory -Force $hedef | Out-Null
$dosya = Join-Path $hedef ("faceattend-" + (Get-Date -Format "yyyyMMdd-HHmmss") + ".dump")
docker exec faceattend-db pg_dump -U faceattend -Fc faceattend -f /tmp/faceattend.dump
docker cp faceattend-db:/tmp/faceattend.dump $dosya
docker exec faceattend-db rm /tmp/faceattend.dump
```

Yedeği doğrulayın. Dosya var olmalı, boş olmamalı ve içeriği okunabilmeli:

```powershell
(Get-Item $dosya).Length
docker cp $dosya faceattend-db:/tmp/check.dump
docker exec faceattend-db pg_restore --list /tmp/check.dump
docker exec faceattend-db rm /tmp/check.dump
```

> Yedek dosyası konteyner içinde oluşturulup `docker cp` ile dışarı alınır. Bu, ikili dosyanın Windows kabuğundaki
> yönlendirme (`>`) sırasında bozulmasını önler.

## Geri yükleme

**Dikkat:** Bu işlem hedef veritabanındaki mevcut tabloları silip yedektekilerle değiştirir. Önce mevcut durumun da
yedeğini alın.

```powershell
docker compose stop api
docker cp $dosya faceattend-db:/tmp/restore.dump
docker exec faceattend-db pg_restore -U faceattend -d faceattend --clean --if-exists /tmp/restore.dump
docker exec faceattend-db rm /tmp/restore.dump
docker compose start api
```

API yeniden açıldığında eksik migration'lar varsa otomatik uygulanır. Sağlık ucunu kontrol edin:
`http://localhost:8000/api/v1/health`.

## Şifreleme anahtarı (`FACE_ENCRYPTION_KEY`)

- Yüz vektörleri bu anahtarla şifrelenir. **Anahtar olmadan yedekteki yüz kayıtları kullanılamaz.**
- Anahtarı veritabanı yedeğiyle **aynı yerde saklamayın.** Örneğin bir parola yöneticisinde saklayın.
- Anahtar kaybolursa öğrenci ve yoklama verileri yine geri yüklenir, ancak yüz kayıtları çözülemez. Bu kayıtlar
  tanımada kullanılmaz ve yüz kaydı API'si "çözülemedi" hatası verir. Böyle bir durumda kayıtları silip
  (`DELETE /api/v1/face-enrollments/students/{id}`) yeniden alın.

## Proje kopyaları

Faz sonu kopyaları (`Desktop\Claude Code\FaceAttendCopyPhase<N>`) kaynak kodu ve git geçmişini içerir. Faz 4'ten
itibaren kopyalara `.env` dosyası (parolalar ve anahtarlar) **dahil edilmez**. Kopyadan çalıştırmak için
`.env.example` dosyasını `.env` olarak kopyalayıp değerleri yeniden girin.
