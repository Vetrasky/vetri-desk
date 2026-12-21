"""Giden webhook'lar: ticket olaylarını imzalı JSON olarak işletmenin adresine yollar (Slack, Zapier, kendi sistemi).
SSRF koruması: yalnızca genel (public) IP'lere gidilir; adres bir kez çözülür ve bağlantı o IP'ye kurulur."""
import hashlib
import hmac
import ipaddress
import json
import os
import socket
import time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit

import httpx

from . import db

EVENTS = ("ticket.created", "ticket.resolved", "ticket.closed", "ticket.overdue")
DELAYS = (1, 5)  # başarısız denemeler arası bekleme (sn); 3 deneme
MAX_HOOKS = 10
POOL = ThreadPoolExecutor(4)
LABEL = {"ticket.created": "Yeni ticket", "ticket.resolved": "Ticket yanıtlandı", "ticket.closed": "Ticket kapatıldı", "ticket.overdue": "SLA aşıldı"}
URG = {"kritik": "Kritik", "yuksek": "Yüksek", "orta": "Orta", "dusuk": "Düşük"}


def _dev():
    return os.getenv("WEBHOOK_ALLOW_PRIVATE") == "1"  # yalnızca geliştirme: http ve yerel adresler


def resolve(url):
    """(ip, host, port, https, yol) ya da ValueError. Her bağlantıdan önce çağrılır."""
    p = urlsplit(url)
    if p.scheme not in (("https", "http") if _dev() else ("https",)) or not p.hostname or p.username or p.password:
        raise ValueError("Adres https:// ile başlamalı (kullanıcı adı/şifre içermemeli).")
    port = p.port or (443 if p.scheme == "https" else 80)
    try:
        infos = socket.getaddrinfo(p.hostname, port, type=socket.SOCK_STREAM)
    except OSError:
        raise ValueError("Adres çözülemedi.")
    ips = []
    for info in infos:
        ip = ipaddress.ip_address(info[4][0].split("%")[0])
        ip = getattr(ip, "ipv4_mapped", None) or ip
        if not (ip.is_global or _dev()):
            raise ValueError("Yerel/özel ağ adreslerine webhook gönderilemez.")
        ips.append(ip)
    if not ips:
        raise ValueError("Adres çözülemedi.")
    return str(ips[0]), p.hostname, port, p.scheme == "https", (p.path or "/") + (f"?{p.query}" if p.query else "")


def _post(hook, body, event, ts):
    ip, host, port, https, path = resolve(hook["url"])
    sig = hmac.new(hook["secret"].encode(), f"{ts}.".encode() + body, hashlib.sha256).hexdigest()
    netloc = f"[{ip}]" if ":" in ip else ip
    url = f"{'https' if https else 'http'}://{netloc}:{port}{path}"
    headers = {"Content-Type": "application/json", "Host": f"{host}:{port}", "User-Agent": "vetri-desk",
               "X-Vetri-Event": event, "X-Vetri-Timestamp": ts, "X-Vetri-Signature": f"sha256={sig}"}
    with httpx.Client(timeout=5, follow_redirects=False) as c:
        return c.post(url, content=body, headers=headers, extensions={"sni_hostname": host}).status_code


def deliver(hook, event, payload):
    """Yollar ve sonucu kaydeder. Dönen değer: durum metni (ör. '200' ya da 'ConnectError')."""
    body = json.dumps(payload, ensure_ascii=False).encode()
    status = ""
    for attempt in range(len(DELAYS) + 1):
        try:
            code = _post(hook, body, event, str(int(time.time())))
            status = str(code)
            if code < 300:
                break
        except ValueError as e:
            status = str(e)
            break  # adres geçersiz: tekrar denemenin anlamı yok
        except (httpx.HTTPError, OSError) as e:
            status = type(e).__name__
        if attempt < len(DELAYS):
            time.sleep(DELAYS[attempt])
    ok = status.isdigit() and int(status) < 300
    db.run("UPDATE webhooks SET last_status=?, last_at=?, fails=" + ("0" if ok else "fails+1") + " WHERE id=?", status[:100], time.time(), hook["id"])
    return status


def payload(uid, event, tid):
    rows = db.query("SELECT t.*, (SELECT username FROM users WHERE id=t.assignee) AS assignee_name FROM tickets t WHERE t.id=? AND t.user_id=?", tid, uid)
    if not rows:
        return None
    t = rows[0]
    info = {k: t[k] for k in ("id", "title", "summary", "category", "urgency", "sentiment", "status", "created", "due", "resolved", "email")}
    info["assignee"] = t["assignee_name"]
    return {"event": event, "ts": time.time(), "text": f"[{LABEL[event]}] #{t['id']} {t['title']} — {URG[t['urgency']]}", "ticket": info}


def emit(uid, event, tid):
    """Olayı abone webhook'lara arka planda yollar; hata asıl işlemi etkilemez."""
    try:
        hooks = db.query("SELECT * FROM webhooks WHERE user_id=? AND fails<20", uid)
        data = payload(uid, event, tid) if hooks else None
        for h in hooks if data else ():
            POOL.submit(deliver, h, event, data)
    except Exception:  # noqa: BLE001 - webhook sorunu ticket akışını bozmasın
        pass
