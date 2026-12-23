"""Gelen kutusu: destek adresine gelen e-postaları IMAP ile okur, ticket'a çevirir.
Konu satırında [#123] varsa ve gönderen o ticket'ın müşterisiyse mevcut ticket'a eklenir ve yeniden açılır."""
import email
import hashlib
import imaplib
import logging
import os
import re
import threading
import time
from email import policy
from email.utils import parseaddr
from html.parser import HTMLParser

from fastapi import HTTPException

from . import core, db, files

log = logging.getLogger("vetri.inbox")
ADDRESS = re.compile(r"^[^@\s<>\"']{1,64}@[^@\s<>\"']{1,190}\.[^@\s<>\"']{2,}$")
ROBOTS = ("mailer-daemon", "postmaster", "noreply", "no-reply", "donotreply", "do-not-reply")
BATCH = 50


def enabled():
    return all(os.getenv(k) for k in ("IMAP_HOST", "IMAP_USER", "IMAP_PASS"))


def org_id():
    """E-postaların gideceği işletme: INBOX_ORG (kullanıcı adı) ya da tek işletme varsa o."""
    name = os.getenv("INBOX_ORG")
    rows = db.query("SELECT id FROM users WHERE org IS NULL" + (" AND username=? COLLATE NOCASE" if name else ""), *([name] if name else []))
    return rows[0]["id"] if len(rows) == 1 else None


def _text(msg):
    part = msg.get_body(preferencelist=("plain", "html"))
    if part is None:
        return ""
    body = part.get_content()
    if part.get_content_type() == "text/html":
        class Strip(HTMLParser):
            def __init__(self):
                super().__init__()
                self.out, self.skip = [], 0

            def handle_starttag(self, tag, attrs):
                self.skip += tag in ("script", "style")
                if tag in ("br", "p", "div", "li", "tr"):
                    self.out.append("\n")

            def handle_endtag(self, tag):
                self.skip -= tag in ("script", "style")

            def handle_data(self, data):
                if not self.skip:
                    self.out.append(data)
        s = Strip()
        s.feed(body)
        body = "".join(s.out)
    lines = [ln.rstrip() for ln in body.splitlines() if not ln.lstrip().startswith(">")]  # alıntılanan eski yazışma atılır
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def automated(msg, sender):
    auto = (msg.get("Auto-Submitted") or "no").strip().lower()
    own = {a.lower() for a in (os.getenv("SMTP_FROM", ""), os.getenv("IMAP_USER", "")) if a}
    return (auto != "no" or (msg.get("Precedence") or "").strip().lower() in ("bulk", "list", "junk") or msg.get("List-Id") is not None
            or msg.get("X-Auto-Response-Suppress") is not None or sender in own or sender.split("@")[0] in ROBOTS)


def handle(raw, uid):
    """Bir e-postayı işler. Ticket id'si (yeni ya da mevcut), atlandıysa None."""
    msg = email.message_from_bytes(raw, policy=policy.default)
    msgid = (msg.get("Message-ID") or "").strip() or "sha:" + hashlib.sha256(raw).hexdigest()
    try:
        db.run("INSERT INTO inbox(msgid,user_id,ts) VALUES(?,?,?)", msgid[:300], uid, time.time())
    except db.IntegrityError:
        return None  # aynı e-posta ikinci kez işlenmez (birden çok süreç ya da yeniden tarama)
    try:
        return _ticket(msg, uid)
    except Exception:
        db.run("DELETE FROM inbox WHERE msgid=?", msgid[:300])  # işlenemedi: sonraki turda yeniden denensin
        raise


def _attachments(msg, uid, tid):
    """Uygun ekleri (tür ve boyut denetimiyle) ticket'a kaydeder; imza görselleri gibi satır içi parçalar atlanır."""
    saved = 0
    try:  # bozuk başlık ticket açıldıktan sonra hata verirse e-posta yeniden işlenip ticket çoğalmasın
        for part in msg.iter_attachments():
            if saved == 5:
                break
            try:
                if part.get_content_disposition() != "attachment":
                    continue
                files.store(uid, part.get_payload(decode=True) or b"", part.get_filename() or "ek", ticket_id=tid)
                saved += 1
            except HTTPException:
                continue
            except Exception:  # noqa: BLE001
                log.exception("ek okunamadı (ticket #%s)", tid)
    except Exception:  # noqa: BLE001
        log.exception("ekler okunamadı (ticket #%s)", tid)


def _ticket(msg, uid):
    sender = parseaddr(str(msg.get("From") or ""))[1].lower()
    if not ADDRESS.match(sender) or automated(msg, sender):
        return None
    subject = " ".join(str(msg.get("Subject") or "").split())[:200]
    body = _text(msg)
    text = (f"{subject}\n\n{body}" if subject else body)[:8000].strip()
    if len(text) < 3:
        return None
    ref = re.search(r"\[#(\d+)\]", subject)
    if ref:
        t = db.query("SELECT id FROM tickets WHERE id=? AND user_id=? AND email=?", int(ref.group(1)), uid, sender)
        if t:
            tid = core.followup(uid, t[0]["id"], body or subject)
            _attachments(msg, uid, tid)
            core.audit(uid, "e-posta", "inbox.reply", f"#{tid}")
            return tid
    tid = core.open_ticket(uid, text, sender)
    _attachments(msg, uid, tid)
    core.analyze_later(tid, text, uid, "")  # gönderen başlığı sahte olabilir: siparişleri analize katılmaz
    core.audit(uid, "e-posta", "inbox.ticket", f"#{tid}")
    return tid


def connect():
    if os.getenv("IMAP_SSL", "1") == "0":
        conn = imaplib.IMAP4(os.environ["IMAP_HOST"], int(os.getenv("IMAP_PORT", "143")), timeout=20)
    else:
        conn = imaplib.IMAP4_SSL(os.environ["IMAP_HOST"], int(os.getenv("IMAP_PORT", "993")), timeout=20)
    conn.login(os.environ["IMAP_USER"], os.environ["IMAP_PASS"])
    return conn


def poll_once():
    """Okunmamış e-postaları işler; kaç ticket'a dokunulduğunu döndürür."""
    uid = org_id()
    if uid is None:
        log.warning("INBOX_ORG belirsiz: tek bir işletme olmalı ya da INBOX_ORG tanımlanmalı")
        return 0
    conn, n = connect(), 0
    try:
        conn.select(os.getenv("IMAP_FOLDER", "INBOX"))
        _, data = conn.search(None, "UNSEEN")
        for num in data[0].split()[:BATCH]:
            try:
                _, parts = conn.fetch(num, "(BODY.PEEK[])")
                n += handle(parts[0][1], uid) is not None
                conn.store(num, "+FLAGS", "\\Seen")
            except Exception:  # noqa: BLE001 - tek bozuk e-posta döngüyü durdurmasın; okunmamış kalır, sonraki turda yeniden denenir
                log.exception("e-posta işlenemedi")
    finally:
        try:
            conn.logout()
        except (imaplib.IMAP4.error, OSError):
            pass
    return n


def loop():
    while True:
        try:
            poll_once()
        except Exception:  # noqa: BLE001
            log.exception("gelen kutusu okunamadı")
        time.sleep(max(15, int(os.getenv("IMAP_EVERY", "60"))))


def start():
    if enabled():
        threading.Thread(target=loop, daemon=True, name="inbox").start()
