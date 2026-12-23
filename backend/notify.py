"""Ekip bildirimleri (e-posta): ticket atanınca ve müşteri yeniden yazınca. SMTP yoksa sessizce hiçbir şey yapmaz."""
import logging
import os
import time
from concurrent.futures import ThreadPoolExecutor

from . import db, mail

log = logging.getLogger("vetri.notify")
POOL = ThreadPoolExecutor(max_workers=2, thread_name_prefix="notify")
QUIET = 600  # aynı ticket için müşteri yanıtı bildirimi en çok 10 dakikada bir


def submit(fn, *args):
    POOL.submit(fn, *args)  # istek beklemesin


def _send(to, subject, body):
    try:
        mail.send(to, subject, body)
    except Exception:  # noqa: BLE001 - bildirim hatası asıl işlemi etkilemez
        log.exception("bildirim gönderilemedi")


def _mail(uid, tid, user_id, subject, lead):
    """user_id'ye, o yoksa/ayarlı değilse yöneticilere. Konuda [#] etiketi yok: yanıtlanırsa müşteri yazışmasına karışmasın."""
    if not mail.enabled():
        return
    t = db.query("SELECT title FROM tickets WHERE id=? AND user_id=?", tid, uid)
    if not t:
        return
    who = "id=? AND (id=? OR org=?)" if user_id else "role='admin' AND (id=? OR org=?)"
    args = (user_id, uid, uid) if user_id else (uid, uid)
    link = os.getenv("PUBLIC_URL", "").rstrip("/")
    body = f"{lead}\n\n#{tid} {t[0]['title']}\n\n{'Panel: ' + link if link else 'Panelden bakabilirsin.'}"
    for r in db.query(f"SELECT email FROM users WHERE {who} AND notify=1 AND email IS NOT NULL AND email!=''", *args):
        submit(_send, r["email"], subject, body)


def assigned(uid, tid, user_id):
    _mail(uid, tid, user_id, f"Sana ticket atandı: #{tid}", "Bu ticket sana atandı.")


def customer_replied(uid, tid):
    key = f"notify:{tid}"
    if not mail.enabled() or db.query("SELECT 1 FROM hits WHERE key=? AND ts>?", key, time.time() - QUIET):
        return
    db.run("INSERT INTO hits VALUES(?,?)", key, time.time())
    row = db.query("SELECT assignee FROM tickets WHERE id=? AND user_id=?", tid, uid)
    if row:
        _mail(uid, tid, row[0]["assignee"], f"Müşteriden yeni yanıt: #{tid}", "Müşteri yeniden yazdı.")
