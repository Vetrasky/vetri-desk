# V.E.T.R.I. Desk: Ticket Yönetim Botu

Destek mesajlarını önem sırasına koyar, işletme kurallarına bakarak cevap taslağı yazar.

## Çalıştırma
1. [Python 3.10+](https://python.org) kur, [Groq anahtarı](https://console.groq.com/keys) al.
2. Windows: `baslat.bat` çift tıkla. Mac/Linux: `.env.example` dosyasını `.env` yap, anahtarı yaz, `./baslat.sh`.
3. http://127.0.0.1:8000 → Kayıt ol → "Örnek veriyle dene".
4. Başka cihazdan erişim için: `internete-ac.bat` (ayrıntı `DEPLOY.md`).

## Nasıl çalışır
**Müşteri tarafı** (panelden "Müşteri linkini kopyala" ya da sitene `widget.js` balonu):
1. Müşteri V.E.T.R.I. ile sohbet eder. Bot yalnızca Kurallar'daki belgelere ve (giriş yaptıysa) müşterinin kendi siparişlerine dayanarak cevaplar. Kaynağı olmayan cevap müşteriye gösterilmez.
2. Bot bilmiyorsa, müşteri insan isterse ya da konu şikâyet / para / güvenlikse sohbet otomatik **ticket'a** döner.
3. Müşteri sipariş numarası + e-postasıyla giriş yapabilir; böylece bot sipariş durumunu söyler, ticket'ta müşteri "Doğrulanmış" görünür.

**Destek ekibi tarafı:**
- Ticket'lar aciliyete ve SLA'ya göre sıralanır; sohbet geçmişi, müşteri ve sipariş yanındadır.
- Cevap taslağı hazırdır (kaynaklı, güven skorlu); onaylayınca cevap müşterinin sohbetinde görünür.
- Sipariş varsa iade / hediye çeki önerilir; yalnızca sen onaylayınca uygulama veritabanındaki siparişe işlenir (gerçek ödeme yapmaz).
- Siparişler mağaza sisteminden **API** ile (`/api/v1/orders`) ya da **CSV** ile gelir (Siparişler → Mağaza entegrasyonu).
- Aynı konuda 24 saatte 3+ açık ticket: toplu sorun alarmı. Kritik ticket gelince ses + maskot uyarısı.
- **Ekip:** yönetici ve temsilci rolleri, ticket atama, ekibe özel iç not, şifre değiştirme / sıfırlama, iki adımlı doğrulama (TOTP), denetim kaydı, müşteri verisini indirme / silme (KVKK).
- **Giriş ve ayarlar:** şifremi unuttum e-postası, Google/Microsoft ile kurumsal giriş (OIDC), 2FA zorunluluğu, SLA süreleri ve kategoriye göre otomatik atama.
- **Kanallar ve entegrasyon:** destek e-postasından ticket (IMAP), cevabı müşteriye e-postayla gönderme, hazır cevaplar, ticket filtreleri, CSV rapor, API anahtarları + `/api/v1/tickets`, imzalı webhook (Slack/Zapier).
- Ticket durumları: Açık → Yanıtlandı → Kapatıldı. SLA aşımında yöneticiye e-posta + webhook, aynı müşterinin talepleri ve ticket birleştirme.
- Telefonda uygulama gibi kurulur (PWA), açık/koyu tema.
- Müşteri–ekip yazışması, fotoğraf/PDF eki, performans raporu, yardım merkezi.
- Sayfalı ve sunucuda aranan ticket listesi, ekip bildirimleri, otomatik kapatma, etiketler.
- **Müşteri:** e-posta koduyla giriş (SMTP varsa), çözülen talebe 1-5 puan; Dashboard'da memnuniyet ortalaması.
- Müşteri, sipariş no + e-postasıyla başka cihazdan girince önceki taleplerini "Taleplerim" listesinde görür.
- Dashboard, haftalık rapor, 100 mesajlık doğruluk testi, sesle / ekran görüntüsüyle ticket, V.E.T.R.I. asistanı.

**Güvenlik:** giriş denemeleri sınırlı, davet kodu (`INVITE_CODE`), HTTPS'te güvenli çerez, herkes yalnızca kendi verisini görür, müşteri yalnızca kendi siparişlerini görür.

## Kod haritası (bu sırayla oku)
| Dosya | Ne yapar |
|---|---|
| `backend/sso.py` | Kurumsal giriş (OIDC, PKCE) |
| `backend/inbox.py` | IMAP gelen kutusu → ticket |
| `backend/files.py` | Dosya ekleri: tür denetimi ve kotalar |
| `backend/notify.py` | Atama ve müşteri yanıtı e-postaları |
| `backend/sla.py` | SLA aşımı izleyicisi (e-posta + webhook) |
| `backend/webhooks.py` | İmzalı, SSRF korumalı giden webhook |
| `backend/publicapi.py` | API anahtarları, `/api/v1/tickets`, webhook yönetimi |
| `backend/db.py` | Veritabanı: tablolar, SQLite / PostgreSQL (`DATABASE_URL`) ortak katmanı |
| `backend/sqlite_to_postgres.py` | Eski SQLite verisini PostgreSQL'e kopyalar |
| `backend/core.py` | Ticket analizi, sipariş kaydı (panel ve sohbet ortak) |
| `backend/customer.py` | Müşteri girişi, sohbet botu, mağaza API'si |
| `backend/guard.py` | Giriş / mesaj hız sınırı |
| `backend/shield.py` | Uygulama içi güvenlik duvarı: istek sınırı, otomatik yasak, gövde boyutu |
| `backend/mail.py` | E-posta (SMTP) gönderimi |
| `backend/twofa.py` | İki adımlı doğrulama (TOTP) |
| `backend/rag.py` | Belgeyi parçalar, mesaja en yakın parçaları bulur |
| `backend/ai.py` | Promptlar ve Groq çağrıları |
| `backend/main.py` | API uçları, giriş sistemi |
| `backend/seed.py` | Örnek veri |
| `backend/evalset.py` | 100 etiketli test mesajı |
| `backend/test_app.py` | Testler |
| `frontend/src/App.jsx` | Ana arayüz |
| `frontend/src/Portal.jsx` | Müşteri sohbet sayfası |
| `frontend/src/TicketChat.jsx`, `Integration.jsx` | Panelde müşteri / sohbet geçmişi, mağaza entegrasyonu |
| `frontend/public/widget.js` | Mağaza sitesine eklenen sohbet balonu |
| `frontend/src/Admin.jsx`, `Triage.jsx`, `Account.jsx` | Yönetim sekmesi; atama + iç not; Hesabım (şifre) |
| `frontend/public/demo-magaza.html` | Balonu denemek için örnek mağaza sayfası |
| `frontend/src/Extras.jsx` | Siparişler, aksiyon, doğruluk testi, bildirim |

## Yayına alma
`DEPLOY.md` ve `deploy/`: tek komutla HTTPS (Caddy) + PostgreSQL + günlük yedek, geri yükleme.

## Geliştirme
- Test: `pip install pytest` → `python -m pytest backend`
- Arayüzü değiştirirsen: `cd frontend` → `npm install` → `npm run build`
- Modeller `.env` ile değişir: `GROQ_MODEL`, `GROQ_VISION_MODEL`, `GROQ_WHISPER_MODEL`
