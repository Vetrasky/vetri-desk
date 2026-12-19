"""Basit hız sınırı: aynı anahtar için pencere içindeki isabetleri sayar."""
import os
import time

from fastapi import HTTPException, Request

from . import db


def ip(request: Request) -> str:
    """PROXY_HOPS=n: önünde n proxy var; sondan n. adres, en yakın proxy'nin gördüğü gerçek istemcidir.
    Soldaki adresleri istemci uydurabilir, bu yüzden onlara güvenilmez."""
    hops = int(os.getenv("PROXY_HOPS", "0") or 0)
    forwarded = request.headers.get("x-forwarded-for", "")
    if hops > 0 and forwarded:
        parts = [p.strip() for p in forwarded.split(",") if p.strip()]
        if len(parts) >= hops:
            return parts[-hops]
    return request.client.host if request.client else "?"


def check(key, limit, window, msg="Çok fazla deneme, biraz sonra tekrar dene."):
    n = db.query("SELECT COUNT(*) n FROM hits WHERE key=? AND ts>?", key, time.time() - window)[0]["n"]
    if n >= limit:
        raise HTTPException(429, msg)


def hit(key):
    now = time.time()
    db.run("INSERT INTO hits VALUES(?,?)", key, now)
    db.run("DELETE FROM hits WHERE ts<?", now - 86400)
