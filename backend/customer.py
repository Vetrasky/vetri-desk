"""Müşteri tarafı (sipariş no + e-posta girişi, V.E.T.R.I. sohbeti) ve mağaza sipariş API'si."""
import hashlib
import hmac
import os
import secrets
import time

from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, Request, UploadFile
from pydantic import BaseModel, Field

from . import ai, core, db, files, guard, mail

router = APIRouter(prefix="/api")

LOGIN_PER_IP, LOGIN_PER_ORDER, LOGIN_PER_EMAIL = 8, 10, 10    # 15 dakikada başarısız giriş denemesi
CHAT_PER_IP, CHAT_PER_PORTAL = 40, 600   # saatte mesaj
FILE_PER_IP, FILE_PER_PORTAL = 20, 200   # saatte dosya
SESSION_DAYS = 7
TOO_MANY = "Çok fazla mesaj gönderildi, biraz sonra tekrar dene."
RISKY = ("iade", "onaylan", "hediye çeki", "tazminat", " tl")  # bilgi cevabı olmayan yanıtlarda söz verilmesin
FORWARDED = " Talebini destek ekibimize ilettim; cevap gelince bu sohbette görünecek."
NO_INFO = "Bu konuda kesin bilgim yok." + FORWARDED
AI_DOWN = "Şu an yanıt veremiyorum." + FORWARDED


def _owner(portal):
    rows = db.query("SELECT id, username FROM users WHERE portal=?", portal)
    if not rows:
        raise HTTPException(404, "Bu destek linki geçersiz.")
    return rows[0]


def _customer(owner, token):
    if not token:
        return None
    rows = db.query("SELECT email, customer FROM cust_sessions WHERE token=? AND user_id=? AND expires>?",
                    core.digest(token), owner["id"], time.time())
    return rows[0] if rows else None


def _session(owner, email, name):
    token = secrets.token_urlsafe(32)
    db.run("INSERT INTO cust_sessions VALUES(?,?,?,?,?)", core.digest(token), owner["id"], email, name,
           time.time() + SESSION_DAYS * 86400)
    return {"token": token}


def _otp_only():
    return mail.enabled() and os.getenv("OTP_ONLY") == "1"


def _code_hash(uid, email, code):
    return hashlib.sha256(f"{uid}:{email}:{code}".encode()).hexdigest()


class CustLogin(BaseModel):
    order_no: str = Field(min_length=2, max_length=40)
    email: str = Field(min_length=3, max_length=200)


@router.post("/c/{portal}/login")
def c_login(portal: str, body: CustLogin, request: Request):
    owner = _owner(portal)
    if _otp_only():
        raise HTTPException(403, "Bu işletmede giriş yalnızca e-postaya gelen kodla yapılır.")
    no, email = body.order_no.strip().lower(), body.email.strip().lower()
    keys = [f"login:{owner['id']}:{guard.ip(request)}", f"login:{owner['id']}:{no}", f"login:{owner['id']}:@{email}"]
    for key, limit in zip(keys, (LOGIN_PER_IP, LOGIN_PER_ORDER, LOGIN_PER_EMAIL)):
        guard.check(key, limit, 900)
    rows = db.query("SELECT customer, email FROM orders WHERE user_id=? AND lower(no)=? AND email=? AND email!=''",
                    owner["id"], no, email)
    if not rows:
        for key in keys:
            guard.hit(key)
        raise HTTPException(401, "Sipariş numarası ve e-posta eşleşmedi.")
    return _session(owner, rows[0]["email"], rows[0]["customer"])


class OtpIn(BaseModel):
    email: str = Field(min_length=3, max_length=200)


