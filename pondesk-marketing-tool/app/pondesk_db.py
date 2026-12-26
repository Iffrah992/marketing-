"""Load the catalogue from a PONDESK database backup (.sql or .zip). Read-only on the backup.

Only categories, brands, product_categories and public product columns are read.
Customer, order, user, cost-price and staff-note data is never touched."""
import html
import io
import re
import zipfile
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from . import config, db

SITE = "https://pondesk.com"
TABLES = {"categories", "brands", "product_categories", "products"}
_HEAD = re.compile(r"insert\s+(?:ignore\s+)?into\s+`(\w+)`\s*(?:\(([^)]*)\))?\s*values\s*", re.I)
_TOKEN = re.compile(r"'((?:[^'\\]|\\.|'')*)'|(NULL)|(-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)|(\()|(\))", re.S)
_ESC = {"0": "\0", "n": "\n", "r": "\r", "t": "\t", "Z": "\x1a", "b": "\b"}


@contextmanager
def _open(path):
    if path.suffix.lower() == ".zip":
        with zipfile.ZipFile(path) as z:
            name = max((i for i in z.infolist() if i.filename.endswith(".sql")), key=lambda i: i.file_size)
            with io.TextIOWrapper(z.open(name), encoding="utf-8", errors="replace") as f:
                yield f, "%04d-%02d-%02d" % name.date_time[:3]
    else:
        with open(path, encoding="utf-8", errors="replace") as f:
            yield f, datetime.fromtimestamp(path.stat().st_mtime).strftime("%Y-%m-%d")


def _values(text, row):
    """Parse the values in one line; returns finished rows. `row` carries an unfinished row."""
    done = []
    for t in _TOKEN.finditer(text):
        s, null, num, op, close = t.groups()
        if op:
            row[:] = [True]
        elif not row:
            continue
        elif close:
            done.append(row[1:])
            row.clear()
        elif s is not None:
            s = s.replace("''", "'")
            row.append(re.sub(r"\\(.)", lambda m: _ESC.get(m[1], m[1]), s, flags=re.S) if "\\" in s else s)
        else:
            row.append(None if null else float(num) if "." in num or "e" in num.lower() else int(num))
    return done


def read_rows(lines):
    """Yield (table, dict) for the wanted tables from mysqldump / SQLyog / phpMyAdmin style backups."""
    table, names, row = None, [], []
    for line in lines:
        if table is None:
            if line[:6].lower() != "insert":
                continue
            m = _HEAD.match(line)
            if not m or m[1] not in TABLES or not m[2]:
                continue
            table, names, line = m[1], [c.strip(" `") for c in m[2].split(",")], line[m.end():]
        for values in _values(line, row):
            yield table, dict(zip(names, values))
        if not row and line.rstrip().endswith(";"):
            table = None


def _plain(s, limit=1500):
    s = re.sub(r"(?is)<(script|style).*?</\1>", " ", s or "")
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s))).strip()[:limit]


def dump_path():
    p = config.get("PONDESK_DB_DUMP")
    return Path(p) if p else None


def import_dump(progress=lambda m: None, path=None):
    path = Path(path) if path else dump_path()
    if not path or not path.is_file():
        raise ValueError("Set PONDESK_DB_DUMP in .env to a PONDESK database backup (.sql or .zip)")
    cats, brands, links, products = {}, {}, [], []
    with _open(path) as (f, dumped):
        for table, r in read_rows(f):
            if table == "categories" and r.get("status") == "Published":
                cats[r["id"]] = r
            elif table == "brands":
                brands[str(r["id"])] = r["name"]
            elif table == "product_categories":
                links.append((r["category_id"], r["product_id"]))
            elif table == "products" and r.get("status") == "Published" and not r.get("deleted_at"):
                price = r.get("final_promo_price_gbp") or r.get("final_price_gbp") or r.get("price_gbp")
                products.append((
                    f"{SITE}/product/{r['slug']}", html.unescape(r.get("name") or ""), r.get("sku") or "",
                    str(r.get("brand_id") or ""), float(price) if price else None, "GBP",
                    r.get("stock_status") or "", _plain(r.get("description")), r.get("image") or "", r["id"],
                    r.get("mpn") or ""))
                if len(products) % 5000 == 0:
                    progress(f"{len(products)} products read")
    if not cats or not products:
        raise ValueError("No categories / products found in this backup; the old catalogue was kept")
    seen = set()
    for i, p in enumerate(products):  # some products share a slug: keep every one of them
        if p[0] in seen:
            products[i] = (f"{p[0]}#{p[9]}", *p[1:])
        seen.add(products[i][0])
    url_of = {p[9]: p[0] for p in products}
    slug_of = {i: c["slug"] for i, c in cats.items()}
    progress("Saving catalogue")
    with db._lock:
        c = db.connect()
        with c:  # one transaction: the old catalogue stays if anything fails
            for t in ("categories", "products", "product_categories"):
                c.execute("DELETE FROM " + t)
            c.executemany("INSERT OR IGNORE INTO categories(slug,name,url,synced_at,id,parent_id,is_industry) "
                          "VALUES(?,?,?,?,?,?,?)",
                          [(x["slug"], html.unescape(x["name"] or "").strip(), f"{SITE}/cat/{x['slug']}", dumped, i,
                            x.get("parent_id") or 0, x.get("is_industry") or 0) for i, x in cats.items()])
            c.executemany("INSERT OR IGNORE INTO products(url,name,sku,brand,price,currency,availability,description,"
                          "image,detailed,id,mpn) VALUES(?,?,?,?,?,?,?,?,?,1,?,?)",
                          [(*p[:3], brands.get(p[3], ""), *p[4:]) for p in products])
            c.executemany("INSERT OR IGNORE INTO product_categories VALUES(?,?)",
                          [(slug_of[k], url_of[p]) for k, p in links if k in slug_of and p in url_of])
            c.execute("INSERT OR REPLACE INTO settings VALUES('catalog_date',?)", (dumped,))
        c.close()
    return {"categories": len(cats), "products": len(products), "database_date": dumped}
