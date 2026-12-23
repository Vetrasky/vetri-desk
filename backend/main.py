"""API uçları. Çalıştır: uvicorn backend.main:app"""
import csv
import hashlib
import hmac
import io
import itertools
import json
import os
import re
import secrets
import time
from collections import Counter
from pathlib import Path
from typing import Literal
from urllib.parse import quote

import httpx
from dotenv import load_dotenv
from fastapi import BackgroundTasks, Cookie, Depends, FastAPI, HTTPException, Query, Request, Response, UploadFile
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from pypdf import PdfReader

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env", encoding="utf-8-sig")

from . import ai, core, customer, db, evalset, guard, inbox, mail, notify, publicapi, rag, seed, shield, sla, sso, twofa, webhooks  # noqa: E402
from .core import SLA_HOURS, OrderIn  # noqa: E402

db.init()
DOCS = os.getenv("API_DOCS") == "1"  # API şeması ve /docs yalnızca isteyince açılır (geliştirme)
app = FastAPI(title="V.E.T.R.I. Desk", docs_url="/docs" if DOCS else None, redoc_url=None, openapi_url="/openapi.json" if DOCS else None)

ORDER = {"kritik": 0, "yuksek": 1, "orta": 2, "dusuk": 3}
MAX_UPLOAD = 15 * 1024 * 1024
ORDER_FIELDS = ("no", "customer", "email", "product", "status", "amount")


CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; media-src 'self' blob:; "
       "connect-src 'self'; object-src 'none'; base-uri 'none'; form-action 'self'")


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "same-origin"
    response.headers.setdefault("Content-Security-Policy", CSP)  # dosya indirme kendi (daha sıkı) kuralını koyar
    if request.url.scheme == "https":
        response.headers["Strict-Transport-Security"] = "max-age=31536000"
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/api/health")
def health():
    return {"ok": True}


@app.get("/api/config")
def config():
    return {"invite": bool(os.getenv("INVITE_CODE")), "public": os.getenv("PUBLIC_URL", "").rstrip("/"), "reset": _reset_on(), "sso": sso.name()}


# ---------- auth ----------
NAME = r"^[A-Za-z0-9ğüşöçıİĞÜŞÖÇ._\-]{3,40}$"  # Latin + Türkçe harf, rakam, . _ - : kiril benzeri harf, boşluk ve görünmez karakter yok


class Login(BaseModel):
    username: str = Field(min_length=3, max_length=40)
    password: str = Field(min_length=1, max_length=200)
    invite: str = Field("", max_length=100)
    code: str = Field("", max_length=20)  # 2FA kodu ya da kurtarma kodu


class Register(Login):
    username: str = Field(pattern=NAME)
    password: str = Field(min_length=8, max_length=200)


def _hash(password, salt):
    return hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 300_000)


def _start_session(request, response, user_id, via_sso=False):
    token = secrets.token_urlsafe(32)
    db.run("INSERT INTO sessions(token,user_id,expires,sso) VALUES(?,?,?,?)", core.digest(token), user_id, time.time() + 7 * 86400, int(via_sso))
    response.set_cookie("session", token, httponly=True, samesite="strict", max_age=7 * 86400,
                        secure=request.url.scheme == "https")


def who_raw(session: str | None = Cookie(None)) -> dict:
    """Oturumun sahibi: org = verilerin ait olduğu işletme (ekip üyeleri için işletme sahibinin kimliği).
    strong: iki adımlı doğrulama açık ya da oturum kurumsal girişle (kimlik sağlayıcının kendi doğrulamasıyla) açılmış."""
    rows = db.query("""SELECT u.id, u.username, u.role, COALESCE(u.org, u.id) AS org, (u.totp IS NOT NULL) AS has2fa, s.sso FROM sessions s
                       JOIN users u ON u.id=s.user_id WHERE s.token=? AND s.expires>?""", core.digest(session), time.time())
    if not rows:
        raise HTTPException(401, "Giriş yapmalısın.")
    return {**rows[0], "strong": bool(rows[0]["has2fa"] or rows[0]["sso"])}


def who(w: dict = Depends(who_raw)) -> dict:
    """who_raw + işletme 2FA'yı zorunlu kıldıysa ve oturum güçlü değilse engel. Hesap/2FA uçları who_raw kullanır, kilitlenme olmaz."""
    if not w["strong"] and core.settings(w["org"])["require_2fa"]:
        raise HTTPException(403, "Yöneticin iki adımlı doğrulamayı zorunlu kıldı. Hesabım sekmesinden etkinleştir.")
    return w


def user(w: dict = Depends(who)) -> int:
    return w["org"]


def admin(w: dict = Depends(who)) -> dict:
    if w["role"] != "admin":
        raise HTTPException(403, "Bu işlem için yönetici olmalısın.")
    return w


def _set_password(uid, password):
    salt = secrets.token_bytes(16)
    db.run("UPDATE users SET salt=?, pw=? WHERE id=?", salt, _hash(password, salt), uid)


class PwChange(BaseModel):
    old: str = Field(min_length=1, max_length=200)
    new: str = Field(min_length=8, max_length=200)
    code: str = Field("", max_length=20)


@app.post("/api/password")
def password_change(body: PwChange, w: dict = Depends(who_raw), session: str | None = Cookie(None)):
    key = f"pw:{w['id']}"
    guard.check(key, 10, 900)
    row = db.query("SELECT * FROM users WHERE id=?", w["id"])[0]
    if not hmac.compare_digest(row["pw"], _hash(body.old, row["salt"])) or (row["totp"] and not _second_factor(row, body.code)):
        guard.hit(key)
        raise HTTPException(401, "Mevcut şifre ya da doğrulama kodu hatalı.")
    _set_password(w["id"], body.new)
    db.run("DELETE FROM sessions WHERE user_id=? AND token!=?", w["id"], core.digest(session))  # diğer cihazların oturumu kapanır
    core.audit(w["org"], w["username"], "password.change")
    return {"ok": True}


class Code(BaseModel):
    code: str = Field(min_length=1, max_length=20)


class Disable(Code):
    password: str = Field(min_length=1, max_length=200)


@app.post("/api/2fa/setup")
def twofa_setup(w: dict = Depends(who_raw)):
    if db.query("SELECT totp FROM users WHERE id=?", w["id"])[0]["totp"]:
        raise HTTPException(409, "İki adımlı doğrulama zaten açık.")
    secret = twofa.new_secret()
    db.run("UPDATE users SET totp_new=? WHERE id=?", secret, w["id"])
    return {"secret": secret, "uri": f"otpauth://totp/VETRI%20Desk:{w['username']}?secret={secret}&issuer=VETRI%20Desk"}


@app.post("/api/2fa/enable")
def twofa_enable(body: Code, w: dict = Depends(who_raw)):
    key = f"2fa:{w['id']}"
    guard.check(key, 10, 900)
    row = db.query("SELECT totp_new FROM users WHERE id=?", w["id"])[0]
    if not row["totp_new"]:
        raise HTTPException(409, "Önce kurulumu başlat.")
    n = twofa.check(row["totp_new"], body.code.strip(), 0)
    if not n:
        guard.hit(key)
        raise HTTPException(401, "Kod hatalı. Uygulamadaki güncel 6 haneli kodu gir.")
    codes = twofa.recovery_codes()
    db.run("UPDATE users SET totp=totp_new, totp_new=NULL, totp_last=?, recovery=? WHERE id=?",
           n, json.dumps([core.digest(c) for c in codes]), w["id"])
    core.audit(w["org"], w["username"], "2fa.enable")
    return {"recovery": codes}


@app.post("/api/2fa/disable")
def twofa_disable(body: Disable, w: dict = Depends(who_raw)):
    key = f"2fa:{w['id']}"
    guard.check(key, 10, 900)
    row = db.query("SELECT * FROM users WHERE id=?", w["id"])[0]
    if not row["totp"]:
        raise HTTPException(409, "İki adımlı doğrulama açık değil.")
    if not hmac.compare_digest(row["pw"], _hash(body.password, row["salt"])) or not _second_factor(row, body.code):
        guard.hit(key)
        raise HTTPException(401, "Şifre ya da kod hatalı.")
    db.run("UPDATE users SET totp=NULL, totp_new=NULL, totp_last=0, recovery='[]' WHERE id=?", w["id"])
    core.audit(w["org"], w["username"], "2fa.disable")
    return {"ok": True}