@router.post("/c/{portal}/otp")
def c_otp(portal: str, body: OtpIn, request: Request, tasks: BackgroundTasks):
    """E-postaya tek kullanımlık kod yollar. Adres kayıtlı olsun olmasın aynı cevap döner (kimin müşteri olduğu sızmasın)."""
    owner = _owner(portal)
    if not mail.enabled():
        raise HTTPException(503, "E-posta ile giriş bu işletmede kapalı.")
    uid, email = owner["id"], body.email.strip().lower()
    keys = [(f"otp:{uid}:{guard.ip(request)}", 10, 3600), (f"otp:{uid}:@{email}", 3, 900), (f"otp:{uid}", 200, 3600)]
    for key, limit, window in keys:
        guard.check(key, limit, window)
    for key, _, _ in keys:
        guard.hit(key)
    if db.query("SELECT 1 FROM orders WHERE user_id=? AND email=? AND email!=''", uid, email):
        code = f"{secrets.randbelow(10 ** 6):06d}"
        db.run("DELETE FROM otps WHERE user_id=? AND email=?", uid, email)
        db.run("INSERT INTO otps(user_id,email,code,expires) VALUES(?,?,?,?)", uid, email, _code_hash(uid, email, code), time.time() + 600)
        tasks.add_task(mail.send, email, f"{owner['username']} doğrulama kodu",
                       f"Doğrulama kodun: {code}\n10 dakika geçerli. Bunu sen istemediysen bu e-postayı yok say.")
    return {"ok": True}


class OtpVerify(BaseModel):
    email: str = Field(min_length=3, max_length=200)
    code: str = Field(pattern=r"^\d{6}$")


@router.post("/c/{portal}/otp/verify")
def c_otp_verify(portal: str, body: OtpVerify, request: Request):
    owner = _owner(portal)
    uid, email = owner["id"], body.email.strip().lower()
    ipkey = f"otpv:{uid}:{guard.ip(request)}"
    guard.check(ipkey, 20, 900)
    row = (db.query("SELECT id, code FROM otps WHERE user_id=? AND email=? AND expires>?", uid, email, time.time()) or [None])[0]
    # deneme hakkı tek hamlede düşülür: aynı anda yapılan denemeler 5 sınırını aşamaz
    ok = bool(row and db.run("UPDATE otps SET tries=tries+1 WHERE id=? AND tries<5", row["id"])
              and hmac.compare_digest(row["code"], _code_hash(uid, email, body.code)))
    if not ok:
        guard.hit(ipkey)
        raise HTTPException(401, "Kod hatalı ya da süresi dolmuş.")
    db.run("DELETE FROM otps WHERE id=?", row["id"])
    name = db.query("SELECT customer FROM orders WHERE user_id=? AND email=? ORDER BY id DESC LIMIT 1", uid, email)[0]["customer"]
    return _session(owner, email, name)


@router.get("/c/{portal}/me")
def c_me(portal: str, x_customer: str | None = Header(None)):
    owner = _owner(portal)
    cust = _customer(owner, x_customer)
    out = {"business": owner["username"], "customer": None, "orders": [], "otp": mail.enabled(), "otp_only": _otp_only()}
    if cust:
        out["customer"] = {"name": cust["customer"], "email": cust["email"]}
        out["orders"] = db.query(
            "SELECT no, product, status, amount, refunded, voucher FROM orders WHERE user_id=? AND email=? ORDER BY id DESC LIMIT 20",
            owner["id"], cust["email"])
    return out


@router.get("/c/{portal}/chats")
def c_chats(portal: str, x_customer: str | None = Header(None)):
    """Giriş yapmış müşterinin tüm talepleri; başka cihazdan girince de aynı liste gelir."""
    owner = _owner(portal)
    cust = _customer(owner, x_customer)
    if not cust:
        raise HTTPException(401, "Taleplerini görmek için giriş yap.")
    rows = db.query("""SELECT c.*,
        (SELECT text FROM chat_msgs WHERE chat_id=c.id AND role='customer' ORDER BY id LIMIT 1) AS first,
        (SELECT MAX(created) FROM chat_msgs WHERE chat_id=c.id) AS updated
        FROM chats c WHERE c.user_id=? AND c.email=? ORDER BY updated DESC LIMIT 30""", owner["id"], cust["email"])
    return [{"key": r["key"], "title": (r["first"] or "")[:60], "updated": r["updated"],
             "state": "human" if _open_ticket(r) else "bot"} for r in rows]


@router.post("/c/{portal}/logout")
def c_logout(portal: str, x_customer: str | None = Header(None)):
    owner = _owner(portal)
    db.run("DELETE FROM cust_sessions WHERE token=? AND user_id=?", core.digest(x_customer), owner["id"])
    return {"ok": True}


class ChatIn(BaseModel):
    key: str | None = Field(None, max_length=64)
    message: str = Field(min_length=1, max_length=2000)
    followup: bool = False  # yanıtlanmış talebe ekibe ek mesaj


