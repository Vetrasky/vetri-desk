"""İki adımlı doğrulama: RFC 6238 TOTP (SHA-1, 6 hane, 30 sn). Google Authenticator, Microsoft Authenticator, Authy vb. ile uyumlu."""
import base64
import hmac
import re
import secrets
import struct
import time
import hashlib


def step():
    return int(time.time() // 30)


def new_secret():
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")


def code(secret, n):
    key = base64.b32decode(secret + "=" * (-len(secret) % 8))
    h = hmac.new(key, struct.pack(">Q", n), hashlib.sha1).digest()
    o = h[-1] & 15
    return f"{(struct.unpack('>I', h[o:o + 4])[0] & 0x7FFFFFFF) % 10 ** 6:06d}"


def check(secret, given, last):
    """Kod geçerliyse kullanılan adımı verir. Adım `last`'tan büyük olmalı: aynı kod ikinci kez geçmez."""
    if not re.fullmatch(r"\d{6}", given or ""):
        return None
    now, hit = step(), None
    for n in (now - 1, now, now + 1):  # telefon saati birkaç saniye şaşabilir
        if n > last and hmac.compare_digest(code(secret, n), given):
            hit = n
    return hit


def recovery_codes():
    return [f"{secrets.token_hex(2)}-{secrets.token_hex(2)}" for _ in range(8)]