# ---------- kurumsal giriş (OIDC) ----------
def _sso_back(result):
    return RedirectResponse(os.environ.get("PUBLIC_URL", "").rstrip("/") + f"/?sso={result}", 303)


@app.get("/api/sso/start")
def sso_start(request: Request):
    if not sso.enabled():
        raise HTTPException(404, "Kurumsal giriş kapalı.")
    key = f"sso:{guard.ip(request)}"
    guard.check(key, 30, 600)
    guard.hit(key)
    try:
        return RedirectResponse(sso.begin(), 303)
    except (httpx.HTTPError, ValueError, KeyError):
        return _sso_back("hata")


class SsoLink(BaseModel):
    password: str = Field(min_length=1, max_length=200)


@app.post("/api/sso/link")
def sso_link(body: SsoLink, request: Request, w: dict = Depends(who_raw)):
    """Giriş yapmış kullanıcıyı kimlik sağlayıcıdaki hesabına bağlamaya başlar (şifre onayı ister: çalınan oturum kalıcı arka kapı bırakamasın)."""
    if not sso.enabled():
        raise HTTPException(404, "Kurumsal giriş kapalı.")
    key = f"pw:{w['id']}"
    guard.check(key, 10, 900)
    row = db.query("SELECT pw, salt FROM users WHERE id=?", w["id"])[0]
    if not hmac.compare_digest(row["pw"], _hash(body.password, row["salt"])):
        guard.hit(key)
        raise HTTPException(401, "Şifre hatalı.")
    try:
        return {"url": sso.begin(w["id"])}
    except (httpx.HTTPError, ValueError, KeyError):
        raise HTTPException(502, "Kimlik sağlayıcıya ulaşılamadı.")


@app.delete("/api/sso/link")
def sso_unlink(w: dict = Depends(who_raw)):
    db.run("DELETE FROM sso_links WHERE user_id=?", w["id"])
    core.audit(w["org"], w["username"], "sso.unlink")
    return {"ok": True}


@app.get("/api/sso/callback")
def sso_callback(request: Request, code: str = "", state: str = "", error: str = ""):
    if not sso.enabled() or error or not code or not state:
        return _sso_back("iptal" if error else "hata")
    key = f"sso:{guard.ip(request)}"
    guard.check(key, 30, 600)
    try:
        identity, link_to = sso.finish(code, state)
    except (httpx.HTTPError, ValueError, KeyError):
        guard.hit(key)
        return _sso_back("hata")
    if link_to:
        rows = db.query("SELECT username, COALESCE(org, id) AS org FROM users WHERE id=?", link_to)
        if not rows:
            return _sso_back("hata")
        db.run("DELETE FROM sso_links WHERE user_id=?", link_to)
        try:
            db.run("INSERT INTO sso_links VALUES(?,?)", identity, link_to)
        except db.IntegrityError:
            return _sso_back("baska")
        core.audit(rows[0]["org"], rows[0]["username"], "sso.link")
        return _sso_back("bagli")
    rows = db.query("""SELECT u.id, u.username, COALESCE(u.org, u.id) AS org FROM sso_links l JOIN users u ON u.id=l.user_id WHERE l.identity=?""", identity)
    if not rows:
        guard.hit(key)
        return _sso_back("yok")
    resp = _sso_back("ok")
    _start_session(request, resp, rows[0]["id"], via_sso=True)
    core.audit(rows[0]["org"], rows[0]["username"], "login.sso", guard.ip(request))
    return resp


def _reset_on():
    """Sıfırlama linki yalnızca PUBLIC_URL ile üretilir: Host başlığı sahte olursa mail zehirli link taşımasın."""
    return mail.enabled() and bool(os.getenv("PUBLIC_URL"))


EMAIL = r"^[^@\s<>\"']{1,64}@[^@\s<>\"']{1,190}\.[^@\s<>\"']{2,}$"


class EmailSet(BaseModel):
    email: str = Field(pattern=EMAIL, max_length=254)
    password: str = Field(min_length=1, max_length=200)


@app.post("/api/email")
def email_set(body: EmailSet, w: dict = Depends(who_raw)):
    key = f"pw:{w['id']}"
    guard.check(key, 10, 900)
    row = db.query("SELECT pw, salt FROM users WHERE id=?", w["id"])[0]
    if not hmac.compare_digest(row["pw"], _hash(body.password, row["salt"])):
        guard.hit(key)
        raise HTTPException(401, "Şifre hatalı.")
    db.run("UPDATE users SET email=? WHERE id=?", body.email.strip().lower(), w["id"])
    core.audit(w["org"], w["username"], "email.set")
    return {"ok": True}


class Forgot(BaseModel):
    username: str = Field(min_length=3, max_length=40)


@app.post("/api/forgot")
def forgot(body: Forgot, request: Request, tasks: BackgroundTasks):
    """Kayıtlı e-postaya tek kullanımlık sıfırlama linki yollar. Kullanıcı var olsun olmasın aynı cevap döner."""
    if not _reset_on():
        raise HTTPException(503, "Şifre sıfırlama bu sunucuda kapalı (SMTP ve PUBLIC_URL gerekir). Yöneticinden iste.")
    keys = [(f"forgot:{guard.ip(request)}", 10, 3600), (f"forgot:@{body.username.lower()}", 3, 900)]
    for key, limit, window in keys:
        guard.check(key, limit, window)
    for key, _, _ in keys:
        guard.hit(key)
    rows = db.query("SELECT id, username, email, COALESCE(org, id) AS org FROM users WHERE username=? COLLATE NOCASE", body.username)
    if rows and rows[0]["email"]:
        u, token = rows[0], secrets.token_urlsafe(32)
        db.run("DELETE FROM resets WHERE user_id=?", u["id"])
        db.run("INSERT INTO resets VALUES(?,?,?)", core.digest(token), u["id"], time.time() + 1800)
        link = f"{os.environ['PUBLIC_URL'].rstrip('/')}/#/reset/{token}"
        core.audit(u["org"], u["username"], "password.forgot", guard.ip(request))
        tasks.add_task(mail.send, u["email"], "Şifre sıfırlama",
                       f"Merhaba {u['username']},\n\nŞifreni sıfırlamak için (30 dakika geçerli, tek kullanımlık):\n{link}\n\nBunu sen istemediysen bu e-postayı yok say; şifren değişmez.")
    return {"ok": True}


class Reset(BaseModel):
    token: str = Field(min_length=10, max_length=100)
    password: str = Field(min_length=8, max_length=200)
    code: str = Field("", max_length=20)


@app.post("/api/reset")
def reset(body: Reset, request: Request):
    key = f"reset:{guard.ip(request)}"
    guard.check(key, 10, 900)
    row = (db.query("""SELECT r.user_id, u.* FROM resets r JOIN users u ON u.id=r.user_id
                       WHERE r.token=? AND r.expires>?""", core.digest(body.token), time.time()) or [None])[0]
    if not row:
        guard.hit(key)
        raise HTTPException(400, "Link geçersiz ya da süresi dolmuş.")
    if row["totp"]:
        if not body.code:
            return JSONResponse({"detail": "Doğrulama kodu gerekli.", "need_code": True}, status_code=401)
        if not _second_factor(row, body.code):
            guard.hit(key)
            raise HTTPException(401, "Doğrulama kodu hatalı.")
    if not db.run("DELETE FROM resets WHERE token=? AND expires>?", core.digest(body.token), time.time()):
        raise HTTPException(400, "Link geçersiz ya da süresi dolmuş.")  # aynı link aynı anda iki kez kullanıldı
    _set_password(row["id"], body.password)
    db.run("DELETE FROM sessions WHERE user_id=?", row["id"])
    db.run("DELETE FROM sso_links WHERE user_id=?", row["id"])
    db.run("DELETE FROM resets WHERE user_id=?", row["id"])
    core.audit(row["org"] or row["id"], row["username"], "password.reset", guard.ip(request))
    return {"ok": True}


