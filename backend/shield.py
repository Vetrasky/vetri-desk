"""Uygulama içi güvenlik duvarı: IP başına istek sınırı, otomatik yasak, gövde boyutu sınırı.
Tek süreçte bellekte çalışır (yeniden başlatınca sıfırlanır). Sunucu güvenlik duvarının yerini tutmaz, onu tamamlar."""
import os
import re
import time
from collections import defaultdict, deque

from starlette.requests import Request
from starlette.responses import JSONResponse

from . import guard

RPM = int(os.getenv("SHIELD_RPM", "1200"))         # IP başına dakikada API isteği
BAN_FAILS, BAN_WINDOW, BAN_SECONDS = 40, 600, 900  # 10 dakikada 40 başarısız giriş denemesi: 15 dakika yasak
JSON_LIMIT, UPLOAD_LIMIT, FILE_LIMIT = 1 << 20, 16 << 20, 6 << 20
FILE_UP = re.compile(r"^/api/c/[^/]+/chat/[^/]+/file$")  # müşteri dosya eki
UPLOADS = ("/api/docs", "/api/orders/import", "/api/transcribe", "/api/image")
AUTH = re.compile(r"^/api/(login|register|forgot|reset|c/[^/]+/(login|otp|otp/verify))$")

_reqs, _fails, _bans = defaultdict(deque), defaultdict(deque), {}


def reset():
    _reqs.clear(), _fails.clear(), _bans.clear()


def _recent(store, key, window, now):
    if len(store) > 20000:  # bellek sınırı: pencere dışında kalan eski kayıtları at
        for k in [k for k, v in store.items() if not v or v[-1] < now - window]:
            del store[k]
    q = store[key]
    while q and q[0] < now - window:
        q.popleft()
    return q


class Shield:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        path, now, client = scope["path"], time.time(), guard.ip(Request(scope))
        if _bans.get(client, 0) > now:
            return await self._reject(send, 429, "Çok fazla hatalı deneme. Biraz sonra tekrar dene.", int(_bans[client] - now) + 1)
        if path.startswith("/api/") and path != "/api/health":
            q = _recent(_reqs, client, 60, now)
            if len(q) >= RPM:
                return await self._reject(send, 429, "Çok fazla istek. Biraz yavaşla.", 30)
            q.append(now)
        limit = UPLOAD_LIMIT if path in UPLOADS else FILE_LIMIT if FILE_UP.match(path) else JSON_LIMIT
        length = dict(scope["headers"]).get(b"content-length", b"")
        if length.isdigit() and int(length) > limit:
            return await self._reject(send, 413, "İstek çok büyük.")
        state = {"status": 0, "total": 0, "big": False}

        async def guarded_receive():
            m = await receive()
            if m["type"] == "http.request":
                state["total"] += len(m.get("body", b""))
                if state["total"] > limit:  # fazlası okunmaz; uygulama kesik gövdeyle biter, cevabı aşağıda 413 ile değiştirilir
                    state["big"] = True
                    return {"type": "http.request", "body": b"", "more_body": False}
            return m

        async def watching_send(m):
            if state["big"]:
                if m["type"] == "http.response.start":
                    state["status"] = 413
                    await self._reject(send, 413, "İstek çok büyük.")
                return
            if m["type"] == "http.response.start":
                state["status"] = m["status"]
            await send(m)

        await self.app(scope, guarded_receive, watching_send)
        if scope["method"] == "POST" and AUTH.match(path) and state["status"] in (401, 403, 429):
            q = _recent(_fails, client, BAN_WINDOW, now)
            q.append(now)
            if len(q) >= BAN_FAILS:
                _bans[client] = now + BAN_SECONDS
                q.clear()

    @staticmethod
    async def _reject(send, status, detail, retry=None):
        headers = {"Retry-After": str(retry)} if retry else None
        await JSONResponse({"detail": detail}, status_code=status, headers=headers)({"type": "http"}, None, send)
