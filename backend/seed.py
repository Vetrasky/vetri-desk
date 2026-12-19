"""Demo için örnek kural belgesi ve ticket'lar (LLM çağırmaz)."""
import json
import time

from . import db

RULES = """# TeknoSepet Destek Kuralları

Madde 1 - İade: Ürünler teslimden itibaren 14 gün içinde iade edilebilir. Ücret, ürün depoya ulaştıktan sonra 5 iş günü içinde ödenir.

Madde 2 - Kargo: Siparişler 2 iş günü içinde kargoya verilir. 7 günü aşan gecikmede müşteriye 100 TL hediye çeki tanımlanır.

Madde 3 - Çift çekim: Aynı sipariş için iki kez ödeme alındıysa fazla tutar 3 iş günü içinde karta iade edilir.

Madde 4 - Hesap güvenliği: Yetkisiz erişim şüphesinde hesap hemen dondurulur. Müşteriden asla şifre istenmez."""

ORDERS = [  # no, müşteri, e-posta, ürün, durum, tutar
    ("TS-1001", "Ayşe Yılmaz", "ayse@ornek.com", "Bluetooth kulaklık", "teslim edildi", 1450),
    ("TS-1002", "Mehmet Kaya", "mehmet@ornek.com", "Mekanik klavye", "10 gündür kargoda", 2300),
    ("TS-1003", "Zeynep Demir", "zeynep@ornek.com", "Kablosuz mouse", "teslim edildi", 650),
    ("TS-1004", "Can Aydın", "can@ornek.com", "Monitör", "hazırlanıyor", 7800),
]

# (başlık, mesaj, kategori, aciliyet, duygu, konu, saat önce, taslak)
TICKETS = [
    ("Ödeme iki kez çekildi", "Kartımdan 2 kere 1450 TL çekilmiş, hemen iade istiyorum!", "odeme", "kritik", "ofkeli", "çift ödeme", 2, "Yaşadığınız için üzgünüz. Fazla çekilen tutar 3 iş günü içinde kartınıza iade edilecektir."),
    ("Çift çekim var", "Ekstremde aynı sipariş iki kez görünüyor.", "odeme", "yuksek", "uzgun", "çift ödeme", 1, "Fazla çekilen tutar 3 iş günü içinde kartınıza iade edilecektir."),
    ("Aynı ücret tekrar alınmış", "Sipariş verirken sayfa dondu, iki kere ödemişim.", "odeme", "yuksek", "uzgun", "çift ödeme", 0.5, "Fazla çekilen tutar 3 iş günü içinde kartınıza iade edilecektir."),
    ("Hesabıma başkası girmiş", "Bilmediğim bir adrese sipariş verilmiş hesabımdan.", "hesap", "kritik", "ofkeli", "yetkisiz erişim", 0.3, "Hesabınızı güvenlik için hemen donduruyoruz. Sizden hiçbir şekilde şifre istemeyeceğiz."),
    ("Kargom 10 gündür yok", "10 gün oldu kulaklığım hâlâ gelmedi.", "kargo", "orta", "uzgun", "kargo gecikmesi", 6, "Gecikme için özür dileriz. Hesabınıza 100 TL hediye çeki tanımlanacaktır."),
    ("Uygulama açılmıyor", "Güncellemeden sonra uygulama açılışta kapanıyor.", "teknik", "orta", "notr", "uygulama çökmesi", 30, "Bildiriminiz için teşekkürler, konu teknik ekibimizce incelenecek."),
    ("İade nasıl yapılır", "Aldığım mouse bana küçük geldi, iade edebilir miyim?", "iade", "dusuk", "notr", "iade süreci", 12, "Teslimden itibaren 14 gün içinde iade edebilirsiniz."),
    ("Teşekkürler", "Destek ekibiniz çok hızlıydı, teşekkür ederim.", "diger", "dusuk", "memnun", "teşekkür", 20, "Güzel sözleriniz için biz teşekkür ederiz."),
]


def load(uid, sla):
    db.run("INSERT INTO docs(user_id,name,content) VALUES(?,?,?)", uid, "ornek-kurallar.md", RULES)
    now = time.time()
    for title, msg, cat, urg, sent, topic, ago, draft in TICKETS:
        human = cat in ("teknik", "diger")
        src = [] if human else [{"doc": "ornek-kurallar.md", "text": RULES}]
        created = now - ago * 3600
        db.run("""INSERT INTO tickets(user_id,message,title,summary,category,urgency,sentiment,topic,draft,
                  confidence,needs_human,sources,created,due) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
               uid, msg, title, msg, cat, urg, sent, topic, draft, 40 if human else 90, int(human),
               json.dumps(src, ensure_ascii=False), created, created + sla[urg] * 3600)
