# FaceAttend web arayüzü

React 19 + Vite + TypeScript ile yazılmış yönetim ve öğretmen arayüzü. Tüm veriler `/api/v1` REST API'sinden gelir.

## Çalıştırma (geliştirme)

1. Backend'i başlatın (bkz. ana [README](../README.md#hızlı-başlangıç-windows--docker-desktop)). API
   http://localhost:8000 adresinde çalışmalı.
2. Bu klasörde:

   ```powershell
   npm install
   npm run dev
   ```

3. http://localhost:5173 adresini açın. `admin` kullanıcı adı ve `FIRST_ADMIN_PASSWORD` parolasıyla giriş yapın.

Vite, `/api` isteklerini (WebSocket dahil) API'ye yönlendirir; bu yüzden backend'de CORS ayarı gerekmez. API başka
bir adresteyse `VITE_API_PROXY` ortam değişkeniyle değiştirin, örneğin `VITE_API_PROXY=http://192.168.1.10:8000`.

## Komutlar

| Komut | Ne yapar |
| --- | --- |
| `npm run dev` | Geliştirme sunucusu (5173) |
| `npm run build` | Tip denetimi + üretim derlemesi (`dist/`) |
| `npm run preview` | Derlenmiş sürümü 4173 portunda sunar (aynı yönlendirmeyle) |
| `npm run typecheck` | Yalnızca TypeScript denetimi |
| `npm run api:types` | Çalışan API'nin OpenAPI şemasından `src/api/schema.d.ts` tiplerini yeniden üretir |

API'de bir uç nokta veya şema değiştiğinde `npm run api:types` çalıştırıp `npm run typecheck` ile arayüzün hâlâ uyumlu
olduğunu denetleyin. İstemci `openapi-fetch` kullanır; yollar ve gövdeler bu tiplerden denetlenir.

## Ekranlar

| Yol | Ekran | Kim görür |
| --- | --- | --- |
| `/` | Pano (öğrenci rolünde kısa özet) | herkes |
| `/oturumlar`, `/oturumlar/:id` | Yoklama oturumları, canlı yoklama, onay bekleyenler, düzeltme geçmişi | admin, öğretmen |
| `/ogrenciler` | Öğrenci listesi, ayrıntı paneli, yüz kaydı (yalnızca admin) | admin, öğretmen |
| `/dersler`, `/dersler/:id` | Dersler, haftalık program, derse öğrenci kaydı | admin, öğretmen |
| `/raporlar` | Ders bazında katılım raporu, CSV | admin, öğretmen |
| `/ogretmenler`, `/derslikler`, `/kullanicilar` | Yönetim | admin |
| `/kapi` | Kapı ekranı (kiosk) | admin |
| `/hesabim` | Profil, parola, açık oturumlar | herkes |

## Kamera durumu

Kapı kamerası henüz arayüze bağlı değil. Şimdilik:

- Yoklama, oturum ekranındaki sınıf listesinden elle alınır ya da onay bekleyen adaylar onaylanır.
- Kapı ekranı seçilen dersliğin aktif oturumunu gösterir ve kamera alanında bir yer tutucu bulunur.
- Kamera bağlandığında kapı ekranı `docs/websocket-protocol.md` içindeki WebSocket'e görüntü gönderecek.

## Yapı

```
src/
  api/        openapi-fetch istemcisi, üretilmiş şema tipleri
  auth/       giriş, oturum belirteci (sessionStorage)
  components/ ortak arayüz parçaları, menü, grafikler
  lib/        biçimlendirme ve veri kancaları
  pages/      ekranlar
  styles.css  renk ve tipografi belirteçleri, bileşen stilleri
```
