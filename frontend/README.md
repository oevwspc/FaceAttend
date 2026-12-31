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

Vite, `/api` isteklerini (WebSocket dahil) API'ye yönlendirir; bu yüzden backend'de CORS ayarı gerekmez. Hedef adres
`vite.config.ts` içinden belirlenir:

| Komut | API |
| --- | --- |
| `npm run dev` | geliştirme API'si `http://localhost:8000` |
| `npm run dev:demo` | demo API'si `http://127.0.0.1:8001` (bu portta ayrıca çalıştırdığınız ikinci bir API) |

API'nin nasıl başlatılacağı ana [README](../README.md#hızlı-başlangıç-windows--docker-desktop) içindedir.

Başka bir adres için `VITE_API_PROXY` ortam değişkenini verin (ör. `http://192.168.1.10:8000`) veya
`frontend/.env.local` dosyasına yazın (git'e girmez). WebSocket adresi varsayılan olarak sayfanın kendi adresidir;
gerekirse `VITE_WS_BASE_URL` ile değiştirilir (`ws://` veya `wss://` ile başlamalıdır).

> **Uyarı:** `VITE_` ile başlayan değişkenler derlenen istemci koduna gömülür ve siteyi açan herkes tarafından
> okunabilir. Bu değişkenlere asla parola, anahtar, token veya başka bir gizli bilgi yazmayın.

## Komutlar

| Komut | Ne yapar |
| --- | --- |
| `npm run dev` | Geliştirme sunucusu (5173), geliştirme API'sine bağlanır |
| `npm run dev:demo` | Geliştirme sunucusu (5173), demo API'sine (8001) bağlanır |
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

## Kamera

`src/components/LiveCamera.tsx`, aktif oturum ekranında (`/oturumlar/:id`) ve kapı ekranında (`/kapi`) kullanılır.

- **Açılma ve kapanma:** Kamera yalnızca **Kamerayı başlat** düğmesiyle açılır. Durdurunca, oturum kapanınca, kalıcı
  hatada ve sayfadan çıkınca bırakılır. Birden fazla kamera varsa seçilebilir; seçim bu cihazda hatırlanır.
- **Varsayılan: yalnızca önizleme.** Kareler sunucuya gönderilmez ve yoklama alınmaz.
- **Oturum bitince:** Oturum başka bir cihazdan bitirilse de kamera kapanır. Durum, oturum ekranında 5 sn'de, kapı
  ekranında 10 sn'de bir ve sekmeye dönülünce hemen yenilenir. Geçici bir ağ hatası kamerayı kapatmaz.
- **Arka plandaki sekme:** Başka sekmeye geçmek kamerayı kapatmaz. Durum sorgusu sürer, ama tarayıcı bunu
  seyrekleştirebilir. Kapanan kamera kendiliğinden yeniden açılmaz.
- **Canlı tanıma (varsayılan olarak kapalı, Faz 6'da doğrulanacak):** Yalnızca yerel geliştirmede denemek için
  `frontend/.env.development.local` dosyasına `VITE_LIVE_RECOGNITION=true` yazın. Bu dosya git'e girmez ve
  `npm run build` tarafından okunmaz; `.env.local` ise üretim derlemesine de girer, bu ayar için kullanmayın.
  Açıkken kareler [WebSocket protokolüyle](../docs/websocket-protocol.md) sunucuya gönderilir:
  - Token URL'de değil, ilk mesajda gönderilir. Aynı anda tek kare işlenir, saniyede en fazla 2 kare gönderilir.
  - Kareler tarayıcı deposuna yazılmaz. Yoklama kararını sunucu verir.
  - Bağlantı koparsa veya 15 sn cevap gelmezse artan aralıklarla (en fazla 15 sn) yeniden bağlanılır. Arka arkaya 10
    başarısız denemeden sonra vazgeçilir ve kamera kapanır. Yetki, oturum veya model hatasında hemen durur.
- **Gereksinimler:** kamera izni ve güvenli bir adres (`localhost` veya HTTPS).
- **Sınırlılıklar:** Gerçek bir yüzle uçtan uca tanıma doğrulanmadı. Canlılık tespiti yoktur; öğretmen gözetiminde
  kullanılmalıdır.

Yoklama, kameradan bağımsız olarak oturum ekranındaki sınıf listesinden elle alınabilir.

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
