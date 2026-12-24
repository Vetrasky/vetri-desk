"""Panelin ve müşteri sohbetinin ortak kullandığı ticket ve sipariş mantığı."""
import hashlib
import json
import re
import secrets
import time

from fastapi import HTTPException
from pydantic import BaseModel, Field, field_validator

from . import ai, db, notify, rag, webhooks

URG_TR = {"kritik": "Kritik", "yuksek": "Yüksek", "orta": "Orta", "dusuk": "Düşük"}
SLA_HOURS = {"kritik": 1, "yuksek": 4, "orta": 24, "dusuk": 72}  # varsayılan; işletme Ayarlar'dan değiştirebilir
VOUCHER_MAX = 500
EMAIL = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"
EMAIL_OPT = r"^(?:|[^@\s<>]+@[^@\s<>]+\.[^@\s<>]+)$"


NO_ALPHABET = "ABCDEFGHJKMNPQRSTVWXYZ23456789"  # 0/O, 1/I/L karışmasın


def new_no():
    return "VT-" + "".join(secrets.choice(NO_ALPHABET) for _ in range(8))


class OrderIn(BaseModel):
    no: str = Field("", max_length=40, validate_default=True)  # boşsa rastgele üretilir
    customer: str = Field(min_length=1, max_length=100)
    email: str = Field(max_length=200, pattern=EMAIL)
    product: str = Field(min_length=1, max_length=200)
    status: str = Field(min_length=1, max_length=60)
    amount: int = Field(gt=0, le=10_000_000)

    @field_validator("no", "email", mode="before")
    @classmethod
    def _strip(cls, v):
        return v.strip() if isinstance(v, str) else v

    @field_validator("no")
    @classmethod
    def _no(cls, v):
        if not v:
            return new_no()
        if len(v) < 2:
            raise ValueError("Sipariş no en az 2 karakter olmalı.")
        return v

    @field_validator("email")
    @classmethod
    def _lower(cls, v):
        return v.lower()


def upsert_order(uid, o):
    """Var olan siparişin iade/çek kayıtlarına dokunmadan bilgilerini günceller."""
    db.run("""INSERT INTO orders(user_id,no,customer,email,product,status,amount) VALUES(?,?,?,?,?,?,?)
              ON CONFLICT(user_id,no) DO UPDATE SET customer=excluded.customer, email=excluded.email,
              product=excluded.product, status=excluded.status, amount=excluded.amount""",
           uid, o.no, o.customer, o.email, o.product, o.status, o.amount)


def digest(token):
    """Oturum jetonları veritabanında düz değil özet olarak tutulur; veritabanı sızsa da çerezler çalınamaz."""
    return hashlib.sha256((token or "").encode()).hexdigest()


def audit(org, actor, action, detail=""):
    db.run("INSERT INTO audit(org,actor,action,detail,ts) VALUES(?,?,?,?,?)", org, actor, action, detail[:300], time.time())


def say(chat_id, role, text):
    db.run("INSERT INTO chat_msgs(chat_id,role,text,created) VALUES(?,?,?,?)", chat_id, role, text, time.time())


def chat_msgs(chat_id):
    return db.query("SELECT role, text, created FROM chat_msgs WHERE chat_id=? ORDER BY id", chat_id)


def add_message(uid, tid, sender, text, author="", ts=None):
    db.run("INSERT INTO messages(user_id,ticket_id,sender,author,text,ts) VALUES(?,?,?,?,?,?)",
           uid, tid, sender, author, text[:8000], ts or time.time())


def claim_files(uid, chat_id, tid):
    """Ticket açılmadan (ya da yanıtlandıktan sonra) sohbete eklenmiş dosyaları ticket'a bağlar."""
    db.run("UPDATE files SET ticket_id=? WHERE user_id=? AND chat_id=? AND ticket_id IS NULL", tid, uid, chat_id)


