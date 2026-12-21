"""Kurumsal giriş (OpenID Connect, authorization code + PKCE): Google, Microsoft Entra, Okta, Keycloak...
Hesaplar kimlik sağlayıcıdaki sabit kimliğe (iss + sub) bağlanır; e-posta ile eşleştirme yapılmaz.
id_token doğrudan token uç noktasından TLS ile alındığı için imzası ayrıca doğrulanmaz (OIDC Core 3.1.3.7)."""
import base64
import hashlib
import json
import os
import secrets
import time
from urllib.parse import urlencode, urlsplit

import httpx

from . import core, db

_disco = {"at": 0.0, "doc": None}


def enabled():
    return all(os.getenv(k) for k in ("OIDC_ISSUER", "OIDC_CLIENT_ID", "OIDC_CLIENT_SECRET", "PUBLIC_URL"))


def name():
    return os.getenv("OIDC_NAME", "Kurumsal giriş") if enabled() else ""


def redirect_uri():
    return os.environ["PUBLIC_URL"].rstrip("/") + "/api/sso/callback"


def _get(url):
    r = httpx.get(url, timeout=5, follow_redirects=False)
    r.raise_for_status()
    return r.json()


def _post(url, data):
    r = httpx.post(url, data=data, timeout=8, follow_redirects=False)
    r.raise_for_status()
    return r.json()


def discovery():
    if _disco["doc"] is None or time.time() - _disco["at"] > 3600:
        issuer = os.environ["OIDC_ISSUER"].rstrip("/")
        doc = _get(issuer + "/.well-known/openid-configuration")
        if doc.get("issuer", "").rstrip("/") != issuer:
            raise ValueError("issuer uyuşmuyor")
        for k in ("authorization_endpoint", "token_endpoint"):
            if urlsplit(doc.get(k, "")).scheme != "https":
                raise ValueError(f"{k} https değil")
        _disco.update(at=time.time(), doc=doc)
    return _disco["doc"]


def begin(user_id=None):
    """Kimlik sağlayıcıya yönlendirecek adres. user_id doluysa mevcut hesaba bağlama akışıdır."""
    state, nonce, verifier = (secrets.token_urlsafe(32) for _ in range(3))
    db.run("DELETE FROM sso_states WHERE expires<?", time.time())
    db.run("INSERT INTO sso_states VALUES(?,?,?,?,?)", core.digest(state), nonce, verifier, user_id, time.time() + 600)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    q = urlencode({"response_type": "code", "client_id": os.environ["OIDC_CLIENT_ID"], "redirect_uri": redirect_uri(), "scope": "openid",
                   "state": state, "nonce": nonce, "code_challenge": challenge, "code_challenge_method": "S256"})
    return discovery()["authorization_endpoint"] + ("&" if "?" in discovery()["authorization_endpoint"] else "?") + q


def finish(code, state):
    """(kimlik, bağlanacak_kullanıcı_id | None) döndürür; geçersizse ValueError."""
    rows = db.query("SELECT * FROM sso_states WHERE state=? AND expires>?", core.digest(state), time.time())
    if not rows or not db.run("DELETE FROM sso_states WHERE state=?", core.digest(state)):  # tek kullanımlık, yarışta da
        raise ValueError("durum geçersiz")
    s = rows[0]
    try:
        tok = _post(discovery()["token_endpoint"], {
            "grant_type": "authorization_code", "code": code, "redirect_uri": redirect_uri(), "client_id": os.environ["OIDC_CLIENT_ID"],
            "client_secret": os.environ["OIDC_CLIENT_SECRET"], "code_verifier": s["verifier"]})
        part = tok["id_token"].split(".")[1]
        claims = json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))
    except (httpx.HTTPError, KeyError, IndexError, ValueError):
        raise ValueError("token alınamadı")
    aud = claims.get("aud")
    if (claims.get("iss", "").rstrip("/") != discovery()["issuer"].rstrip("/") or os.environ["OIDC_CLIENT_ID"] not in ([aud] if isinstance(aud, str) else aud or [])
            or not isinstance(claims.get("exp"), (int, float)) or claims["exp"] < time.time() or claims.get("nonce") != s["nonce"] or not claims.get("sub")):
        raise ValueError("id_token geçersiz")
    return f"{claims['iss'].rstrip('/')}|{claims['sub']}", s["user_id"]