@app.post("/api/register")
def register(body: Register, request: Request, response: Response):
    guard.check(f"register:{guard.ip(request)}", 20, 3600)
    guard.hit(f"register:{guard.ip(request)}")
    code = os.getenv("INVITE_CODE")
    if code and not hmac.compare_digest(body.invite.encode(), code.encode()):
        raise HTTPException(403, "Davet kodu hatalı.")
    if db.query("SELECT 1 FROM users WHERE username=? COLLATE NOCASE", body.username):
        raise HTTPException(409, "Bu kullanıcı adı alınmış.")
    salt = secrets.token_bytes(16)
    uid = db.run("INSERT INTO users(username,salt,pw) VALUES(?,?,?)", body.username, salt, _hash(body.password, salt))
    _start_session(request, response, uid)
    return {"ok": True}


def _second_factor(user, code):
    """TOTP ya da kurtarma kodu doğruysa True ve kodu tüketir (tek kullanımlık, yarış durumunda da)."""
    code = code.strip().lower()
    n = twofa.check(user["totp"], code, user["totp_last"])
    if n:
        return bool(db.run("UPDATE users SET totp_last=? WHERE id=? AND totp_last<?", n, user["id"], n))
    left = json.loads(user["recovery"])
    if core.digest(code) in left:
        old = user["recovery"]
        left.remove(core.digest(code))
        return bool(db.run("UPDATE users SET recovery=? WHERE id=? AND recovery=?", json.dumps(left), user["id"], old))
    return False


@app.post("/api/login")
def login(body: Login, request: Request, response: Response):
    keys = [f"agent:{guard.ip(request)}:{body.username.lower()}", f"agent:{guard.ip(request)}"]  # kullanıcı başına ve IP başına
    for key, limit in zip(keys, (10, 30)):
        guard.check(key, limit, 900)
    rows = db.query("SELECT * FROM users WHERE username=? COLLATE NOCASE", body.username)
    # kullanıcı yoksa da aynı maliyetli hesabı yap: yanıt süresinden kullanıcı adı anlaşılmasın
    stored, salt = (rows[0]["pw"], rows[0]["salt"]) if rows else (b"", b"\0" * 16)
    if not hmac.compare_digest(stored, _hash(body.password, salt)) or not rows:
        for key in keys:
            guard.hit(key)
        raise HTTPException(401, "Kullanıcı adı veya şifre hatalı.")
    if rows[0]["totp"]:
        if not body.code:  # şifre doğruydu; ikinci adım istenir (yanlış şifreyle buraya gelinmez)
            return JSONResponse({"detail": "Doğrulama kodu gerekli.", "need_code": True}, status_code=401)
        if not _second_factor(rows[0], body.code):
            for key in keys:
                guard.hit(key)
            raise HTTPException(401, "Doğrulama kodu hatalı.")
    _start_session(request, response, rows[0]["id"])
    core.audit(rows[0]["org"] or rows[0]["id"], rows[0]["username"], "login", guard.ip(request))
    return {"ok": True}


@app.post("/api/logout")
def logout(response: Response, session: str | None = Cookie(None)):
    db.run("DELETE FROM sessions WHERE token=?", core.digest(session))
    response.delete_cookie("session")
    return {"ok": True}


@app.get("/api/me")
def me(w: dict = Depends(who_raw)):
    org = w["org"]
    db.run("UPDATE users SET portal=? WHERE id=? AND portal IS NULL", secrets.token_urlsafe(12), org)
    db.run("UPDATE users SET apikey=? WHERE id=? AND apikey IS NULL", secrets.token_urlsafe(24), org)
    biz = db.query("SELECT username, portal, apikey FROM users WHERE id=?", org)[0]
    return {"id": w["id"], "username": w["username"], "role": w["role"], "business": biz["username"], "portal": biz["portal"],
            "totp": bool(db.query("SELECT totp FROM users WHERE id=?", w["id"])[0]["totp"]), "mail": mail.enabled(),
            "email": db.query("SELECT email FROM users WHERE id=?", w["id"])[0]["email"] or "",
            "sso": bool(db.query("SELECT 1 FROM sso_links WHERE user_id=?", w["id"])),
            "must_2fa": not w["strong"] and core.settings(org)["require_2fa"],
            "notify": bool(db.query("SELECT notify FROM users WHERE id=?", w["id"])[0]["notify"]),
            "apikey": biz["apikey"] if w["role"] == "admin" else None}


class NotifyIn(BaseModel):
    enabled: bool


@app.post("/api/notify")
def set_notify(body: NotifyIn, w: dict = Depends(who)):
    db.run("UPDATE users SET notify=? WHERE id=?", int(body.enabled), w["id"])
    return {"ok": True}


@app.post("/api/apikey/rotate")
def rotate_key(w: dict = Depends(admin)):
    key = secrets.token_urlsafe(24)
    db.run("UPDATE users SET apikey=? WHERE id=?", key, w["org"])
    core.audit(w["org"], w["username"], "apikey.rotate")
    return {"apikey": key}


# ---------- ekip, denetim kaydı, müşteri verisi (yalnızca yönetici) ----------
class Member(BaseModel):
    username: str = Field(pattern=NAME)
    password: str = Field(min_length=8, max_length=200)
    role: Literal["admin", "agent"]


@app.get("/api/team")
def team_list(w: dict = Depends(admin)):
    rows = db.query("SELECT id, username, role, org IS NULL AS owner, totp IS NOT NULL AS totp FROM users WHERE id=?1 OR org=?1 ORDER BY id", w["org"])
    return [{**r, "owner": bool(r["owner"]), "totp": bool(r["totp"])} for r in rows]


@app.post("/api/team")
def team_add(body: Member, w: dict = Depends(admin)):
    if db.query("SELECT 1 FROM users WHERE username=? COLLATE NOCASE", body.username):
        raise HTTPException(409, "Bu kullanıcı adı alınmış.")
    salt = secrets.token_bytes(16)
    db.run("INSERT INTO users(username,salt,pw,org,role) VALUES(?,?,?,?,?)",
           body.username, salt, _hash(body.password, salt), w["org"], body.role)
    core.audit(w["org"], w["username"], "team.add", f"{body.username} ({body.role})")
    return {"ok": True}


@app.delete("/api/team/{mid}")
def team_remove(mid: int, w: dict = Depends(admin)):
    rows = db.query("SELECT id, username FROM users WHERE id=? AND org=?", mid, w["org"])
    if not rows:
        raise HTTPException(404, "Ekip üyesi bulunamadı.")
    if mid == w["id"]:
        raise HTTPException(409, "Kendini silemezsin.")
    db.run("DELETE FROM sessions WHERE user_id=?", mid)
    db.run("DELETE FROM sso_links WHERE user_id=?", mid)
    db.run("UPDATE tickets SET assignee=NULL WHERE assignee=? AND user_id=?", mid, w["org"])
    db.run("DELETE FROM users WHERE id=?", mid)
    core.audit(w["org"], w["username"], "team.remove", rows[0]["username"])
    return {"ok": True}


class PwReset(BaseModel):
    password: str = Field(min_length=8, max_length=200)


@app.post("/api/team/{mid}/password")
def team_password(mid: int, body: PwReset, w: dict = Depends(admin)):
    rows = db.query("SELECT username FROM users WHERE id=? AND org=?", mid, w["org"])
    if not rows:
        raise HTTPException(404, "Ekip üyesi bulunamadı.")
    if mid == w["id"]:
        raise HTTPException(409, "Kendi şifreni Hesabım sekmesinden değiştir.")
    _set_password(mid, body.password)
    db.run("DELETE FROM sessions WHERE user_id=?", mid)
    db.run("DELETE FROM sso_links WHERE user_id=?", mid)  # şifre sıfırlama: olası ele geçirmede kurumsal bağlantı da kopar
    core.audit(w["org"], w["username"], "password.reset", rows[0]["username"])
    return {"ok": True}


@app.post("/api/team/{mid}/2fa/reset")
def team_2fa_reset(mid: int, w: dict = Depends(admin)):
    """Telefonunu kaybeden ekip üyesi için: iki adımlı doğrulama kapanır, oturumları sonlanır."""
    rows = db.query("SELECT username FROM users WHERE id=? AND org=?", mid, w["org"])
    if not rows:
        raise HTTPException(404, "Ekip üyesi bulunamadı.")
    db.run("UPDATE users SET totp=NULL, totp_new=NULL, totp_last=0, recovery='[]' WHERE id=?", mid)
    db.run("DELETE FROM sessions WHERE user_id=?", mid)
    core.audit(w["org"], w["username"], "2fa.reset", rows[0]["username"])
    return {"ok": True}


