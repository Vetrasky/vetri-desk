"""Eski SQLite dosyasını PostgreSQL'e kopyalar: DATABASE_URL=postgresql://... python -m backend.sqlite_to_postgres data.db"""
import sqlite3
import sys

from backend import db

TABLES = ("users", "sessions", "docs", "tickets", "orders", "chats", "chat_msgs", "cust_sessions", "audit", "notes", "otps", "settings", "canned", "apikeys", "webhooks", "sso_links", "messages", "files", "articles")


def copy(path):
    if not db.IS_PG:
        sys.exit("DATABASE_URL ayarlı değil (postgresql://...).")
    db.init()
    src = sqlite3.connect(path)
    src.row_factory = sqlite3.Row
    have = {r[0] for r in src.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    counts = {}
    with db.tx() as t:
        t.con.execute("LOCK TABLE users IN EXCLUSIVE MODE")
        if t.query("SELECT 1 FROM users LIMIT 1"):
            sys.exit("Hedef veritabanı boş değil; kopyalama iptal.")
        for table in TABLES:
            if table not in have:
                continue
            dst = {r["column_name"] for r in t.query("SELECT column_name FROM information_schema.columns WHERE table_name=?", table)}
            rows = src.execute(f"SELECT * FROM {table}").fetchall()
            cols = [c for c in (rows[0].keys() if rows else []) if c in dst]
            for r in rows:
                t.run(f"INSERT INTO {table}({','.join(cols)}) VALUES({','.join('?' * len(cols))})", *[r[c] for c in cols])
            if table in db.ID_TABLES:
                t.con.execute(f"SELECT setval(pg_get_serial_sequence('{table}','id'), COALESCE(MAX(id),1), MAX(id) IS NOT NULL) FROM {table}")
            counts[table] = len(rows)
    return counts


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    for k, v in copy(sys.argv[1]).items():
        print(f"{k}: {v} satır")
