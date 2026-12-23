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

## Kurumsal giriş (Google / Microsoft / Okta / Keycloak) ve 2FA zorunluluğu
`.env` içine (hepsi gerekli): `OIDC_ISSUER`, `OIDC_CLIENT_ID`, `OIDC_CLIENT_SECRET`, `PUBLIC_URL`; isteğe bağlı `OIDC_NAME` (düğme adı, varsayılan "Kurumsal giriş").
- Kimlik sağlayıcıda yönlendirme adresi olarak `PUBLIC_URL/api/sso/callback` tanımla. Google: `OIDC_ISSUER=https://accounts.google.com`. Microsoft Entra: `https://login.microsoftonline.com/<kiracı-id>/v2.0` (`common` değil, kiracıya özel olmalı).
- Hesap **otomatik açılmaz** ve e-postayla eşleşmez: kullanıcı önce şifresiyle girer, Hesabım'dan "Hesabı bağla" der (şifre onayı ister). Sonra giriş ekranında tek tıkla girer. Şifre sıfırlama (unuttum ya da yönetici) bağlantıyı koparır.
- Kurumsal girişle açılan oturum 2FA'yı kimlik sağlayıcının doğrulamasıyla karşılar; yerel 2FA kodu istenmez. Kimlik sağlayıcıda MFA'yı sen zorunlu kılmalısın.
- id_token'ın imzası ayrıca doğrulanmaz: token doğrudan kimlik sağlayıcının token uç noktasından TLS ile alınır (OIDC Core 3.1.3.7). Authorization code + PKCE, state ve nonce kullanılır.
- **2FA zorunluluğu** (Yönetim > SLA ve otomatik atama): açılınca 2FA'sı olmayan ekip üyeleri yalnızca Hesabım'ı görür ve kurulum yapana kadar başka ekran açamaz. Yönetici önce kendi hesabında 2FA'yı açmalıdır (kendini kilitlemesin). API anahtarları ve müşteri ekranları etkilenmez.

## E-postadan ticket (IMAP)
`.env`: `IMAP_HOST`, `IMAP_USER`, `IMAP_PASS` (isteğe bağlı: `IMAP_PORT` 993, `IMAP_SSL=0` düz IMAP, `IMAP_FOLDER` INBOX, `IMAP_EVERY` saniye, varsayılan 60). E-postalar tek bir işletmeye gider: sunucuda tek işletme varsa o, birden çoksa `INBOX_ORG=<işletme kullanıcı adı>` şart.
- Her okunmamış e-posta ticket olur (konu + gövde; HTML temizlenir, `>` ile alıntılanan eski yazışma atılır) ve okundu işaretlenir. Aynı Message-ID iki kez işlenmez.
- Otomatik cevaplar, bültenler, `noreply`/`mailer-daemon` ve kendi adresinden gelenler atlanır (cevap döngüsü olmasın).
- Panelden "e-posta ile gönder" denen cevapların konusunda `[#123]` etiketi olur. Müşteri buna cevap yazarsa e-posta yeni ticket açmaz, mevcut ticket'a eklenir ve ticket yeniden açılır (gönderen ticket'taki adresle aynı olmalı).
- Gönderen başlığı sahte olabileceği için bu ticket'larda müşterinin siparişleri analize **katılmaz**; aksiyon (iade/kupon) önerilmez.
- Okuma işlemi arka plan iş parçacığında çalışır; birden çok süreç çalıştırırsan tekrarı veritabanı önler.

