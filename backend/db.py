"""SQLite: tablolar ve iki küçük yardımcı."""
import os
import sqlite3
from contextlib import closing
from pathlib import Path

PATH = os.getenv("DB_PATH", str(Path(__file__).resolve().parent.parent / "data.db"))

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
  id INTEGER PRIMARY KEY, username TEXT UNIQUE NOT NULL, salt BLOB NOT NULL, pw BLOB NOT NULL,
  portal TEXT, apikey TEXT, org INTEGER, role TEXT NOT NULL DEFAULT 'admin');
CREATE TABLE IF NOT EXISTS sessions(
  token TEXT PRIMARY KEY, user_id INTEGER NOT NULL, expires REAL NOT NULL);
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
CREATE TABLE IF NOT EXISTS hits(key TEXT NOT NULL, ts REAL NOT NULL);
CREATE INDEX IF NOT EXISTS hits_key ON hits(key, ts);
CREATE INDEX IF NOT EXISTS msgs_chat ON chat_msgs(chat_id);
"""

# Eski data.db dosyalarına sonradan eklenen sütunlar
COLUMNS = (
    ("users", "portal", "TEXT"), ("users", "apikey", "TEXT"),
    ("users", "totp", "TEXT"), ("users", "totp_new", "TEXT"), ("users", "totp_last", "INTEGER NOT NULL DEFAULT 0"),
    ("users", "recovery", "TEXT NOT NULL DEFAULT '[]'"),
    ("users", "org", "INTEGER"), ("users", "role", "TEXT NOT NULL DEFAULT 'admin'"),
    ("orders", "email", "TEXT NOT NULL DEFAULT ''"),
    ("tickets", "action", "TEXT"), ("tickets", "chat_id", "INTEGER"),
    ("tickets", "assignee", "INTEGER"), ("tickets", "rating", "INTEGER"),
    ("tickets", "customer", "TEXT NOT NULL DEFAULT ''"), ("tickets", "email", "TEXT NOT NULL DEFAULT ''"),
)


def connect():
    con = sqlite3.connect(PATH, timeout=10)
    con.row_factory = sqlite3.Row
    return con


def init():
    with closing(connect()) as con:
        con.executescript(SCHEMA)
        for table, col, decl in COLUMNS:
            if col not in [r["name"] for r in con.execute(f"PRAGMA table_info({table})")]:
                con.execute(f"ALTER TABLE {table} ADD COLUMN {col} {decl}")
        con.commit()


def query(sql, *args):
    with closing(connect()) as con:
        return [dict(r) for r in con.execute(sql, args)]


def run(sql, *args):
    with closing(connect()) as con, con:
        cur = con.execute(sql, args)
        return cur.lastrowid if sql.lstrip().upper().startswith("INSERT") else cur.rowcount