def followup(uid, tid, text):
    """Müşterinin sonradan yazdığını yazışmaya ekler; yanıtlanmış ticket yeniden açılır (yeni SLA süresiyle).
    Ticket birleştirilmişse mesaj hedefe gider."""
    one = "SELECT id, status, urgency, merged_into, chat_id FROM tickets WHERE id=? AND user_id=?"
    t, seen = db.query(one, tid, uid)[0], set()
    while t["merged_into"] and t["id"] not in seen:
        seen.add(t["id"])
        target = db.query(one, t["merged_into"], uid)
        if not target:
            break
        t = target[0]
    if t["status"] != "acik":
        db.run("""UPDATE tickets SET status='acik', resolved=NULL, rating=NULL, reply=NULL, draft='', merged_into=NULL,
                  overdue_notified=NULL, due=? WHERE id=?""", time.time() + sla_hours(uid)[t["urgency"]] * 3600, t["id"])
    add_message(uid, t["id"], "customer", text)
    notify.customer_replied(uid, t["id"])
    if t["chat_id"]:
        claim_files(uid, t["chat_id"], t["id"])
    return t["id"]


def find_rules(uid, query):
    """BM25 bulamazsa (ör. 'param yatmadı' ↔ 'iade'), Groq'a eş anlamlı kelimeler yazdırıp tekrar arar."""
    pool = [c for d in db.query("SELECT * FROM docs WHERE user_id=?", uid) for c in rag.chunks(d["name"], d["content"])]
    pool += [c for a in db.query("SELECT title, body FROM articles WHERE user_id=?", uid)  # yardım makaleleri de dayanaktır
             for c in rag.chunks("Yardım: " + a["title"], a["title"] + "\n\n" + a["body"])]
    rules = rag.search(query, pool)
    if not rules and pool and len(query.strip()) >= 12:
        extra = ai.expand(query, [c["text"][:100] for c in pool])
        if extra:
            rules = rag.search(f"{query} {extra}", pool)
    return rules


def valid_action(raw, orders):
    """Modelin önerisi güvenilmezdir: tür, sipariş ve tutar burada doğrulanır."""
    if not isinstance(raw, dict):
        return None
    order = next((o for o in orders if o["no"] == raw.get("order")), None)
    kind, amount = raw.get("type"), raw.get("amount")
    if not order or not isinstance(kind, str) or type(amount) is not int or amount <= 0:
        return None
    limit = {"iade": order["amount"] - order["refunded"], "hediye_ceki": 0 if order["voucher"] else VOUCHER_MAX}.get(kind)
    if limit is None or amount > limit:
        return None
    return json.dumps({"type": kind, "order": order["no"], "amount": amount, "applied": False})


def analyze_ticket(message, uid, email="", from_customer=False):
    """email doluysa (doğrulanmış müşteri) onun siparişleri kullanılır. Değilse: panelden elle açılan ticket'ta mesajda geçen
    sipariş numaraları, müşteri sohbetinden gelen doğrulanmamış ticket'ta hiçbir sipariş (başkasının siparişine aksiyon önerilmesin)."""
    rules = find_rules(uid, message)
    if email:
        orders = db.query("SELECT * FROM orders WHERE user_id=? AND email=? ORDER BY id DESC LIMIT 8", uid, email)
    elif from_customer:
        orders = []
    else:
        orders = [o for o in db.query("SELECT * FROM orders WHERE user_id=?", uid)
                  if re.search(rf"(?<!\w){re.escape(o['no'])}(?!\w)", message, re.I)]
    topics = [r["topic"] for r in db.query("SELECT DISTINCT topic FROM tickets WHERE user_id=? AND status='acik' AND topic!='' LIMIT 30", uid)]
    past = db.query("SELECT message, reply FROM tickets WHERE user_id=? AND reply IS NOT NULL ORDER BY resolved DESC LIMIT 200", uid)
    a = ai.analyze(message, rules, topics, rag.search(message, past, k=2, key=lambda x: x["message"]), orders)
    sources = [rules[i - 1] for i in dict.fromkeys(a.sources) if 1 <= i <= len(rules)]
    return {"title": a.title, "summary": a.summary, "category": a.category, "urgency": a.urgency,
            "sentiment": a.sentiment, "topic": a.topic.strip(), "draft": a.draft, "confidence": a.confidence,
            "needs_human": int(a.confidence < 60 or not sources), "missing": json.dumps([m.strip()[:80] for m in a.eksik_bilgi[:5] if m.strip()], ensure_ascii=False), "sources": json.dumps(sources, ensure_ascii=False),
            "action": valid_action(a.action, orders)}


