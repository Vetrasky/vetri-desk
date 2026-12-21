# Yayına alma

Amaç: müşterilerin linke her yerden girebilmesi. Gerekenler: Docker çalıştırabilen bir sunucu (VPS) ya da kalıcı disk (volume) veren bir platform.

## Önce bilmen gerekenler
- **Veri varsayılan olarak tek bir dosyada** (`/data/data.db`; PostgreSQL için aşağıdaki bölüme bak). Disk kalıcı değilse her yeniden başlatmada sipariş, ticket ve sohbetler silinir. Ücretsiz katmanlarda çoğu zaman disk kalıcı olmaz; platformun "persistent volume / disk" özelliğini ve `/data` yoluna bağlanabildiğini kontrol et.
- **Groq limiti:** ücretsiz planda günde yaklaşık 1000 istek var. Bir sohbet mesajı 1-3 istek harcar; yani günde birkaç yüz müşteri mesajı. Gerçek müşteri trafiğinde ücretli plan gerekir.
- **`INVITE_CODE` mutlaka koy.** Yoksa internetteki herkes kayıt olup Groq kotanı kullanabilir.
- Müşteri e-postaları kişisel veridir (KVKK). Yalnızca gerekeni sakla, yedeği korumalı tut.

- **`PUBLIC_URL`** (isteğe bağlı): sabit alan adın varsa panel balon kodunu ve müşteri linkini bu adresle üretir.
- **`PROXY_HOPS`** (Dockerfile'da 1): uygulamanın önünde kaç proxy olduğu. Caddy ya da platformun kendi yönlendiricisi = 1; Cloudflare + Caddy = 2. Yanlış ayarlanırsa giriş ve mesaj sınırları herkese ortak ya da atlatılabilir olur.

## Hızlı deneme: kendi bilgisayarını internete aç
Müşteri başka bir bilgisayardan / telefondan girsin diye, kurulum yapmadan:
1. `.env` içinde `INVITE_CODE=` satırına bir kod yaz.
2. [cloudflared](https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/downloads/) kur (Windows: `winget install Cloudflare.cloudflared`).
3. `internete-ac.bat` çift tıkla (Mac/Linux: `./baslat.sh paylas`). Çıkan `https://....trycloudflare.com` adresini bul.
4. Paneli **o adresten** aç. Balon kodu, müşteri linki ve örnek mağaza sayfası artık bu adresle üretilir.

Sınırları: adres her başlatışta değişir, bilgisayar kapanınca site kapanır, kesinti garantisi yoktur. Kalıcı iş için aşağıdaki sunucu seçeneklerini kullan.

## Ekip, denetim, KVKK
- **Rol:** Panelde Yönetim → Ekip. *Temsilci* yalnızca ticket görür, cevaplar, çözer. Sipariş, kurallar, para işlemi (iade / çek), API anahtarı ve silme yönetici işidir.
- **Denetim kaydı:** kim ne zaman ne yaptı (giriş, çözme, para işlemi, silme, dışa aktarma). Yönetim → Denetim kaydı.
- **KVKK:** Yönetim → Müşteri verisi: e-posta ile müşterinin tüm verisini indir veya kalıcı sil.

## Ayarlar ve e-posta ile cevap
- **SLA ve otomatik atama** (Yönetim sekmesi): aciliyete göre cevap süresi (saat) ve kategoriye göre otomatik atama (ör. iade → Ayşe); yönlendirmesi olmayanlar isteğe bağlı en az açık işi olan temsilciye verilir. Süreyi değiştirince açık ticket'ların bitiş zamanı da yeniden hesaplanır. Müşteri sohbetinden gelen ticket, yapay zekâ analizi bitince atanır; analiz başarısız olursa atamasız kalır.
- **Durumlar:** Açık → Yanıtlandı → Kapatıldı (Yeniden aç her ikisinden de açar).
- **Cevabı e-postayla gönder:** SMTP tanımlıysa, müşteri e-postası bilinen ticket'ta "Müşteriye e-posta ile de gönder" kutusu çıkar. Panelden elle açılan ticket'ta müşteri e-postası olmadığı için çıkmaz.

## Güvenlik
**Uygulamanın içinde (`backend/shield.py` ve `main.py`):**
- IP başına dakikada istek sınırı (`SHIELD_RPM`), 10 dakikada 40 başarısız giriş / kod denemesinden sonra IP'ye 15 dakika yasak, JSON için 1 MB, dosya yükleme için 16 MB gövde sınırı.
- Oturum çerezleri ve müşteri oturumları veritabanında özet (hash) olarak tutulur; çerez `HttpOnly` ve `SameSite=Strict` (başka sitelerden gelen istekler giriş çerezini taşımaz).
- CSP, `nosniff`, HTTPS'te HSTS; `/docs` ve `/openapi.json` kapalı.
- Şifre en az 8 karakter; kullanıcı adı yalnızca Latin / Türkçe harf, rakam, `. _ -` (kiril benzeri harfle taklit edilemez); var olmayan kullanıcıya girişte de aynı süre harcanır.
- Her rota otomatik testle sınıflandırılır: oturumsuz erişen ya da temsilcinin açabildiği yönetici rotası olursa test kırılır.

**Sunucu güvenlik duvarı (senin yapman gereken; uygulama bunu kuramaz):**
```sh
ufw default deny incoming && ufw allow 22/tcp && ufw allow 80/tcp && ufw allow 443/tcp && ufw enable
```
- Uygulama portunu (8000) dışarı açma; yalnızca `127.0.0.1`'e bağla ve Caddy / Cloudflare üzerinden eriş. `PROXY_HOPS`'u proxy sayısına göre ayarla; yanlışsa IP sınırı ve yasak herkese ortak olur.
- SSH için anahtarla giriş, şifreyle girişi kapat; `fail2ban` ekle; işletim sistemi güncellemelerini otomatik aç.
- Güvenlik duvarı bellekte çalışır, yeniden başlatınca sayaçlar sıfırlanır; tek süreç içindir.

## Bu sürümün sınırları (büyük kurumsal kullanım için)
- **Veritabanı:** varsayılan SQLite (tek sunucu, küçük-orta trafik). Daha fazlası için `DATABASE_URL` ile PostgreSQL (aşağıda). Uygulama içi güvenlik duvarının sayaçları süreç başına tutulur: birden çok süreç/sunucu çalıştırırsan IP başına sınır süreç sayısı kadar gevşer (giriş ve mesaj sınırları ise veritabanında, ortaktır).
- **Giriş:** kullanıcı adı + şifre, isteğe bağlı iki adımlı doğrulama (Hesabım sekmesi; Google / Microsoft Authenticator ve Authy uyumlu, tek kullanımlık 8 kurtarma kodu, kayıp telefonda yönetici sıfırlar; QR kod yok, kurulum anahtarı elle girilir). Zorunlu kılma ayarı yok. TOTP sırrı veritabanında düz saklanır: veritabanı dosyasını koru. SSO (Google/Microsoft) yok. Şifreyi kullanıcı Hesabım'dan değiştirir, yönetici ekip üyesinin şifresini sıfırlar; "Şifremi unuttum" için hesaba e-posta eklenir (Hesabım) ve sunucuda hem `SMTP_*` hem `PUBLIC_URL` tanımlı olmalı; link 30 dakika geçerli, tek kullanımlıdır, 2FA açıksa kod da sorulur, sıfırlanınca tüm oturumlar kapanır. `PUBLIC_URL` zorunludur çünkü link adresi sahte Host başlığından üretilmez. SMTP kapalıysa yönetici şifreyi Yönetim > Ekip'ten sıfırlar (işletme sahibinin kendi şifresi için SMTP gerekir).
- **Müşteri girişi:** SMTP tanımlıysa e-postaya gelen 6 haneli kodla giriş açılır (`SMTP_*` değişkenleri, `.env.example`). `OTP_ONLY=1` ile sipariş no + e-posta girişi tamamen kapatılır; kapatmazsan sipariş numarası tahmin edilebilen mağazalarda zayıf kalır. Gerçek bir SMTP sunucusuyla henüz denenmedi, yalnızca sahte sunucuyla.
- Kesintisiz çalışma (SLA), yedekleme otomasyonu, izleme ve resmî güvenlik denetimi bu yazılımın dışındadır; sunucu ve süreç tarafında sen kurmalısın.

## Seçenek A: kendi sunucun (VPS)
```sh
git clone <repo> && cd ticket-bot      # ya da zip'i çıkar
cp .env.example .env                    # GROQ_API_KEY ve INVITE_CODE'u doldur
docker build -t vetri-desk .
docker run -d --name vetri --restart unless-stopped -p 127.0.0.1:8000:8000 \
  -v vetri-data:/data --env-file .env vetri-desk
```
HTTPS için önüne Caddy koy (alan adın sunucuya yönlendirilmiş olmalı). `/etc/caddy/Caddyfile`:
```
destek.alanadin.com {
    reverse_proxy 127.0.0.1:8000
}
```
Caddy sertifikayı kendisi alır. Sonra mağaza sitene balonu ekle: panelde **Siparişler → Mağaza entegrasyonu** kutusundaki `<script>` satırı.

## Seçenek B: platform (Fly.io, Railway, Render vb.)
- `Dockerfile`'ı kullanmasını söyle, `GROQ_API_KEY` ve `INVITE_CODE`'u ortam değişkeni olarak gir.
- Kalıcı diski **`/data`** yoluna bağla.
- Platformun verdiği `https://...` adresi her şey için yeterli; ayrıca HTTPS kurman gerekmez.
- Fiyat ve ücretsiz katman koşulları sık değişir; seçmeden önce platformun güncel sayfasına bak.

## PostgreSQL (isteğe bağlı)
`DATABASE_URL=postgresql://kullanici:sifre@sunucu:5432/vetri` tanımlarsan uygulama SQLite yerine PostgreSQL kullanır (tablolar ilk açılışta oluşur; veritabanını UTF8 kodlamasıyla oluştur). Havuz boyutu: `DB_POOL` (varsayılan 10). Dosya yolu (`DB_PATH`) o zaman kullanılmaz.

Mevcut SQLite verisini taşımak için (hedef veritabanı boş olmalı):
```sh
DATABASE_URL=postgresql://... python -m backend.sqlite_to_postgres data.db
```
Docker ile birlikte PostgreSQL başlatan örnek: `docker-compose.yml` (`docker compose up -d`; önce içindeki şifreyi değiştir; bu dosya yazarın ortamında denenemedi, uygulama PostgreSQL 16'ya karşı test edildi). Yedek: `pg_dump`. Testi PostgreSQL ile çalıştırmak: `DATABASE_URL=... pytest backend`.

## Yedek (SQLite)
Günde bir kez (sunucuda cron ile):
```sh
docker exec vetri python -c "import sqlite3; s=sqlite3.connect('/data/data.db'); d=sqlite3.connect('/data/yedek.db'); s.backup(d)"
docker cp vetri:/data/yedek.db ./yedek-$(date +%F).db
```

## Güncelleme
Yeni zip'i çıkar, `docker build -t vetri-desk .`, ardından `docker rm -f vetri` ve yukarıdaki `docker run` komutunu tekrarla. Veri `vetri-data` diskinde kalır.

## Sağlık kontrolü
`GET /api/health` → `{"ok": true}`
