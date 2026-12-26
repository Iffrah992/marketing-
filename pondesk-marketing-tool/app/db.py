import json
import sqlite3
import threading
from datetime import datetime, timezone

from .config import DATA

PATH = DATA / "marketing.db"
_lock = threading.RLock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS categories(slug TEXT PRIMARY KEY, name TEXT, url TEXT, synced_at TEXT, id INTEGER,
  parent_id INTEGER, is_industry INTEGER);
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS products(url TEXT PRIMARY KEY, name TEXT, sku TEXT, brand TEXT, price REAL,
  currency TEXT, availability TEXT, description TEXT, image TEXT, detailed INTEGER DEFAULT 0,
  id INTEGER, mpn TEXT);
CREATE TABLE IF NOT EXISTS product_categories(category TEXT, product_url TEXT, UNIQUE(category, product_url));
CREATE INDEX IF NOT EXISTS pc_url ON product_categories(product_url);
CREATE TABLE IF NOT EXISTS research(id INTEGER PRIMARY KEY, strategy TEXT, selection TEXT, label TEXT,
  data TEXT, source TEXT, created_at TEXT, UNIQUE(strategy, selection));
CREATE TABLE IF NOT EXISTS companies(id INTEGER PRIMARY KEY, key TEXT UNIQUE, name TEXT, country TEXT, city TEXT,
  postcode TEXT, website TEXT, industry TEXT, buyer_type TEXT, kind TEXT DEFAULT 'lead', status TEXT DEFAULT 'new',
  size TEXT, pages TEXT, notes TEXT, follow_up TEXT, enriched_at TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS matches(id INTEGER PRIMARY KEY, company_id INTEGER, research_id INTEGER, reason TEXT,
  evidence TEXT, source_urls TEXT, verified INTEGER, score INTEGER, rating TEXT, explanation TEXT, created_at TEXT,
  UNIQUE(company_id, research_id));
CREATE TABLE IF NOT EXISTS contacts(id INTEGER PRIMARY KEY, company_id INTEGER, name TEXT, title TEXT, email TEXT,
  phone TEXT, phone_type TEXT, whatsapp TEXT, email_status TEXT, email_note TEXT, generic INTEGER,
  relevance INTEGER, approved INTEGER DEFAULT 0, source_url TEXT, created_at TEXT, UNIQUE(company_id, email, phone));
CREATE TABLE IF NOT EXISTS messages(id INTEGER PRIMARY KEY, company_id INTEGER, contact_id INTEGER, research_id INTEGER,
  channel TEXT, subject TEXT, body TEXT, status TEXT DEFAULT 'draft', message_id TEXT, error TEXT,
  approved_at TEXT, sent_at TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS activities(id INTEGER PRIMARY KEY, company_id INTEGER, type TEXT, outcome TEXT,
  note TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS suppression(value TEXT PRIMARY KEY, kind TEXT, reason TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS exclusions(value TEXT PRIMARY KEY, reason TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS promotions(id INTEGER PRIMARY KEY, type TEXT, research_id INTEGER, title TEXT, body TEXT,
  terms TEXT, status TEXT DEFAULT 'draft', created_at TEXT);
CREATE TABLE IF NOT EXISTS reports(id INTEGER PRIMARY KEY, type TEXT, title TEXT, body TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS jobs(id INTEGER PRIMARY KEY, kind TEXT, status TEXT, progress TEXT, result TEXT,
  error TEXT, created_at TEXT, finished_at TEXT);
"""


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def connect():
    c = sqlite3.connect(PATH, timeout=30)
    c.row_factory = sqlite3.Row
    return c


def init():
    with _lock:
        c = connect()
        c.execute("PRAGMA journal_mode=WAL")
        c.executescript(SCHEMA)
        c.execute("UPDATE jobs SET status='failed', error='server restarted' WHERE status='running'")
        c.execute("UPDATE research SET source='built-in rules' WHERE source LIKE '%still working%'")
        c.commit()
        c.close()


def q(sql, *args):
    c = connect()
    try:
        return [dict(r) for r in c.execute(sql, args).fetchall()]
    finally:
        c.close()


def one(sql, *args):
    rows = q(sql, *args)
    return rows[0] if rows else None


def run(sql, *args):
    """Write; returns lastrowid when a row was inserted, else 0."""
    with _lock:
        c = connect()
        try:
            cur = c.execute(sql, args)
            c.commit()
            return cur.lastrowid if cur.rowcount else 0
        finally:
            c.close()


def insert(table, ignore=False, **values):
    cols = ",".join(values)
    marks = ",".join("?" * len(values))
    vals = [json.dumps(v) if isinstance(v, (dict, list)) else v for v in values.values()]
    return run(f"INSERT {'OR IGNORE ' if ignore else ''}INTO {table}({cols}) VALUES({marks})", *vals)
