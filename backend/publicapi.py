"""Dış sistemler için: adlandırılmış API anahtarları, /api/v1/tickets ve webhook yönetimi."""
import json
import secrets
import time
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, Request
from pydantic import BaseModel, Field

from . import core, db, guard, webhooks

router = APIRouter(prefix="/api")
PUBLIC = ("id", "title", "summary", "category", "urgency", "sentiment", "status", "created", "due", "resolved", "reply", "rating", "email", "missing")


def key_org(need: str):
    """Bearer anahtarını işletmeye çevirir. need='write' ise salt-okunur anahtar reddedilir. Eski mağaza anahtarı yazma yetkilidir."""
    def dep(request: Request, authorization: str | None = Header(None)) -> int:
        token = (authorization or "").removeprefix("Bearer ").strip()
        limit = f"apikey:{guard.ip(request)}"
        guard.check(limit, 30, 600)
        rows = db.query("SELECT id AS key_id, user_id AS id, scope FROM apikeys WHERE digest=?", core.digest(token)) if token else []
        if rows:
            db.run("UPDATE apikeys SET last_used=? WHERE id=?", time.time(), rows[0]["key_id"])
        else:
            rows = [{**r, "scope": "write"} for r in db.query("SELECT id FROM users WHERE apikey=?", token)] if token else []
        if not rows:
            guard.hit(limit)
            raise HTTPException(401, "API anahtarı geçersiz.")
        if need == "write" and rows[0]["scope"] != "write":
            raise HTTPException(403, "Bu anahtar salt okunur.")
        return rows[0]["id"]
    return dep


# ---------- anahtar yönetimi (yönetici oturumu) ----------
class KeyIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    scope: Literal["read", "write"] = "read"


def _keys(uid):
    return db.query("SELECT id, name, prefix, scope, created, last_used FROM apikeys WHERE user_id=? ORDER BY id", uid)


def register(app, admin):
    @router.get("/keys")
    def keys(w: dict = Depends(admin)):
        return _keys(w["org"])

    @router.post("/keys")
    def key_new(body: KeyIn, w: dict = Depends(admin)):
        if len(_keys(w["org"])) >= 20:
            raise HTTPException(409, "En fazla 20 anahtar oluşturulabilir.")
        key = "vk_" + secrets.token_urlsafe(24)
        db.run("INSERT INTO apikeys(user_id,name,digest,prefix,scope,created) VALUES(?,?,?,?,?,?)", w["org"], body.name.strip(), core.digest(key), key[:8], body.scope, time.time())
        core.audit(w["org"], w["username"], "key.create", f"{body.name.strip()} ({body.scope})")
        return {"key": key, "keys": _keys(w["org"])}  # anahtar yalnızca burada görünür

    @router.delete("/keys/{kid}")
    def key_delete(kid: int, w: dict = Depends(admin)):
        if not db.run("DELETE FROM apikeys WHERE id=? AND user_id=?", kid, w["org"]):
            raise HTTPException(404, "Anahtar bulunamadı.")
        core.audit(w["org"], w["username"], "key.delete", f"#{kid}")
        return _keys(w["org"])

    # ---------- webhook yönetimi ----------
    class HookIn(BaseModel):
        url: str = Field(min_length=8, max_length=500)

    def hooks(uid):
        return db.query("SELECT id, url, last_status, last_at, fails FROM webhooks WHERE user_id=? ORDER BY id", uid)

    @router.get("/webhooks")
    def hooks_list(w: dict = Depends(admin)):
        return hooks(w["org"])

    @router.post("/webhooks")
    def hook_new(body: HookIn, w: dict = Depends(admin)):
        if len(hooks(w["org"])) >= webhooks.MAX_HOOKS:
            raise HTTPException(409, f"En fazla {webhooks.MAX_HOOKS} webhook eklenebilir.")
        try:
            webhooks.resolve(body.url.strip())
        except ValueError as e:
            raise HTTPException(422, str(e))
        secret = "whsec_" + secrets.token_urlsafe(24)
        db.run("INSERT INTO webhooks(user_id,url,secret) VALUES(?,?,?)", w["org"], body.url.strip(), secret)
        core.audit(w["org"], w["username"], "webhook.create", body.url.strip()[:120])
        return {"secret": secret, "webhooks": hooks(w["org"])}  # gizli anahtar yalnızca burada görünür

    @router.delete("/webhooks/{hid}")
    def hook_delete(hid: int, w: dict = Depends(admin)):
        if not db.run("DELETE FROM webhooks WHERE id=? AND user_id=?", hid, w["org"]):
            raise HTTPException(404, "Webhook bulunamadı.")
        core.audit(w["org"], w["username"], "webhook.delete", f"#{hid}")
        return hooks(w["org"])

    @router.post("/webhooks/{hid}/test")
    def hook_test(hid: int, w: dict = Depends(admin)):
        rows = db.query("SELECT * FROM webhooks WHERE id=? AND user_id=?", hid, w["org"])
        if not rows:
            raise HTTPException(404, "Webhook bulunamadı.")
        status = webhooks.deliver(rows[0], "ticket.created", {"event": "ticket.created", "ts": time.time(), "text": "[Test] V.E.T.R.I. Desk webhook denemesi", "test": True})
        db.run("UPDATE webhooks SET fails=0 WHERE id=?", hid)
        return {"status": status, "ok": status.isdigit() and int(status) < 300}

    app.include_router(router)


# ---------- genel API (anahtarla) ----------
v1 = APIRouter(prefix="/api/v1")


class V1Ticket(BaseModel):
    message: str = Field(min_length=3, max_length=8000)
    email: str = Field("", max_length=200, pattern=core.EMAIL_OPT)


def _view(t):
    out = {k: t[k] for k in PUBLIC}
    out["missing"] = json.loads(t["missing"])
    out["assignee"] = t["assignee_name"]
    out["tags"] = [x for x in t["tags"].split(",") if x]
    out["message"] = t["message"]
    return out


Q = "SELECT t.*, (SELECT username FROM users WHERE id=t.assignee) AS assignee_name FROM tickets t WHERE t.user_id=?"


@v1.get("/tickets")
def v1_list(status: Literal["acik", "cozuldu", "kapali"] | None = None, limit: int = 50, uid: int = Depends(key_org("read"))):
    rows = db.query(Q + (" AND t.status=?" if status else "") + " ORDER BY t.id DESC LIMIT ?", uid, *([status] if status else []), max(1, min(limit, 200)))
    return [_view(t) for t in rows]


@v1.get("/tickets/{tid}")
def v1_get(tid: int, uid: int = Depends(key_org("read"))):
    rows = db.query(Q + " AND t.id=?", uid, tid)
    if not rows:
        raise HTTPException(404, "Ticket bulunamadı.")
    thread = db.query("SELECT sender, author, text, ts FROM messages WHERE ticket_id=? AND user_id=? ORDER BY ts, id", tid, uid)
    return {**_view(rows[0]), "thread": thread}


@v1.post("/tickets", status_code=201)
def v1_create(body: V1Ticket, tasks: BackgroundTasks, uid: int = Depends(key_org("write"))):
    """Ticket açar; yapay zekâ analizi arka planda biter (kısa süre sonra GET ile okunur)."""
    tid = core.open_ticket(uid, body.message, body.email.strip().lower())
    tasks.add_task(core.analyze_later, tid, body.message, uid, body.email.strip().lower())
    return {"id": tid, "status": "acik"}
