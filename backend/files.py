"""Müşteri dosya ekleri (fotoğraf, PDF). Tür, istemcinin beyanına değil dosyanın içeriğine bakılarak belirlenir.
Dosyalar veritabanında tutulur: yedeğe kendiliğinden girer, dosya yolu saldırısı olmaz."""
import os
import re
import time

from fastapi import HTTPException

from . import db

MAX_FILE = 5 << 20
PER_OWNER = 10  # bir sohbette (e-postada: bir ticket'ta) en çok dosya
LOOSE_MAX, LOOSE_HOURS = 50 << 20, 24  # henüz ticket'a bağlanmamış (anonim sohbet) dosyalar: ayrı küçük kota, süreli
EXT = {"image/png": (".png",), "image/jpeg": (".jpg", ".jpeg"), "image/webp": (".webp",), "application/pdf": (".pdf",)}


def sniff(data):
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data.startswith(b"%PDF-"):
        return "application/pdf"
    return None


def clean_name(name, mime):
    name = re.sub(r"[^\w .()-]", "_", re.split(r"[/\\]", name or "")[-1]).strip(" .") or "ek"
    stem, ext = os.path.splitext(name)
    return stem[:80] + (ext if ext.lower() in EXT[mime] else EXT[mime][0])


def store(uid, data, name, chat_id=None, ticket_id=None):
    """Kaydeder ve temizlenmiş dosya adını döndürür."""
    if len(data) > MAX_FILE:
        raise HTTPException(413, "Dosya 5 MB'tan büyük olamaz.")
    mime = sniff(data)
    if not mime:
        raise HTTPException(415, "Yalnızca PNG, JPG, WEBP veya PDF yüklenebilir.")
    col, owner = ("chat_id", chat_id) if chat_id else ("ticket_id", ticket_id)
    name, now = clean_name(name, mime), time.time()
    with db.tx(immediate=True) as t:  # sayım ve ekleme tek işlemde: paralel yüklemeler sınırları aşamaz
        if db.IS_PG:
            t.query("SELECT pg_advisory_xact_lock(?)", 7_000_000 + uid)
        t.run("DELETE FROM files WHERE user_id=? AND ticket_id IS NULL AND ts<?", uid, now - LOOSE_HOURS * 3600)
        if t.query(f"SELECT COUNT(*) AS n FROM files WHERE user_id=? AND {col}=?", uid, owner)[0]["n"] >= PER_OWNER:
            raise HTTPException(409, f"En fazla {PER_OWNER} dosya eklenebilir.")
        total = "SELECT COALESCE(SUM(size),0) AS n FROM files WHERE user_id=?"
        full = t.query(total, uid)[0]["n"] + len(data) > int(os.getenv("FILES_MAX_MB", "500")) * (1 << 20)
        if full or (ticket_id is None and t.query(total + " AND ticket_id IS NULL", uid)[0]["n"] + len(data) > LOOSE_MAX):
            raise HTTPException(409, "Dosya alanı dolu, şu an dosya eklenemiyor.")
        t.run("INSERT INTO files(user_id,ticket_id,chat_id,name,mime,size,data,ts) VALUES(?,?,?,?,?,?,?,?)",
              uid, ticket_id, chat_id, name, mime, len(data), data, now)
    return name
