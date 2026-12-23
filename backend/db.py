"""Veritabanı: varsayılan SQLite (tek dosya); DATABASE_URL=postgresql://... verilirse PostgreSQL.
Sorgular SQLite söz diziminde yazılır (? yer tutucu, COLLATE NOCASE); PostgreSQL'e çalışırken çevrilir."""
import os
import re
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path

URL = os.getenv("DATABASE_URL", "")
IS_PG = URL.startswith(("postgres://", "postgresql://"))
PATH = os.getenv("DB_PATH", str(Path(__file__).resolve().parent.parent / "data.db"))
ID_TABLES = {"users", "docs", "tickets", "orders", "chats", "chat_msgs", "audit", "notes", "otps", "canned", "apikeys", "webhooks", "messages", "files", "articles"}  # id sütunlu tablolar
INT64 = 2 ** 63 - 1

if IS_PG:
    import psycopg
    from psycopg.rows import dict_row
    from psycopg_pool import ConnectionPool

    IntegrityError = psycopg.IntegrityError
    _pool = None
else:
    IntegrityError = sqlite3.IntegrityError

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
  id INTEGER PRIMARY KEY, username TEXT UNIQUE NOT NULL, salt BLOB NOT NULL, pw BLOB NOT NULL,
  portal TEXT, apikey TEXT, org INTEGER, role TEXT NOT NULL DEFAULT 'admin');
CREATE TABLE IF NOT EXISTS sessions(
  token TEXT PRIMARY KEY, user_id INTEGER NOT NULL, expires REAL NOT NULL);
CREATE TABLE IF NOT EXISTS sso_states(
  state TEXT PRIMARY KEY, nonce TEXT NOT NULL, verifier TEXT NOT NULL, user_id INTEGER, expires REAL NOT NULL);
CREATE TABLE IF NOT EXISTS sso_links(
  identity TEXT PRIMARY KEY, user_id INTEGER UNIQUE NOT NULL);