# ---------- işletme ayarları: SLA süreleri ve otomatik atama ----------
class SettingsIn(BaseModel):
    sla: dict[Literal["kritik", "yuksek", "orta", "dusuk"], int]
    routes: dict[Literal["odeme", "iade", "kargo", "teknik", "hesap", "sikayet", "diger"], int | None] = {}
    balance: bool = False
    require_2fa: bool = False
    autoclose_days: int = Field(0, ge=0, le=90)


@app.get("/api/settings")
def settings_get(uid: int = Depends(user)):
    return {**core.settings(uid), "defaults": SLA_HOURS}


@app.put("/api/settings")
def settings_put(body: SettingsIn, w: dict = Depends(admin)):
    uid = w["org"]
    if set(body.sla) != set(SLA_HOURS) or any(not 1 <= h <= 720 for h in body.sla.values()):
        raise HTTPException(422, "Dört aciliyet için de 1-720 saat gir.")
    routes = {k: v for k, v in body.routes.items() if v is not None}
    for member in set(routes.values()):
        if not db.query("SELECT 1 FROM users WHERE id=?1 AND (id=?2 OR org=?2)", member, uid):
            raise HTTPException(404, "Yönlendirmedeki kişi ekipte yok.")
    if body.require_2fa and not w["strong"]:
        raise HTTPException(409, "Önce kendi hesabında iki adımlı doğrulamayı aç, yoksa kendini kilitlersin.")
    data = json.dumps({"sla": body.sla, "routes": routes, "balance": body.balance, "require_2fa": body.require_2fa,
                       "autoclose_days": body.autoclose_days})
    db.run("INSERT INTO settings(user_id,data) VALUES(?,?) ON CONFLICT(user_id) DO UPDATE SET data=excluded.data", uid, data)
    for urgency, hours in body.sla.items():  # açık ticket'ların bitiş zamanı yeni süreye göre yeniden hesaplanır
        db.run("UPDATE tickets SET due=created+?, overdue_notified=NULL WHERE user_id=? AND status='acik' AND urgency=?", hours * 3600, uid, urgency)
    core.audit(uid, w["username"], "settings.update", "SLA " + "/".join(str(body.sla[k]) for k in SLA_HOURS) + f" sa, {len(routes)} yönlendirme, dengeli={'açık' if body.balance else 'kapalı'}, 2FA zorunlu={'evet' if body.require_2fa else 'hayır'}")
    return core.settings(uid)


@app.get("/api/audit")
def audit_log(w: dict = Depends(admin)):
    return db.query("SELECT actor, action, detail, ts FROM audit WHERE org=? ORDER BY id DESC LIMIT 200", w["org"])


def _email(email):
    email = email.strip().lower()
    if not re.fullmatch(core.EMAIL, email):
        raise HTTPException(422, "Geçerli bir e-posta gir.")
    return email


def _tag(email):
    """Denetim kaydına e-posta değil kısa özeti yazılır; silinen kişinin verisi kayıtta kalmasın."""
    return "müşteri#" + hashlib.sha256(email.encode()).hexdigest()[:10]


CHATS_OF = "SELECT id FROM chats WHERE user_id=? AND email=?"


@app.get("/api/customers/export")
def customer_export(email: str, w: dict = Depends(admin)):
    """KVKK/GDPR erişim hakkı: bir müşterinin bu işletmedeki tüm verisi."""
    uid, email = w["org"], _email(email)
    chats = db.query("SELECT id, created FROM chats WHERE user_id=? AND email=?", uid, email)
    core.audit(uid, w["username"], "customer.export", _tag(email))
    tickets = db.query(f"SELECT id, title, message, status, created, reply, tags FROM tickets WHERE user_id=? AND (email=? OR chat_id IN ({CHATS_OF}))",
                       uid, email, uid, email)
    for t in tickets:
        t["notes"] = db.query("SELECT author, text, ts FROM notes WHERE ticket_id=? AND user_id=? ORDER BY id", t["id"], uid)
        t["thread"] = _thread(t["id"], uid)
        t["files"] = _files(t["id"], uid)
    return {"email": email,
            "orders": db.query("SELECT no, customer, product, status, amount, refunded, voucher FROM orders WHERE user_id=? AND email=?", uid, email),
            "tickets": tickets,
            "chats": [{"created": c["created"], "messages": core.chat_msgs(c["id"])} for c in chats]}


@app.delete("/api/customers")
def customer_delete(email: str, w: dict = Depends(admin)):
    """KVKK/GDPR silme hakkı: müşterinin sipariş, sohbet, ticket ve oturumları silinir. Denetim kaydına yalnızca sayılar yazılır."""
    uid, email = w["org"], _email(email)
    tix = f"SELECT id FROM tickets WHERE user_id=? AND (email=? OR chat_id IN ({CHATS_OF}))"
    with db.tx() as t:  # sıra önemli: ticket ve mesajlar, bağlı oldukları sohbetler silinmeden önce bulunur
        t.run(f"DELETE FROM notes WHERE user_id=? AND ticket_id IN ({tix})", uid, uid, email, uid, email)
        t.run(f"UPDATE tickets SET merged_into=-1 WHERE user_id=? AND merged_into IN ({tix})", uid, uid, email, uid, email)
        t.run(f"DELETE FROM messages WHERE user_id=? AND ticket_id IN ({tix})", uid, uid, email, uid, email)
        t.run(f"DELETE FROM files WHERE user_id=? AND (ticket_id IN ({tix}) OR chat_id IN ({CHATS_OF}))", uid, uid, email, uid, email, uid, email)
        tickets = t.run(f"DELETE FROM tickets WHERE user_id=? AND (email=? OR chat_id IN ({CHATS_OF}))", uid, email, uid, email)
        messages = t.run(f"DELETE FROM chat_msgs WHERE chat_id IN ({CHATS_OF})", uid, email)
        chats = t.run("DELETE FROM chats WHERE user_id=? AND email=?", uid, email)
        orders = t.run("DELETE FROM orders WHERE user_id=? AND email=?", uid, email)
        t.run("DELETE FROM cust_sessions WHERE user_id=? AND email=?", uid, email)
        t.run("DELETE FROM otps WHERE user_id=? AND email=?", uid, email)
    out = {"orders": orders, "tickets": tickets, "chats": chats, "messages": messages}
    core.audit(uid, w["username"], "customer.delete", f"{_tag(email)} " + json.dumps(out))
    return out


# ---------- ticket'lar ----------
def _tags(value):
    return [x for x in value.split(",") if x]


def _public(t):
    return {**t, "tags": _tags(t["tags"]), "sources": json.loads(t["sources"]), "missing": json.loads(t["missing"]), "needs_human": bool(t["needs_human"]),
            "action": json.loads(t["action"]) if t["action"] else None}


def _own_chat(t, uid):
    """chat_id yalnızca sohbet bu işletmeye aitse geçerlidir (kimlikler silinince yeniden kullanılabilir)."""
    return bool(t["chat_id"]) and bool(db.query("SELECT 1 FROM chats WHERE id=? AND user_id=?", t["chat_id"], uid))


TICKETS = ("SELECT t.*, (SELECT username FROM users WHERE id=t.assignee) AS assignee_name, "
           "(SELECT sender FROM messages WHERE ticket_id=t.id ORDER BY ts DESC, id DESC LIMIT 1) AS last_from, "
           "(SELECT MAX(ts) FROM messages WHERE ticket_id=t.id) AS last_ts FROM tickets t")
# açıklar aciliyet + süreye göre; yanıtlanan/kapananlar en yeniden eskiye
QUEUE = (" ORDER BY CASE WHEN t.status='acik' THEN 0 ELSE 1 END, "
         "CASE WHEN t.status!='acik' THEN 0 WHEN t.urgency='kritik' THEN 0 WHEN t.urgency='yuksek' THEN 1 WHEN t.urgency='orta' THEN 2 ELSE 3 END, "
         "CASE WHEN t.status='acik' THEN t.due ELSE -COALESCE(t.resolved, t.created) END, t.id")