## Hazır cevaplar, filtre, CSV rapor
Yönetim'de hazır cevaplar tanımlanır, temsilci ticket cevabına tek tıkla ekler. Ticket listesinde durum/aciliyet/kategori/"bana atananlar" filtresi vardır. Dashboard'dan son 30 günün CSV raporu inen dosya Excel için `;` ayraçlı ve UTF-8'dir; müşteri metninden gelen hücreler formül olarak çalışmasın diye `'` ile başlatılır.

## SLA aşımı uyarısı
Süresi dolan **açık** ticket için sistem dakikada bir kontrol eder ve her ticket için **bir kez**: `ticket.overdue` webhook'u gönderir, e-posta adresi olan tüm yöneticilere (SMTP tanımlıysa) özet e-posta yollar ve denetim kaydına yazar. Ticket yeniden açılır ya da SLA süresi değiştirilirse bildirim yeniden kurulur. Kapatmak için `SLA_WATCH=0`. Birden çok uygulama süreci çalıştırırsan da aynı ticket için tek bildirim gider (veritabanında atomik işaretlenir).

## Ticket birleştirme ve müşteri geçmişi
Ticket detayında "Müşterinin diğer talepleri" aynı e-postadan gelen önceki talepleri listeler. "Birleştir" ile açık bir ticket başka bir açık ticket'a katılır (farklı e-postalı iki müşterinin ticket'ları birleştirilemez): mesajı, yazışması, dosyaları ve iç notları hedefe taşınır, kaynak "#N ile birleştirildi" notuyla kapanır (denetim kaydı: `ticket.merge`). Birleştirilen ticket puanlanamaz ve çözüm istatistiğine ayrıca sayılmaz.

## Ticket yazışması
Ekibin cevabı ve müşterinin sonraki mesajları ticket'ta "Yazışma" altında sıralanır. Cevaplanan (kapatılmamış) talepte müşteri sohbette "destek ekibine yanıt yaz" düğmesini kullanır; e-postadan gelen ticket'ta `[#numara]` konulu yanıt yeterlidir. Ticket yeniden **Açık** olur, SLA süresi yeniden başlar ve listede "Yeni yanıt" görünür. Kapatılan talebe sohbetten yanıt yazılamaz (e-posta yanıtı yeniden açar). `/api/v1/tickets/{id}` yazışmayı `thread` alanında verir.

## Dosya ekleri
Müşteri sohbette 📎 ile, e-postada ek olarak PNG, JPG, WEBP ya da PDF gönderir (en çok 5 MB; sohbet başına 10, e-posta başına 5). Tür, dosyanın içeriğinden denetlenir; dosyaları yalnızca ekip indirebilir. Dosyalar veritabanında tutulur: yedeğe girer ama yedekleri büyütür. İşletme başına toplam alan `FILES_MAX_MB` (500); ticket'a dönüşmemiş sohbetlerin dosyaları 24 saat sonra silinir ve en çok 50 MB yer tutar. Virüs taraması yapılmaz: indirilen dosyayı açmadan önce bilgisayarındaki antivirüse güven.

## Performans raporu
Dashboard'da yöneticilere: son 7/14/30 günde açılan ticket'ların SLA uyumu (ilk cevap süresine göre; süresi geçmiş cevapsızlar "uyulmadı" sayılır), ortalama ilk cevap süresi, günlük açılan/cevaplanan grafiği ve kişi bazında döküm. Birleştirilenler sayılmaz.

## Yardım merkezi
Yönetim'de yazdığın makaleler (en çok 100) müşteri ekranında "Sık sorulan sorular" altında **herkese açık** görünür ve sohbet asistanı cevaplarını bunlara da dayandırır. İç bilgi yazma.

## Büyük veri: sayfalama ve arama
Ticket listesi 100'er yüklenir ("Daha fazla göster", en çok 500); filtre ve arama sunucuda yapılır (büyük/küçük harf ve I/İ/ı farkı gözetilmez). `GET /api/tickets` parametreleri: `status, urgency, category, mine, q, email, tag, limit`; toplam eşleşme `X-Total-Count` başlığındadır. 20.000 ticket'lık deneme verisinde (SQLite, yazarın ortamı) liste 924 ms / 20 MB'tan 21 ms / 106 KB'a, istatistik 191 ms'den 26 ms'ye indi.

## Ekip bildirimleri
- **E-posta** (`SMTP_*` gerekir): sana ticket atanınca (elle ya da otomatik) ve müşteri yeniden yazınca. Atanmamış ticket'ta yanıt bildirimi yöneticilere gider. Aynı ticket için yanıt bildirimi 10 dakikada birdir. Herkes Hesabım'dan kapatabilir.
- **Tarayıcı:** Hesabım'dan cihaz bazında açılır; yalnızca panel açıkken (arka plan sekmesi dahil) çalışır. Panel kapalıyken bildirim (Web Push) yoktur.

## Otomatik kapatma ve etiketler
Yönetim > SLA: yanıtlanan ticket kaç gün sonra kapansın (0 = kapalı, en çok 90). Kapanınca `ticket.closed` webhook'u gider. `SLA_WATCH=0` bu işi de durdurur. Ticket'lara en çok 10 etiket eklenir; listede etikete göre filtrelenir, CSV raporunda ayrı sütundur.

## Mobil uygulama (PWA) ve tema
Panel ve müşteri ekranı telefonda "Ana ekrana ekle / Uygulamayı yükle" ile uygulama gibi açılır (HTTPS gerekir; `localhost` hariç). Service worker yalnızca derlenmiş statik dosyaları önbelleğe alır, `/api/` hiçbir zaman önbelleğe alınmaz: çevrimdışıyken panel açılır ama veri gelmez. Başlıktaki ☀/☾ düğmesi açık/koyu temayı değiştirir; varsayılan cihazın ayarıdır, seçim tarayıcıda saklanır.

## API anahtarları ve webhook
- **Anahtarlar** (Yönetim): ad + yetki (okuma / yazma). Anahtar yalnızca oluşturulurken görünür, sunucuda hash'i saklanır. Kullanım: `Authorization: Bearer vk_...`
  - `GET /api/v1/tickets?status=acik&limit=50`, `GET /api/v1/tickets/{id}`, `POST /api/v1/tickets` (`{"message": "...", "email": "isteğe bağlı"}`, 201 döner; yapay zekâ analizi arka planda biter, kısa süre sonra GET ile okunur).
  - Eski "mağaza" anahtarı (`/api/v1/orders`) çalışmaya devam eder ve yazma yetkilidir. Hatalı anahtar denemeleri IP başına 10 dakikada 30 ile sınırlıdır.
- **Webhook** (Yönetim): `ticket.created`, `ticket.resolved`, `ticket.closed`, `ticket.overdue` olaylarında adresine JSON gider (`text` alanı Slack uyumludur). Başlıklar: `X-Vetri-Event`, `X-Vetri-Timestamp`, `X-Vetri-Signature: sha256=<HMAC-SHA256(gizli anahtar, zaman damgası + "." + gövde)>`. Doğrularken zaman damgasının yeniliğini de kontrol et. 3 deneme (1 ve 5 sn arayla), art arda 20 başarısızlıkta durdurulur ("Dene" düğmesi tekrar açar).
  - **SSRF koruması:** yalnızca `https` ve genel internet IP'leri; adres her gönderimde çözülür, bağlantı doğrulanan IP'ye kurulur, sertifika alan adına göre doğrulanır, yönlendirme izlenmez. Yerel ağdaki bir sisteme göndermek gerekiyorsa (geliştirme) `WEBHOOK_ALLOW_PRIVATE=1`.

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
- **Giriş:** kullanıcı adı + şifre, isteğe bağlı iki adımlı doğrulama (Hesabım sekmesi; Google / Microsoft Authenticator ve Authy uyumlu, tek kullanımlık 8 kurtarma kodu, kayıp telefonda yönetici sıfırlar; QR kod yok, kurulum anahtarı elle girilir). 2FA zorunluluğu Yönetim'den açılır. TOTP sırrı veritabanında düz saklanır: veritabanı dosyasını koru. Kurumsal giriş (OIDC) yukarıda anlatılan şekilde isteğe bağlıdır. Şifreyi kullanıcı Hesabım'dan değiştirir, yönetici ekip üyesinin şifresini sıfırlar; "Şifremi unuttum" için hesaba e-posta eklenir (Hesabım) ve sunucuda hem `SMTP_*` hem `PUBLIC_URL` tanımlı olmalı; link 30 dakika geçerli, tek kullanımlıdır, 2FA açıksa kod da sorulur, sıfırlanınca tüm oturumlar kapanır. `PUBLIC_URL` zorunludur çünkü link adresi sahte Host başlığından üretilmez. SMTP kapalıysa yönetici şifreyi Yönetim > Ekip'ten sıfırlar (işletme sahibinin kendi şifresi için SMTP gerekir).
- **Müşteri girişi:** SMTP tanımlıysa e-postaya gelen 6 haneli kodla giriş açılır (`SMTP_*` değişkenleri, `.env.example`). `OTP_ONLY=1` ile sipariş no + e-posta girişi tamamen kapatılır; kapatmazsan sipariş numarası tahmin edilebilen mağazalarda zayıf kalır. Gerçek bir SMTP sunucusuyla henüz denenmedi, yalnızca sahte sunucuyla.
- Kesintisiz çalışma garantisi (uptime), izleme ve resmî güvenlik denetimi bu yazılımın dışındadır; sunucu ve süreç tarafında sen kurmalısın.

## Önerilen: hazır sunucu paketi (`deploy/`)
Caddy (otomatik HTTPS) + PostgreSQL + günlük yedek tek komutla kalkar. Uygulama portu dışarı açılmaz, yalnızca Caddy 80/443'ü dinler.
1. Alan adının A kaydını sunucunun IP'sine yönlendir; sunucuda Docker ve Compose kur; 80 ve 443 portları açık olsun.
2. `git clone https://github.com/Vetrasky/vetri-desk && cd vetri-desk`
3. `cp .env.example .env` → `GROQ_API_KEY`, `INVITE_CODE`, istersen `SMTP_*` doldur. (`DATABASE_URL`, `PUBLIC_URL`, `PROXY_HOPS` paket tarafından verilir; `.env`'e yazma.)
4. `cd deploy && cp .env.example .env` → `DOMAIN` ve `POSTGRES_PASSWORD` (örn. `openssl rand -hex 24`) doldur.
5. `docker compose -f docker-compose.prod.yml up -d --build` → `https://alan.adin` açılır, ilk kayıt yöneticidir.
- **Yedek:** `backup` servisi `deploy/backups/` altına günde bir `vetri-*.sql.gz` yazar, `KEEP_DAYS` (14) günden eskiyi siler. Yedekleri başka bir makineye de kopyala (aynı disk bozulursa ikisi birden gider): ör. `rsync -a deploy/backups/ kullanici@baska-makine:yedekler/`.
- **Elle yedek:** `docker compose -f docker-compose.prod.yml exec backup bash /backup.sh`
- **Geri yükleme:** `docker compose -f docker-compose.prod.yml stop app`, sonra `docker compose -f docker-compose.prod.yml exec -e RESTORE_YES=1 backup bash /restore.sh /backups/vetri-XXXX.sql.gz`, sonra `... start app`. Mevcut veri silinir; onay değişkeni olmadan betik çalışmaz, bozuk arşivde veriye dokunmadan durur.
- **Güncelleme:** `git pull && docker compose -f docker-compose.prod.yml up -d --build` (veri ve sertifikalar volume'larda kalır).
- **Test durumu:** yedek/geri yükleme betikleri gerçek PostgreSQL 16'ya karşı denendi (yedek, onaysız geri yüklemenin reddi, bozuk arşivde durma, başarısız yedekte artık dosya kalmaması, eski yedeğin silinmesi). `docker-compose.prod.yml` ve Caddy yapılandırması yazarın ortamında çalıştırılamadı (Docker yok): ilk kurulumda `docker compose ... logs caddy app` ile kontrol et.

## Seçenek A: elle Docker (tek konteyner, SQLite)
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
