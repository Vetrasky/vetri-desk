"""SLA bekçisi: süresi dolan açık ticket'ları bulur, yöneticilere e-posta atar ve ticket.overdue webhook'u yollar."""
import logging
import os
import threading
import time

from . import core, db, mail, webhooks

log = logging.getLogger("vetri.sla")
MAX_LINES = 20


def notify(uid, tickets):
    admins = db.query("SELECT DISTINCT email FROM users WHERE (id=? OR org=?) AND role='admin' AND email IS NOT NULL AND email!=''", uid, uid)
    if not admins or not mail.enabled():
        return
    lines = [f"#{t['id']} {t['title']} ({core.URG_TR[t['urgency']]})" for t in tickets[:MAX_LINES]]
    more = f"\n… ve {len(tickets) - MAX_LINES} ticket daha" if len(tickets) > MAX_LINES else ""
    body = "SLA süresi dolan açık ticket'lar:\n\n" + "\n".join(lines) + more + "\n\nPanelden yanıtla ya da kapat."
    for a in admins:
        try:
            mail.send(a["email"], f"SLA aşıldı: {len(tickets)} ticket", body)
        except Exception:  # noqa: BLE001 - bir adrese gitmemesi diğerlerini engellemesin
            log.exception("SLA e-postası gönderilemedi")


def check_once(now=None):
    """Yeni aşılan ticket sayısını döndürür. Her ticket yalnızca bir kez bildirilir (birden çok süreçte de: atomik işaretleme)."""
    now = now or time.time()
    rows = db.query("SELECT id, user_id, title, urgency FROM tickets WHERE status='acik' AND due<? AND overdue_notified IS NULL ORDER BY due LIMIT 200", now)
    claimed = {}
    for t in rows:
        if db.run("UPDATE tickets SET overdue_notified=? WHERE id=? AND overdue_notified IS NULL", now, t["id"]):
            claimed.setdefault(t["user_id"], []).append(t)
    for uid, tickets in claimed.items():
        for t in tickets:
            webhooks.emit(uid, "ticket.overdue", t["id"])
        notify(uid, tickets)
        core.audit(uid, "sistem", "sla.overdue", f"{len(tickets)} ticket")
    return sum(len(v) for v in claimed.values())


def loop():
    while True:
        try:
            check_once()
        except Exception:  # noqa: BLE001
            log.exception("SLA kontrolü başarısız")
        time.sleep(60)


def start():
    if os.getenv("SLA_WATCH", "1") != "0":
        threading.Thread(target=loop, daemon=True, name="sla").start()