def _one(tid, uid):
    rows = db.query(TICKETS + " WHERE t.id=? AND t.user_id=?", tid, uid)
    if not rows:
        raise HTTPException(404, "Ticket bulunamadı.")
    return _public(rows[0])


class NewTicket(BaseModel):
    message: str = Field(min_length=3, max_length=8000)


@app.post("/api/tickets")
def create_ticket(body: NewTicket, uid: int = Depends(user)):
    f = core.analyze_ticket(body.message, uid)
    now = time.time()
    tid = core.insert_ticket({**f, "user_id": uid, "message": body.message, "created": now,
                              "due": now + core.sla_hours(uid)[f["urgency"]] * 3600})
    core.route(uid, tid, f["category"])
    webhooks.emit(uid, "ticket.created", tid)
    return _one(tid, uid)


def _like(text):
    return "%" + text.replace("!", "!!").replace("%", "!%").replace("_", "!_") + "%"


@app.get("/api/tickets")
def list_tickets(response: Response, status: Literal["acik", "cozuldu", "kapali"] | None = None,
                 urgency: Literal["kritik", "yuksek", "orta", "dusuk"] | None = None,
                 category: Literal["odeme", "iade", "kargo", "teknik", "hesap", "sikayet", "diger"] | None = None,
                 mine: bool = False, q: str = Query("", max_length=100), email: str = Query("", max_length=200),
                 tag: str = Query("", max_length=24), limit: int = Query(100, ge=1, le=500), w: dict = Depends(who)):
    """Kuyruk: filtreler sunucuda uygulanır; toplam eşleşme X-Total-Count başlığındadır."""
    where, args = ["t.user_id=?"], [w["org"]]
    for column, value in (("status", status), ("urgency", urgency), ("category", category), ("email", email.strip().lower())):
        if value:
            where.append(f"t.{column}=?")
            args.append(value)
    if mine:
        where.append("t.assignee=?")
        args.append(w["id"])
    if q.strip():
        where.append("vfold(t.title || ' ' || t.message || ' ' || t.topic) LIKE ? ESCAPE '!'")
        args.append(_like(db.fold(q.strip())))
    if tag:
        where.append("t.tags LIKE ? ESCAPE '!'")
        args.append(_like(f",{tag},"))
    cond = " WHERE " + " AND ".join(where)
    response.headers["X-Total-Count"] = str(db.query("SELECT COUNT(*) AS n FROM tickets t" + cond, *args)[0]["n"])
    return [_public(t) for t in db.query(TICKETS + cond + QUEUE + " LIMIT ?", *args, limit)]


@app.get("/api/tickets/{tid}")
def get_ticket(tid: int, uid: int = Depends(user)):
    return _one(tid, uid)


def _all_tags(uid):
    rows = db.query("SELECT DISTINCT tags FROM tickets WHERE user_id=? AND tags!=''", uid)
    return sorted({x for r in rows for x in _tags(r["tags"])})


@app.get("/api/tags")
def tag_list(uid: int = Depends(user)):
    return _all_tags(uid)


class TagsIn(BaseModel):
    tags: list[str] = Field(max_length=10)


def _lower(word):
    """'VIP' → 'vip' kalsın; Türkçe harf içeren sözcükte I → ı ('IŞIK' → 'ışık')."""
    word = word.replace("İ", "i")
    return (word if word.isascii() else word.replace("I", "ı")).lower()


def _clean_tags(tags):
    out = []
    for raw in tags:
        tag = " ".join(_lower(w) for w in raw.split())
        if len(tag) > 24 or "," in tag:
            raise HTTPException(422, "Etiket en çok 24 karakter olabilir ve virgül içeremez.")
        if tag and tag not in out:
            out.append(tag)
    return out


def _join_tags(tags):
    return "," + ",".join(tags) + "," if tags else ""  # baştaki/sondaki virgül: tam etiket eşleşmesi için


@app.post("/api/tickets/{tid}/tags")
def set_tags(tid: int, body: TagsIn, w: dict = Depends(who)):
    _one(tid, w["org"])
    db.run("UPDATE tickets SET tags=? WHERE id=? AND user_id=?", _join_tags(_clean_tags(body.tags)), tid, w["org"])
    return _one(tid, w["org"])


# ---------- hazır cevaplar ve CSV rapor ----------
class CannedIn(BaseModel):
    title: str = Field(min_length=1, max_length=60)
    text: str = Field(min_length=1, max_length=4000)


@app.get("/api/canned")
def canned_list(uid: int = Depends(user)):
    return db.query("SELECT id, title, text FROM canned WHERE user_id=? ORDER BY title, id", uid)


@app.post("/api/canned")
def canned_add(body: CannedIn, w: dict = Depends(admin)):
    if db.query("SELECT COUNT(*) AS n FROM canned WHERE user_id=?", w["org"])[0]["n"] >= 50:
        raise HTTPException(409, "En fazla 50 hazır cevap eklenebilir.")
    db.run("INSERT INTO canned(user_id,title,text) VALUES(?,?,?)", w["org"], body.title.strip(), body.text.strip())
    return canned_list(w["org"])


@app.delete("/api/canned/{cid}")
def canned_delete(cid: int, w: dict = Depends(admin)):
    if not db.run("DELETE FROM canned WHERE id=? AND user_id=?", cid, w["org"]):
        raise HTTPException(404, "Hazır cevap bulunamadı.")
    return canned_list(w["org"])


def _cell(v):
    """CSV hücresi: Excel'in formül sayacağı başlangıçlar (= + - @) etkisizleştirilir; ticket başlıkları müşteri metninden gelir."""
    v = "" if v is None else str(v)
    return "'" + v if v[:1] in ("=", "+", "-", "@", "\t", "\r") else v