def _chat(owner, key, cust):
    """Doğrulanmış bir müşteriye bağlanmış sohbet, yalnızca o müşterinin oturumuyla açılır (ortak cihaz)."""
    rows = db.query("SELECT * FROM chats WHERE key=? AND user_id=?", key or "", owner["id"])
    if not rows or (rows[0]["email"] and (not cust or cust["email"] != rows[0]["email"])):
        return None
    return rows[0]


def _open_ticket(chat):
    """Sohbete ait, hâlâ açık ticket (kimlikler yeniden kullanılabildiği için işletme ve sohbetle de eşleştirilir)."""
    if not chat["ticket_id"]:
        return None
    rows = db.query("SELECT id FROM tickets WHERE id=? AND user_id=? AND chat_id=? AND status='acik'",
                    chat["ticket_id"], chat["user_id"], chat["id"])
    return rows[0] if rows else None


def _answered(chat):
    """Yanıtlanmış ama kapatılmamış ticket'ı olan sohbet, ekibe yeniden yazabilir."""
    return bool(chat["ticket_id"]) and bool(db.query(
        "SELECT 1 FROM tickets WHERE id=? AND user_id=? AND chat_id=? AND status='cozuldu' AND merged_into IS NULL",
        chat["ticket_id"], chat["user_id"], chat["id"]))


def _rateable(chat):
    """Çözülmüş ve henüz puanlanmamış ticket'ı olan sohbet puan isteyebilir."""
    return bool(chat["ticket_id"]) and bool(db.query(
        "SELECT 1 FROM tickets WHERE id=? AND user_id=? AND chat_id=? AND status IN ('cozuldu','kapali') AND merged_into IS NULL AND rating IS NULL",
        chat["ticket_id"], chat["user_id"], chat["id"]))


def _reply(chat, state):
    return {"key": chat["key"], "state": state, "messages": core.chat_msgs(chat["id"]),
            "rate": state == "bot" and _rateable(chat), "followup": state == "bot" and _answered(chat)}


class Rate(BaseModel):
    score: int = Field(ge=1, le=5)


@router.post("/c/{portal}/chat/{key}/rate")
def c_rate(portal: str, key: str, body: Rate, x_customer: str | None = Header(None)):
    owner = _owner(portal)
    chat = _chat(owner, key, _customer(owner, x_customer))
    if not chat:
        raise HTTPException(404, "Sohbet bulunamadı.")
    if not _rateable(chat):
        raise HTTPException(409, "Şu an puan verilemez.")
    db.run("UPDATE tickets SET rating=? WHERE id=? AND user_id=? AND rating IS NULL", body.score, chat["ticket_id"], owner["id"])
    return {"ok": True}


@router.post("/c/{portal}/chat")
def c_chat(portal: str, body: ChatIn, request: Request, tasks: BackgroundTasks, x_customer: str | None = Header(None)):
    owner, uid = _owner(portal), None
    uid = owner["id"]
    text = body.message.strip()
    if not text:
        raise HTTPException(422, "Mesaj boş olamaz.")
    keys = [f"chat:{uid}:{guard.ip(request)}", f"chat:{uid}"]
    for key, limit in zip(keys, (CHAT_PER_IP, CHAT_PER_PORTAL)):
        guard.check(key, limit, 3600, TOO_MANY)
    for key in keys:
        guard.hit(key)

    cust = _customer(owner, x_customer)
    chat = _chat(owner, body.key, cust)
    if body.followup and not (chat and (_open_ticket(chat) or _answered(chat))):
        raise HTTPException(409, "Bu talep kapatıldı. Yeni mesajını normal şekilde yazabilirsin.")
    if not chat:
        cid = db.run("INSERT INTO chats(user_id,key,created) VALUES(?,?,?)", uid, secrets.token_urlsafe(16), time.time())
        chat = db.query("SELECT * FROM chats WHERE id=?", cid)[0]
    if cust and chat["email"] != cust["email"]:
        db.run("UPDATE chats SET email=?, customer=? WHERE id=?", cust["email"], cust["customer"], chat["id"])
        chat = db.query("SELECT * FROM chats WHERE id=?", chat["id"])[0]
    core.say(chat["id"], "customer", text)

    if body.followup or _open_ticket(chat):  # insan devrede: bot susar, mesaj ticket yazışmasına eklenir
        core.followup(uid, chat["ticket_id"], text)
        return _reply(chat, "human")

    msgs = core.chat_msgs(chat["id"])
    customer_msgs = [m["text"] for m in msgs if m["role"] == "customer"]
    orders = db.query("SELECT * FROM orders WHERE user_id=? AND email=? ORDER BY id DESC LIMIT 8", uid, cust["email"]) if cust else []
    try:
        rules = core.find_rules(uid, " ".join(customer_msgs[-3:]))
        r = ai.support_reply(owner["username"], msgs[-12:], rules, orders)
        kind, reply = r.kind, r.reply
        grounded = any(1 <= i <= len(rules) for i in r.sources) or (r.order_used and bool(orders))
        if kind == "answer" and not grounded:  # kaynaksız cevap müşteriye gösterilmez
            kind, reply = "escalate", NO_INFO
        elif kind in ("smalltalk", "login") and any(w in reply.lower() for w in RISKY):
            kind, reply = "escalate", NO_INFO
        elif kind == "escalate" and "ekib" not in reply.lower():
            reply += FORWARDED
    except HTTPException:
        kind, reply = "escalate", AI_DOWN
    core.say(chat["id"], "bot", reply)

    if kind != "escalate":
        return _reply(chat, "bot")
    message = "\n".join(customer_msgs[-8:])[-4000:]
    tid = core.open_ticket(uid, message, chat["email"], chat["id"], chat["customer"])
    db.run("UPDATE chats SET ticket_id=? WHERE id=?", tid, chat["id"])
    core.claim_files(uid, chat["id"], tid)
    tasks.add_task(core.analyze_later, tid, message, uid, chat["email"])
    return _reply(chat, "human")