def settings(uid):
    """İşletme ayarları: SLA süreleri (saat), kategori → temsilci yönlendirmesi, dengeli dağıtım."""
    rows = db.query("SELECT data FROM settings WHERE user_id=?", uid)
    saved = json.loads(rows[0]["data"]) if rows else {}
    return {"sla": {**SLA_HOURS, **saved.get("sla", {})}, "routes": saved.get("routes", {}), "balance": bool(saved.get("balance")),
            "require_2fa": bool(saved.get("require_2fa")), "autoclose_days": int(saved.get("autoclose_days", 0))}


def sla_hours(uid):
    return settings(uid)["sla"]


def route(uid, tid, category):
    """Atanmamış ticket'ı kategoriye tanımlı kişiye, yoksa (dengeli açıksa) en az açık işi olan temsilciye verir."""
    s = settings(uid)
    target = s["routes"].get(category)
    if target is not None and not db.query("SELECT 1 FROM users WHERE id=?1 AND (id=?2 OR org=?2)", target, uid):
        target = None  # kişi ekipten çıkarılmış
    if target is None and s["balance"]:
        rows = db.query("""SELECT u.id, (SELECT COUNT(*) FROM tickets t WHERE t.assignee=u.id AND t.status='acik') AS n
                           FROM users u WHERE u.org=? AND u.role='agent' ORDER BY n, u.id LIMIT 1""", uid)
        target = rows[0]["id"] if rows else None
    if target is not None and db.run("UPDATE tickets SET assignee=? WHERE id=? AND assignee IS NULL", target, tid):
        audit(uid, "sistem", "ticket.auto_assign", f"#{tid}")
        notify.assigned(uid, tid, target)


def insert_ticket(fields):
    cols = ",".join(fields)
    return db.run(f"INSERT INTO tickets({cols}) VALUES({','.join('?' * len(fields))})", *fields.values())


def open_ticket(uid, message, email="", chat_id=None, customer=""):
    """Analiz bitmeden ticket'ı "insan kontrolü gerekli" olarak açar; analyze_later sonradan doldurur."""
    now = time.time()
    return insert_ticket({
        "user_id": uid, "message": message, "chat_id": chat_id, "customer": customer, "email": email,
        "created": now, "due": now + sla_hours(uid)["orta"] * 3600, "title": " ".join(message.split())[:60], "summary": "",
        "category": "diger", "urgency": "orta", "sentiment": "notr", "topic": "", "draft": "", "confidence": 0,
        "needs_human": 1, "sources": "[]"})


def analyze_later(tid, message, uid, email=""):
    """email yalnızca doğrulanmış/güvenilir müşteri içindir (siparişleri analize girer)."""
    try:
        f = analyze_ticket(message, uid, email, from_customer=True)
    except HTTPException:
        webhooks.emit(uid, "ticket.created", tid)
        return  # ticket "insan kontrolü gerekli" olarak kalır
    sets = ",".join(f"{k}=?" for k in f)
    db.run(f"UPDATE tickets SET {sets}, due=created+? WHERE id=?", *f.values(), sla_hours(uid)[f["urgency"]] * 3600, tid)
    route(uid, tid, f["category"])
    webhooks.emit(uid, "ticket.created", tid)