@app.get("/api/report.csv")
def report_csv(days: int = 30, uid: int = Depends(user)):
    now = time.time()
    rows = db.query(TICKETS + " WHERE t.user_id=? AND t.created>? ORDER BY t.id", uid, now - max(1, min(days, 3650)) * 86400)
    out = io.StringIO()
    w = csv.writer(out, delimiter=";")  # Türkçe Excel ayırıcı olarak noktalı virgül bekler
    w.writerow(["No", "Oluşturuldu (UTC)", "Başlık", "Kategori", "Aciliyet", "Duygu", "Durum", "Atanan", "Yanıt süresi (saat)", "SLA aşıldı", "Müşteri puanı", "Etiketler"])
    for t in rows:
        done = t["resolved"]
        w.writerow([t["id"], time.strftime("%Y-%m-%d %H:%M", time.gmtime(t["created"])), _cell(t["title"]), t["category"], t["urgency"], t["sentiment"],
                    "birleştirildi" if t["merged_into"] else {"acik": "açık", "cozuldu": "yanıtlandı", "kapali": "kapatıldı"}[t["status"]], _cell(t["assignee_name"]),
                    round((done - t["created"]) / 3600, 1) if done else "", "evet" if (done or now) > t["due"] else "hayır", t["rating"] or "", _cell(", ".join(_tags(t["tags"])))])
    return Response("\ufeff" + out.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="ticket-raporu.csv"'})


@app.get("/api/tickets/{tid}/chat")
def ticket_chat(tid: int, uid: int = Depends(user)):
    t = _one(tid, uid)
    return core.chat_msgs(t["chat_id"]) if _own_chat(t, uid) else []


class Assign(BaseModel):
    user_id: int | None


@app.post("/api/tickets/{tid}/assign")
def assign(tid: int, body: Assign, w: dict = Depends(who)):
    uid, target = w["org"], body.user_id
    t = _one(tid, uid)
    name = None
    if target is not None:
        rows = db.query("SELECT username FROM users WHERE id=?1 AND (id=?2 OR org=?2)", target, uid)
        if not rows:
            raise HTTPException(404, "Kullanıcı bulunamadı.")
        name = rows[0]["username"]
    if w["role"] != "admin" and (target not in (None, w["id"]) or (target is None and t["assignee"] not in (None, w["id"]))):
        raise HTTPException(403, "Temsilci yalnızca kendi üstüne alabilir ya da kendi işini bırakabilir.")
    db.run("UPDATE tickets SET assignee=? WHERE id=?", target, tid)
    core.audit(uid, w["username"], "ticket.assign", f"#{tid} → {name or 'kimse'}")
    if target not in (None, w["id"], t["assignee"]):
        notify.assigned(uid, tid, target)
    return _one(tid, uid)


class NoteIn(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


@app.get("/api/tickets/{tid}/notes")
def notes(tid: int, uid: int = Depends(user)):
    _one(tid, uid)
    return db.query("SELECT author, text, ts FROM notes WHERE ticket_id=? AND user_id=? ORDER BY id", tid, uid)


@app.post("/api/tickets/{tid}/notes")
def add_note(tid: int, body: NoteIn, w: dict = Depends(who)):
    _one(tid, w["org"])
    db.run("INSERT INTO notes(user_id,ticket_id,author,text,ts) VALUES(?,?,?,?,?)", w["org"], tid, w["username"], body.text.strip(), time.time())
    return notes(tid, w["org"])


def _thread(tid, uid):
    return db.query("SELECT sender, author, text, ts FROM messages WHERE ticket_id=? AND user_id=? ORDER BY ts, id", tid, uid)


def _files(tid, uid):
    return db.query("SELECT id, name, mime, size, ts FROM files WHERE ticket_id=? AND user_id=? ORDER BY id", tid, uid)


@app.get("/api/tickets/{tid}/thread")
def ticket_thread(tid: int, uid: int = Depends(user)):
    _one(tid, uid)
    return _thread(tid, uid)


@app.get("/api/tickets/{tid}/files")
def ticket_files(tid: int, uid: int = Depends(user)):
    _one(tid, uid)
    return _files(tid, uid)


@app.get("/api/files/{fid}")
def download(fid: int, uid: int = Depends(user)):
    rows = db.query("SELECT name, mime, data FROM files WHERE id=? AND user_id=?", fid, uid)
    if not rows:
        raise HTTPException(404, "Dosya bulunamadı.")
    f = rows[0]
    how = "inline" if f["mime"].startswith("image/") else "attachment"
    return Response(bytes(f["data"]), media_type=f["mime"], headers={
        "Content-Disposition": f"{how}; filename*=UTF-8''{quote(f['name'])}",
        "Content-Security-Policy": "default-src 'none'; sandbox", "Cache-Control": "private, no-store"})


class Resolve(BaseModel):
    reply: str = Field(min_length=1, max_length=8000)
    email: bool = False  # cevap müşterinin e-postasına da gitsin


@app.post("/api/tickets/{tid}/resolve")
def resolve(tid: int, body: Resolve, tasks: BackgroundTasks, w: dict = Depends(who)):
    uid = w["org"]
    t = _one(tid, uid)
    if body.email and not (t["email"] and mail.enabled()):
        raise HTTPException(409, "E-posta gönderilemiyor: ticket'ta müşteri e-postası yok ya da sunucuda SMTP ayarlı değil.")
    now = time.time()
    db.run("""UPDATE tickets SET status='cozuldu', reply=?, resolved=?, first_reply=COALESCE(first_reply,?),
              sla_met=COALESCE(sla_met, CASE WHEN ?<=due THEN 1 ELSE 0 END), replied_by=COALESCE(replied_by,?) WHERE id=?""",
           body.reply, now, now, now, w["username"], tid)
    core.add_message(uid, tid, "agent", body.reply, w["username"], now)
    if _own_chat(t, uid):
        core.say(t["chat_id"], "agent", body.reply)  # müşteri cevabı sohbetinde görür
    if t["email"]:  # birleştirilen aynı müşterinin diğer sohbetleri de cevabı görür (başkasınınki görmez)
        for r in db.query("""SELECT DISTINCT s.chat_id FROM tickets s JOIN chats c ON c.id=s.chat_id AND c.user_id=s.user_id
                             WHERE s.user_id=? AND s.merged_into=? AND s.email=? AND s.chat_id!=?""", uid, tid, t["email"], t["chat_id"] or 0):
            core.say(r["chat_id"], "agent", body.reply)
    if body.email:
        biz = db.query("SELECT username FROM users WHERE id=?", uid)[0]["username"]
        tasks.add_task(mail.send, t["email"], f"{biz}: talebiniz hakkında [#{tid}]", body.reply)
    core.audit(uid, w["username"], "ticket.resolve", f"#{tid}" + (" (e-posta ile)" if body.email else ""))
    webhooks.emit(uid, "ticket.resolved", tid)
    return _one(tid, uid)


class Merge(BaseModel):
    into: int


@app.post("/api/tickets/{tid}/merge")
def merge(tid: int, body: Merge, w: dict = Depends(who)):
    """Tekrar eden ticket'ı başka bir açık ticket'ın içine katar: mesaj ve iç notlar hedefe taşınır, kaynak kapanır."""
    uid = w["org"]
    if body.into == tid:
        raise HTTPException(422, "Ticket kendisiyle birleştirilemez.")
    src, dst = _one(tid, uid), _one(body.into, uid)
    if src["status"] != "acik" or dst["status"] != "acik":
        raise HTTPException(409, "Yalnızca açık ticket'lar birleştirilebilir.")
    if src["email"] and src["email"] != dst["email"]:  # bir müşterinin mesaj ve dosyaları başkasının ticket'ına geçmesin
        raise HTTPException(409, "Farklı müşterilerin ticket'ları birleştirilemez.")
    with db.tx(immediate=True) as t:
        if not t.run("UPDATE tickets SET status='kapali', merged_into=?, reply=?, resolved=? WHERE id=? AND user_id=? AND status='acik'",
                     body.into, f"#{body.into} ile birleştirildi.", time.time(), tid, uid):
            raise HTTPException(409, "Ticket artık açık değil.")
        t.run("UPDATE messages SET ticket_id=? WHERE ticket_id=? AND user_id=?", body.into, tid, uid)
        t.run("INSERT INTO messages(user_id,ticket_id,sender,author,text,ts) VALUES(?,?,?,?,?,?)", uid, body.into, "customer", "",
              f"— #{tid} ile birleştirildi —\n{src['message']}"[:8000], src["created"])
        t.run("UPDATE files SET ticket_id=? WHERE ticket_id=? AND user_id=?", body.into, tid, uid)
        t.run("UPDATE tickets SET tags=? WHERE id=? AND user_id=?", _join_tags(list(dict.fromkeys(dst["tags"] + src["tags"]))[:10]), body.into, uid)
        t.run("UPDATE notes SET ticket_id=? WHERE ticket_id=? AND user_id=?", body.into, tid, uid)
    core.audit(uid, w["username"], "ticket.merge", f"#{tid} → #{body.into}")
    return _one(body.into, uid)


@app.get("/api/tickets/{tid}/history")
def history(tid: int, uid: int = Depends(user)):
    """Aynı e-postadan gelen diğer talepler."""
    t = _one(tid, uid)
    if not t["email"]:
        return []
    return db.query("SELECT id, title, status, created, rating, merged_into FROM tickets WHERE user_id=? AND email=? AND id!=? ORDER BY id DESC LIMIT 20", uid, t["email"], tid)


@app.post("/api/tickets/{tid}/close")
def close(tid: int, w: dict = Depends(who)):
    """Yanıtlanmış ticket'ı kapatır (Açık → Yanıtlandı → Kapatıldı). Yeniden açılabilir."""
    uid = w["org"]
    _one(tid, uid)
    if not db.run("UPDATE tickets SET status='kapali' WHERE id=? AND status='cozuldu'", tid):
        raise HTTPException(409, "Yalnızca yanıtlanmış ticket kapatılabilir.")
    core.audit(uid, w["username"], "ticket.close", f"#{tid}")
    webhooks.emit(uid, "ticket.closed", tid)
    return _one(tid, uid)


@app.post("/api/tickets/{tid}/reopen")
def reopen(tid: int, w: dict = Depends(who)):
    uid = w["org"]
    _one(tid, uid)
    db.run("UPDATE tickets SET status='acik', resolved=NULL, rating=NULL, merged_into=NULL, overdue_notified=NULL WHERE id=?", tid)
    core.audit(uid, w["username"], "ticket.reopen", f"#{tid}")
    return _one(tid, uid)


@app.delete("/api/tickets/{tid}")
def delete_ticket(tid: int, w: dict = Depends(admin)):
    uid = w["org"]
    _one(tid, uid)
    core.audit(uid, w["username"], "ticket.delete", f"#{tid}")
    db.run("UPDATE tickets SET merged_into=-1 WHERE merged_into=? AND user_id=?", tid, uid)  # hedef silindi: numara yeniden kullanılabilir
    for table in ("notes", "messages", "files"):
        db.run(f"DELETE FROM {table} WHERE ticket_id=? AND user_id=?", tid, uid)
    db.run("UPDATE chats SET ticket_id=NULL WHERE ticket_id=? AND user_id=?", tid, uid)
    db.run("DELETE FROM tickets WHERE id=?", tid)
    return {"ok": True}


# ---------- siparişler ve aksiyonlar ----------
def _add_order(uid, o):
    try:
        db.run("INSERT INTO orders(user_id,no,customer,email,product,status,amount) VALUES(?,?,?,?,?,?,?)",
               uid, o.no, o.customer, o.email, o.product, o.status, o.amount)
    except db.IntegrityError:
        raise HTTPException(409, "Bu sipariş numarası zaten var.")


@app.get("/api/orders")
def list_orders(w: dict = Depends(admin)):
    return db.query("SELECT * FROM orders WHERE user_id=? ORDER BY id DESC", w["org"])


@app.post("/api/orders")
def add_order(body: OrderIn, w: dict = Depends(admin)):
    _add_order(w["org"], body)
    core.audit(w["org"], w["username"], "order.add", body.no)
    return {"ok": True, "no": body.no}


@app.post("/api/orders/import")
def import_orders(file: UploadFile, w: dict = Depends(admin)):
    uid = w["org"]
    text = _read(file).decode("utf-8-sig", errors="replace")
    head = text.splitlines()[0] if text.strip() else ""
    reader = csv.DictReader(io.StringIO(text), delimiter=";" if head.count(";") > head.count(",") else ",")
    names = {(h or "").strip().lower() for h in reader.fieldnames or []}
    if set(ORDER_FIELDS[1:]) - names:
        raise HTTPException(422, "İlk satır şu sütunları içermeli: " + ", ".join(ORDER_FIELDS[1:]) + " (no sütunu isteğe bağlı)")
    ok, errors = 0, []
    try:
        for line, row in enumerate(itertools.islice(reader, 5000), start=2):
            row = {(k or "").strip().lower(): (v or "").strip() for k, v in row.items() if k}
            try:
                core.upsert_order(uid, OrderIn(**{k: row.get(k, "") for k in ORDER_FIELDS}))
                ok += 1
            except ValidationError:
                errors.append(f"Satır {line}: geçersiz değer")
    except csv.Error:
        raise HTTPException(422, "CSV okunamadı: bir alan çok uzun ya da dosya bozuk.")
    core.audit(uid, w["username"], "order.import", f"{ok} sipariş, {len(errors)} hatalı satır")
    return {"upserted": ok, "errors": errors[:5], "error_count": len(errors)}


@app.post("/api/orders/sample")
def sample_orders(w: dict = Depends(admin)):
    uid = w["org"]
    if db.query("SELECT 1 FROM orders WHERE user_id=? LIMIT 1", uid):
        raise HTTPException(409, "Örnek siparişler yalnızca liste boşken yüklenir.")
    for row in seed.ORDERS:
        _add_order(uid, OrderIn(**dict(zip(ORDER_FIELDS, row))))
    core.audit(uid, w["username"], "order.sample")
    return {"ok": True}


@app.delete("/api/orders/{oid}")
def delete_order(oid: int, w: dict = Depends(admin)):
    rows = db.query("SELECT no FROM orders WHERE id=? AND user_id=?", oid, w["org"])
    if not rows:
        raise HTTPException(404, "Sipariş bulunamadı.")
    db.run("DELETE FROM orders WHERE id=?", oid)
    core.audit(w["org"], w["username"], "order.delete", rows[0]["no"])
    return {"ok": True}


@app.post("/api/tickets/{tid}/action")
def apply_action(tid: int, w: dict = Depends(admin)):
    uid = w["org"]
    _one(tid, uid)
    with db.tx(immediate=True) as t:
        rows = t.query("SELECT action FROM tickets WHERE id=? AND status='acik' FOR UPDATE", tid)
        act = json.loads(rows[0]["action"]) if rows and rows[0]["action"] else None
        if not act or act["applied"]:
            raise HTTPException(409, "Uygulanacak aksiyon yok.")
        if act["type"] == "iade":
            sql = "UPDATE orders SET refunded=refunded+?1 WHERE user_id=?2 AND no=?3 AND refunded+?1<=amount"
        else:
            sql = "UPDATE orders SET voucher=?1 WHERE user_id=?2 AND no=?3 AND voucher=0"
        if not t.run(sql, act["amount"], uid, act["order"]):
            raise HTTPException(409, "Sipariş bulunamadı ya da bu işlem daha önce yapılmış.")
        t.run("UPDATE tickets SET action=? WHERE id=?", json.dumps({**act, "applied": True}), tid)
    core.audit(uid, w["username"], "action.apply", f"#{tid} {act['type']} {act['order']} {act['amount']} TL")
    return _one(tid, uid)


# ---------- doğruluk testi ----------
@app.post("/api/eval/{i}")
def evaluate(i: int, uid: int = Depends(user)):
    items = evalset.load()
    if not 0 <= i < len(items):
        raise HTTPException(404, "Test mesajı yok.")
    cat, urg, message = items[i]
    a = ai.analyze(message, rag.search(message, rag.chunks("kurallar", seed.RULES)), [], [])
    return {"message": message, "expected": {"category": cat, "urgency": urg},
            "got": {"category": a.category, "urgency": a.urgency}}


# ---------- ses ve görsel ----------
def _read(file):
    data = file.file.read(MAX_UPLOAD + 1)
    if len(data) > MAX_UPLOAD:
        raise HTTPException(413, "Dosya 15 MB'tan büyük olamaz.")
    return data


@app.post("/api/transcribe")
def transcribe(file: UploadFile, uid: int = Depends(user)):
    return {"text": ai.transcribe(file.filename or "ses.webm", _read(file))}


@app.post("/api/image")
def image(file: UploadFile, uid: int = Depends(user)):
    if file.content_type not in ("image/png", "image/jpeg", "image/webp"):
        raise HTTPException(415, "PNG, JPG veya WEBP yükle.")
    return {"text": ai.read_image(file.content_type, _read(file))}


# ---------- kurallar (RAG belgeleri) ----------
@app.get("/api/docs")
def list_docs(uid: int = Depends(user)):
    return db.query("SELECT id, name, content FROM docs WHERE user_id=? ORDER BY id DESC", uid)


@app.post("/api/docs")
def add_doc(file: UploadFile, w: dict = Depends(admin)):
    uid = w["org"]
    data, name = _read(file), file.filename or "belge.txt"
    if name.lower().endswith(".pdf"):
        try:
            text = "\n\n".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(data)).pages)
        except Exception:
            raise HTTPException(422, "PDF okunamadı.")
    elif name.lower().endswith((".txt", ".md")):
        text = data.decode("utf-8", errors="replace")
    else:
        raise HTTPException(415, "PDF, TXT veya MD yükle.")
    if not text.strip():
        raise HTTPException(422, "Belgede okunabilir metin yok.")
    db.run("INSERT INTO docs(user_id,name,content) VALUES(?,?,?)", uid, name, text)
    core.audit(uid, w["username"], "doc.add", name)
    return {"ok": True}


