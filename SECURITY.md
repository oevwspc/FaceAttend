# Güvenlik politikası

## Güvenlik açığı bildirme

Bir güvenlik açığı bulduysanız **herkese açık bir issue açmayın.** GitHub'ın **Security → Report a vulnerability**
(özel güvenlik bildirimi) özelliğini kullanın. Bildirime şunları ekleyin:

- açığın kısa tanımı ve etkisi,
- yeniden üretme adımları (gerçek kişisel veri veya gerçek yüz fotoğrafı içermeden),
- etkilenen sürüm veya commit.

Bu bir öğrenci projesidir; yanıt süresi garanti edilmez. Bildirimleri en kısa sürede incelemeye çalışırız.

## Kapsam

Kapsam dahilinde:

- kimlik doğrulama ve yetki atlatma,
- yoklama kayıtlarının yetkisiz değiştirilmesi,
- yüz verisinin (şifreli vektörlerin) veya kişisel verinin sızması,
- WebSocket ve görüntü işleme üzerinden servis dışı bırakma.

Kapsam dışı:

- yüz tanımanın basılı fotoğraf veya ekranla kandırılabilmesi. Canlılık tespiti olmadığı README'de belgelenmiştir.
- üçüncü taraf bağımlılıklardaki, bu projeye özgü olmayan açıklar. Bunları ilgili projeye bildirin.

## Gizli bilgiler

- `.env` dosyası, veritabanı parolaları, `JWT_SECRET_KEY` ve `FACE_ENCRYPTION_KEY` asla depoya eklenmez.
- Bir gizli bilgi yanlışlıkla commit edilirse, onu sonraki bir commit'te silmek yeterli değildir: değer git
  geçmişinde kalır. Önce bilgiyi **hemen yenileyin** (rotate), ardından geçmişin temizlenmesini planlayın.
