"""PONDESK catalogue queries. All categories, industries and products come from the PONDESK database."""
import html
import json
import re

from . import db, web

# every category slug under the given one (itself included)
TREE = ("WITH RECURSIVE t(id,slug) AS (SELECT id,slug FROM categories WHERE slug=? UNION "
        "SELECT c.id,c.slug FROM categories c JOIN t ON c.parent_id=t.id) ")


def products_in(slug):
    return db.q(TREE + "SELECT p.url,p.name FROM products p WHERE p.url IN (SELECT pc.product_url FROM "
                "product_categories pc JOIN t ON t.slug=pc.category) ORDER BY p.name", slug)


def categories_of_products_in(slug, limit=25):
    """Product categories represented by the products assigned to an industry."""
    return db.q(TREE + ", ids(url) AS (SELECT DISTINCT pc.product_url FROM product_categories pc "
                "JOIN t ON t.slug=pc.category) SELECT c.slug,c.name,COUNT(*) n FROM ids JOIN product_categories p "
                "ON p.product_url=ids.url JOIN categories c ON c.slug=p.category WHERE c.is_industry=0 "
                f"GROUP BY c.slug ORDER BY n DESC LIMIT {int(limit)}", slug)


def tree():
    """Flat list in tree order with depth and product counts (sub-categories included)."""
    cats = db.q("SELECT id,slug,name,parent_id,is_industry FROM categories ORDER BY name")
    own = {}
    for r in db.q("SELECT category,product_url FROM product_categories"):
        own.setdefault(r["category"], set()).add(r["product_url"])
    kids, ids = {}, {c["id"] for c in cats}
    for c in cats:
        kids.setdefault(c["parent_id"] if c["parent_id"] in ids else 0, []).append(c)
    out, seen = [], set()

    def walk(c, depth):
        if c["id"] in seen:
            return set()
        seen.add(c["id"])
        item = {"slug": c["slug"], "name": c["name"], "depth": depth, "industry": bool(c["is_industry"])}
        out.append(item)
        urls = set(own.get(c["slug"], ()))
        for k in kids.get(c["id"], []):
            urls |= walk(k, depth + 1)
        item["products"] = len(urls)
        return urls

    for c in kids.get(0, []):
        walk(c, 0)
    return out


def brands(category=""):
    if category:
        return [r["brand"] for r in db.q(TREE + "SELECT DISTINCT p.brand FROM products p WHERE p.brand!='' AND p.url "
                "IN (SELECT pc.product_url FROM product_categories pc JOIN t ON t.slug=pc.category) ORDER BY p.brand",
                category)]
    return [r["brand"] for r in db.q("SELECT DISTINCT brand FROM products WHERE brand!='' ORDER BY brand")]


def search(term="", category="", brand="", limit=200):
    where, args, head = ["1=1"], [], ""
    if category:
        head, args = TREE, [category]
        where.append("p.url IN (SELECT pc.product_url FROM product_categories pc JOIN t ON t.slug=pc.category)")
    if brand:
        where.append("p.brand=?")
        args.append(brand)
    for w in term.split()[:6]:
        where.append("(p.name LIKE ? OR p.sku LIKE ? OR p.mpn LIKE ?)")
        args += [f"%{w}%"] * 3
    if not (category or brand or term.strip()):
        return []
    return db.q(head + "SELECT p.url,p.name,p.sku,p.mpn,p.brand,p.price,p.currency FROM products p WHERE "
                + " AND ".join(where) + f" ORDER BY p.name LIMIT {int(limit)}", *args)


def detail(url):
    row = db.one("SELECT * FROM products WHERE url=?", url.split("?")[0].strip())
    if not row:
        raise ValueError("Product is not in the PONDESK database")
    return row


def parse_product(page):
    """Price data from a competitor product page (schema.org)."""
    for block in re.findall(r'(?s)<script type="application/ld\+json">(.*?)</script>', page):
        try:
            d = json.loads(block.strip(), strict=False)
        except ValueError:
            continue
        if isinstance(d, dict) and d.get("@type") == "Product":
            offer = d.get("offers") or {}
            offer = offer[0] if isinstance(offer, list) else offer
            price = offer.get("price")
            return {"name": html.unescape(d.get("name", "")),
                    "price": float(price) if price else None, "currency": offer.get("priceCurrency", ""),
                    "description": web.text(d.get("description", ""))[:1000]}
    return None