@app.delete("/api/docs/{did}")
def delete_doc(did: int, w: dict = Depends(admin)):
    rows = db.query("SELECT name FROM docs WHERE id=? AND user_id=?", did, w["org"])
    if not rows:
        raise HTTPException(404, "Belge bulunamadı.")
    db.run("DELETE FROM docs WHERE id=?", did)
    core.audit(w["org"], w["username"], "doc.delete", rows[0]["name"])
    return {"ok": True}


# ---------- dashboard, rapor, asistan ----------
@app.get("/api/stats")
def stats(uid: int = Depends(user)):
    """Panel 5 saniyede bir çağırır: satırlar değil, veritabanında toplanmış sayılar çekilir."""
    now = time.time()
    groups = db.query("""SELECT status, urgency, category, sentiment, needs_human, CASE WHEN due<? THEN 1 ELSE 0 END AS late,
                         CASE WHEN merged_into IS NULL THEN 0 ELSE 1 END AS merged, COUNT(*) AS n, SUM(rating) AS score, COUNT(rating) AS rated
                         FROM tickets WHERE user_id=? GROUP BY 1,2,3,4,5,6,7""", now, uid)
    open_ = [g for g in groups if g["status"] == "acik"]

    def by(field):
        out = Counter()
        for g in open_:
            out[g[field]] += g["n"]
        return out
    rated = sum(g["rated"] for g in groups)
    alarms = db.query("""SELECT topic, COUNT(*) AS n FROM tickets WHERE user_id=? AND status='acik' AND topic!='' AND created>?
                         GROUP BY topic HAVING COUNT(*)>=3 ORDER BY n DESC, topic""", uid, now - 86400)
    return {
        "open": sum(g["n"] for g in open_),
        "resolved": sum(g["n"] for g in groups if g["status"] != "acik" and not g["merged"]),
        "overdue": sum(g["n"] for g in open_ if g["late"]),
        "needs_human": sum(g["n"] for g in open_ if g["needs_human"]),
        "urgency": by("urgency"),
        "category": by("category"),
        "sentiment": by("sentiment"),
        "csat": {"avg": round(sum(g["score"] or 0 for g in groups) / rated, 2) if rated else None, "count": rated},
        "alarms": [{"topic": r["topic"], "count": r["n"]} for r in alarms],
    }