@router.get("/c/{portal}/chat/{key}")
def c_chat_get(portal: str, key: str, x_customer: str | None = Header(None)):
    owner = _owner(portal)
    chat = _chat(owner, key, _customer(owner, x_customer))
    if not chat:
        raise HTTPException(404, "Sohbet bulunamadı.")
    return _reply(chat, "human" if _open_ticket(chat) else "bot")


@router.post("/c/{portal}/chat/{key}/file")
def c_file(portal: str, key: str, file: UploadFile, request: Request, x_customer: str | None = Header(None)):
    owner = _owner(portal)
    uid = owner["id"]
    chat = _chat(owner, key, _customer(owner, x_customer))
    if not chat:
        raise HTTPException(404, "Sohbet bulunamadı.")
    keys = [f"file:{uid}:{guard.ip(request)}", f"file:{uid}"]
    for k, limit in zip(keys, (FILE_PER_IP, FILE_PER_PORTAL)):
        guard.check(k, limit, 3600, "Çok fazla dosya gönderildi, biraz sonra tekrar dene.")
    ticket, answered = _open_ticket(chat), _answered(chat)
    for k in keys:
        guard.hit(k)
    tid = ticket["id"] if ticket else chat["ticket_id"] if answered else None
    name = files.store(uid, file.file.read(files.MAX_FILE + 1), file.filename, chat["id"], tid)
    core.say(chat["id"], "customer", f"📎 {name}")
    if answered and not ticket:  # yanıttan sonra gelen dosya ekibin önüne düşsün
        core.followup(uid, tid, f"📎 {name}")
    return _reply(chat, "human" if tid else "bot")


@router.get("/c/{portal}/articles")
def c_articles(portal: str):
    """Yardım merkezi: herkese açık makaleler."""
    return db.query("SELECT id, title, body FROM articles WHERE user_id=? ORDER BY title, id", _owner(portal)["id"])


# ---------- mağaza sipariş API'si ----------
def shop(authorization: str | None = Header(None)) -> int:
    token = (authorization or "").removeprefix("Bearer ").strip()
    rows = db.query("SELECT id FROM users WHERE apikey=?", token) if token else []
    if not rows:
        raise HTTPException(401, "API anahtarı geçersiz.")
    return rows[0]["id"]


class OrdersIn(BaseModel):
    orders: list[core.OrderIn] = Field(min_length=1, max_length=500)


@router.post("/v1/orders")
def v1_orders(body: OrdersIn | core.OrderIn, uid: int = Depends(shop)):
    items = body.orders if isinstance(body, OrdersIn) else [body]
    for o in items:
        core.upsert_order(uid, o)
    return {"upserted": len(items), "nos": [o.no for o in items]}