CREATE TABLE IF NOT EXISTS docs(
  id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, name TEXT NOT NULL, content TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS tickets(
  id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, message TEXT NOT NULL,
  title TEXT NOT NULL, summary TEXT NOT NULL, category TEXT NOT NULL,
  urgency TEXT NOT NULL, sentiment TEXT NOT NULL, topic TEXT NOT NULL,
  draft TEXT NOT NULL, confidence INTEGER NOT NULL, needs_human INTEGER NOT NULL,
  sources TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'acik',
  created REAL NOT NULL, due REAL NOT NULL, resolved REAL, reply TEXT, action TEXT,
  chat_id INTEGER, customer TEXT NOT NULL DEFAULT '', email TEXT NOT NULL DEFAULT '', assignee INTEGER, rating INTEGER);
CREATE TABLE IF NOT EXISTS orders(
  id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, no TEXT NOT NULL, customer TEXT NOT NULL,
  email TEXT NOT NULL DEFAULT '', product TEXT NOT NULL, status TEXT NOT NULL, amount INTEGER NOT NULL,
  refunded INTEGER NOT NULL DEFAULT 0, voucher INTEGER NOT NULL DEFAULT 0, UNIQUE(user_id, no));
CREATE TABLE IF NOT EXISTS chats(
  id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, key TEXT UNIQUE NOT NULL,
  email TEXT NOT NULL DEFAULT '', customer TEXT NOT NULL DEFAULT '', ticket_id INTEGER, created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS chat_msgs(
  id INTEGER PRIMARY KEY, chat_id INTEGER NOT NULL, role TEXT NOT NULL, text TEXT NOT NULL, created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS cust_sessions(
  token TEXT PRIMARY KEY, user_id INTEGER NOT NULL, email TEXT NOT NULL, customer TEXT NOT NULL, expires REAL NOT NULL);
CREATE TABLE IF NOT EXISTS audit(
  id INTEGER PRIMARY KEY, org INTEGER NOT NULL, actor TEXT NOT NULL, action TEXT NOT NULL, detail TEXT NOT NULL DEFAULT '', ts REAL NOT NULL);
CREATE INDEX IF NOT EXISTS audit_org ON audit(org, id);
CREATE TABLE IF NOT EXISTS notes(
  id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, ticket_id INTEGER NOT NULL, author TEXT NOT NULL, text TEXT NOT NULL, ts REAL NOT NULL);
CREATE INDEX IF NOT EXISTS notes_ticket ON notes(ticket_id);
CREATE TABLE IF NOT EXISTS otps(
  id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, email TEXT NOT NULL, code TEXT NOT NULL, expires REAL NOT NULL, tries INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS messages(
  id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, ticket_id INTEGER NOT NULL, sender TEXT NOT NULL,
  author TEXT NOT NULL DEFAULT '', text TEXT NOT NULL, ts REAL NOT NULL);
CREATE INDEX IF NOT EXISTS messages_ticket ON messages(ticket_id);
CREATE TABLE IF NOT EXISTS files(
  id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, ticket_id INTEGER, chat_id INTEGER, name TEXT NOT NULL,
  mime TEXT NOT NULL, size INTEGER NOT NULL, data BLOB NOT NULL, ts REAL NOT NULL);
CREATE INDEX IF NOT EXISTS files_ticket ON files(ticket_id);
CREATE INDEX IF NOT EXISTS files_chat ON files(chat_id);
CREATE TABLE IF NOT EXISTS articles(
  id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, title TEXT NOT NULL, body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS inbox(
  msgid TEXT PRIMARY KEY, user_id INTEGER NOT NULL, ts REAL NOT NULL);
CREATE TABLE IF NOT EXISTS apikeys(
  id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, name TEXT NOT NULL, digest TEXT UNIQUE NOT NULL,
  prefix TEXT NOT NULL, scope TEXT NOT NULL, created REAL NOT NULL, last_used REAL);
CREATE TABLE IF NOT EXISTS webhooks(
  id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, url TEXT NOT NULL, secret TEXT NOT NULL,
  fails INTEGER NOT NULL DEFAULT 0, last_status TEXT, last_at REAL);
CREATE TABLE IF NOT EXISTS canned(
  id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, title TEXT NOT NULL, text TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS resets(
  token TEXT PRIMARY KEY, user_id INTEGER NOT NULL, expires REAL NOT NULL);
CREATE TABLE IF NOT EXISTS settings(
  user_id INTEGER PRIMARY KEY, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS hits(key TEXT NOT NULL, ts REAL NOT NULL);
CREATE INDEX IF NOT EXISTS hits_key ON hits(key, ts);
CREATE INDEX IF NOT EXISTS msgs_chat ON chat_msgs(chat_id);
"""

# Eski data.db dosyalarına sonradan eklenen sütunlar
COLUMNS = (
    ("users", "portal", "TEXT"), ("users", "apikey", "TEXT"),
    ("users", "totp", "TEXT"), ("users", "totp_new", "TEXT"), ("users", "totp_last", "INTEGER NOT NULL DEFAULT 0"),
    ("users", "recovery", "TEXT NOT NULL DEFAULT '[]'"),
    ("sessions", "sso", "INTEGER NOT NULL DEFAULT 0"), ("users", "email", "TEXT"), ("users", "org", "INTEGER"), ("users", "role", "TEXT NOT NULL DEFAULT 'admin'"),
    ("orders", "email", "TEXT NOT NULL DEFAULT ''"),
    ("tickets", "action", "TEXT"), ("tickets", "chat_id", "INTEGER"),
    ("tickets", "assignee", "INTEGER"), ("tickets", "missing", "TEXT NOT NULL DEFAULT '[]'"), ("tickets", "overdue_notified", "REAL"), ("tickets", "first_reply", "REAL"), ("tickets", "sla_met", "INTEGER"), ("tickets", "replied_by", "TEXT"), ("tickets", "tags", "TEXT NOT NULL DEFAULT ''"), ("users", "notify", "INTEGER NOT NULL DEFAULT 1"), ("tickets", "merged_into", "INTEGER"), ("tickets", "rating", "INTEGER"),
    ("tickets", "customer", "TEXT NOT NULL DEFAULT ''"), ("tickets", "email", "TEXT NOT NULL DEFAULT ''"),
)


# sütunlar eklendikten sonra kurulur (eski veritabanlarında sütun henüz yoktur)
INDEXES = ("CREATE INDEX IF NOT EXISTS tickets_queue ON tickets(user_id, status, urgency, due)",
           "CREATE INDEX IF NOT EXISTS tickets_email ON tickets(user_id, email)",
           "CREATE INDEX IF NOT EXISTS tickets_created ON tickets(user_id, created)")


def fold(s):
    """Aramada büyük/küçük harf ve Türkçe I/İ/ı farkını yok sayar (SQL'de vfold)."""
    return (s or "").replace("İ", "i").replace("I", "i").replace("ı", "i").lower()


def connect():
    """Yalnızca SQLite (testler ve geçiş aracı için)."""
    con = sqlite3.connect(PATH, timeout=10)
    con.row_factory = sqlite3.Row
    con.create_function("vfold", 1, fold, deterministic=True)
    return con


def _pool_get():
    global _pool
    if _pool is None:
        _pool = ConnectionPool(URL, min_size=1, max_size=int(os.getenv("DB_POOL", "10")), kwargs={"row_factory": dict_row}, open=True)
    return _pool


_NOCASE = re.compile(r"(\w+(?:\.\w+)?)=\? COLLATE NOCASE")
_PARAM = re.compile(r"\?(\d+)?")


def _clean(a):
    if isinstance(a, bool):
        return int(a)
    if isinstance(a, int) and abs(a) > INT64:
        return -1  # sığmayan sayı hiçbir kayıtla eşleşmez; veritabanı hatası (500) yerine "bulunamadı" olur
    if isinstance(a, str):
        return a.replace("\x00", "")  # PostgreSQL metin alanlarında NUL kabul etmez
    return a


def _pg(sql, args):
    """SQLite söz dizimini PostgreSQL'e çevirir: ?, ?N yer tutucuları ve COLLATE NOCASE."""
    sql = _NOCASE.sub(r"lower(\1)=lower(?)", sql).replace("%", "%%")
    out, i = [], 0

    def sub(m):
        nonlocal i
        if m.group(1):
            out.append(args[int(m.group(1)) - 1])
        else:
            out.append(args[i])
            i += 1
        return "%s"
    return _PARAM.sub(sub, sql), out


class Tx:
    """Tek işlem içinde sorgu çalıştırır (query / run); with db.tx() as t: ... biçiminde kullanılır."""

    def __init__(self, con):
        self.con = con

    def _exec(self, sql, args):
        args = [_clean(a) for a in args]
        if IS_PG:
            sql, args = _pg(sql, args)
            return self.con.execute(sql, args)
        return self.con.execute(sql.replace(" FOR UPDATE", ""), args)  # SQLite satır kilidi bilmez; BEGIN IMMEDIATE tüm yazmayı kilitler

    def query(self, sql, *args):
        return [dict(r) for r in self._exec(sql, args).fetchall()]

    def run(self, sql, *args):
        """INSERT için yeni satırın id'sini, diğerleri için etkilenen satır sayısını verir."""
        insert = sql.lstrip().upper().startswith("INSERT")
        if insert and IS_PG:
            table = re.match(r"\s*INSERT\s+INTO\s+(\w+)", sql, re.I).group(1)
            if table in ID_TABLES:
                return self._exec(sql + " RETURNING id", args).fetchone()["id"]
        cur = self._exec(sql, args)
        return cur.lastrowid if insert and not IS_PG else cur.rowcount


@contextmanager
def tx(immediate=False):
    """Bir işlem: hata olursa tamamı geri alınır. immediate=True SQLite'ta yazma kilidini baştan alır (PostgreSQL'de FOR UPDATE kullan)."""
    if IS_PG:
        with _pool_get().connection() as con:
            yield Tx(con)
    else:
        with closing(connect()) as con, con:
            if immediate:
                con.execute("BEGIN IMMEDIATE")
            yield Tx(con)


def init():
    with tx() as t:
        if IS_PG:
            t.con.execute("SELECT pg_advisory_xact_lock(7001)")  # birden çok süreç aynı anda kurulum yapmasın
            t.con.execute(re.sub(r"\bBLOB\b", "BYTEA", re.sub(r"\bREAL\b", "DOUBLE PRECISION", SCHEMA.replace("INTEGER PRIMARY KEY", "BIGSERIAL PRIMARY KEY"))))
            for table, col, decl in COLUMNS:
                t.con.execute(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {col} {decl}")
            t.con.execute("CREATE OR REPLACE FUNCTION vfold(s text) RETURNS text LANGUAGE sql IMMUTABLE AS "
                          "$$ SELECT lower(translate(s, 'İIı', 'iii')) $$")
        else:
            t.con.executescript(SCHEMA)
            for table, col, decl in COLUMNS:
                if col not in [r["name"] for r in t.con.execute(f"PRAGMA table_info({table})")]:
                    t.con.execute(f"ALTER TABLE {table} ADD COLUMN {col} {decl}")
        for sql in INDEXES:
            t.con.execute(sql)


def query(sql, *args):
    with tx() as t:
        return t.query(sql, *args)


def run(sql, *args):
    with tx() as t:
        return t.run(sql, *args)