def _performance(rows, now):
    """rows: ticket'lar (first: ilk cevap anı ya da None, met: SLA içinde mi)."""
    answered = [t for t in rows if t["first"]]
    judged = [t["met"] for t in answered] + [False for t in rows if not t["first"] and t["due"] < now]
    hours = [(t["first"] - t["created"]) / 3600 for t in answered]
    return {"answered": len(answered), "sla_rate": round(100 * sum(judged) / len(judged)) if judged else None,
            "first_reply_hours": round(sum(hours) / len(hours), 1) if hours else None}


@app.get("/api/performance")
def performance(days: int = 30, tz: int = 0, w: dict = Depends(admin)):
    """Son N günde açılan ticket'ların SLA uyumu, ilk cevap süresi, günlük sayıları ve ekip bazında dökümü.
    tz: tarayıcının UTC'den farkı (dakika, doğu pozitif); günler buna göre bölünür."""
    uid, now = w["org"], time.time()
    days, shift = max(1, min(days, 90)), max(-840, min(tz, 840)) * 60
    first_day = int((now + shift) // 86400) - days + 1
    rows = db.query(TICKETS + " WHERE t.user_id=? AND t.merged_into IS NULL AND t.created>=?", uid, first_day * 86400 - shift)
    series = [{"date": time.strftime("%Y-%m-%d", time.gmtime((first_day + i) * 86400)), "created": 0, "answered": 0} for i in range(days)]

    def day(ts):
        return min(days - 1, max(0, int((ts + shift) // 86400) - first_day))
    for t in rows:  # eski kayıtlarda first_reply yok: çözülme anı kullanılır
        t["first"] = t["first_reply"] or (t["resolved"] if t["status"] != "acik" else None)
        t["met"] = bool(t["sla_met"]) if t["sla_met"] is not None else bool(t["first"] and t["first"] <= t["due"])
        t["who"] = t["replied_by"] if t["first"] and t["replied_by"] else t["assignee_name"]
        series[day(t["created"])]["created"] += 1
        if t["first"]:
            series[day(t["first"])]["answered"] += 1
    agents = []
    for name in sorted({n for t in rows for n in (t["who"], t["assignee_name"]) if n}):
        own = [t for t in rows if t["who"] == name]  # cevap ölçüleri cevaplayana, açık iş sorumluya yazılır
        ratings = [t["rating"] for t in own if t["rating"]]
        agents.append({"name": name, **_performance(own, now), "open": sum(t["status"] == "acik" and t["assignee_name"] == name for t in rows),
                       "csat": round(sum(ratings) / len(ratings), 1) if ratings else None})
    return {"days": days, "created": len(rows), **_performance(rows, now), "series": series, "agents": agents}


# ---------- yardım merkezi ----------
class ArticleIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    title: str = Field(min_length=1, max_length=120)
    body: str = Field(min_length=1, max_length=8000)


@app.get("/api/articles")
def article_list(uid: int = Depends(user)):
    return db.query("SELECT id, title, body FROM articles WHERE user_id=? ORDER BY title, id", uid)


@app.post("/api/articles")
def article_add(body: ArticleIn, w: dict = Depends(admin)):
    uid = w["org"]
    if db.query("SELECT COUNT(*) AS n FROM articles WHERE user_id=?", uid)[0]["n"] >= 100:
        raise HTTPException(409, "En fazla 100 yardım makalesi eklenebilir.")
    db.run("INSERT INTO articles(user_id,title,body) VALUES(?,?,?)", uid, body.title, body.body)
    core.audit(uid, w["username"], "article.add", body.title)
    return article_list(uid)


@app.put("/api/articles/{aid}")
def article_edit(aid: int, body: ArticleIn, w: dict = Depends(admin)):
    uid = w["org"]
    if not db.run("UPDATE articles SET title=?, body=? WHERE id=? AND user_id=?", body.title, body.body, aid, uid):
        raise HTTPException(404, "Makale bulunamadı.")
    core.audit(uid, w["username"], "article.edit", body.title)
    return article_list(uid)


@app.delete("/api/articles/{aid}")
def article_delete(aid: int, w: dict = Depends(admin)):
    uid = w["org"]
    if not db.run("DELETE FROM articles WHERE id=? AND user_id=?", aid, uid):
        raise HTTPException(404, "Makale bulunamadı.")
    core.audit(uid, w["username"], "article.delete", str(aid))
    return article_list(uid)


@app.post("/api/report")
def report(uid: int = Depends(user)):
    rows = db.query("SELECT id,title,category,urgency,sentiment,topic,status FROM tickets WHERE user_id=? AND created>? ORDER BY id DESC LIMIT 120",
                    uid, time.time() - 7 * 86400)
    if not rows:
        raise HTTPException(422, "Son 7 günde ticket yok.")
    lines = "\n".join(" | ".join(str(v) for v in r.values()) for r in rows)
    return {"text": ai.ask("Haftalık destek raporu yaz: genel durum, en sık 3 sorun, riskler, önerilen 3 aksiyon.",
                           f"SON 7 GÜNÜN TICKET'LARI (id|başlık|kategori|aciliyet|duygu|konu|durum):\n{lines}")}


class Question(BaseModel):
    question: str = Field(min_length=2, max_length=1000)


@app.post("/api/ask")
def ask(body: Question, uid: int = Depends(user)):
    now = time.time()
    rows = db.query(TICKETS + " WHERE t.user_id=? AND t.status='acik'" + QUEUE + " LIMIT 40", uid)
    lines = "\n".join(f"#{t['id']} {t['urgency']} | {t['category']} | {t['title']} | {t['summary']} | SLA: {(t['due'] - now) / 3600:.1f} saat" for t in rows)
    return {"text": ai.ask(body.question, f"AÇIK TICKET'LAR (öncelik sırasıyla):\n{lines or '(yok)'}")}


@app.post("/api/seed")
def load_seed(w: dict = Depends(admin)):
    uid = w["org"]
    if db.query("SELECT 1 FROM tickets WHERE user_id=? LIMIT 1", uid):
        raise HTTPException(409, "Örnek veri yalnızca boş hesaba yüklenir.")
    seed.load(uid, core.sla_hours(uid))
    return {"ok": True}


app.router.add_event_handler("startup", inbox.start)
app.router.add_event_handler("startup", sla.start)
app.include_router(customer.router)
app.include_router(publicapi.v1)
publicapi.register(app, admin)
app.add_middleware(shield.Shield)  # en dışta: önce istek sınırı, yasak ve gövde boyutu kontrol edilir

dist = ROOT / "frontend" / "dist"
if dist.exists():
    app.mount("/", StaticFiles(directory=dist, html=True))
