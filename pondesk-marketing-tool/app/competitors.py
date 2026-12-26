"""Competitor database, price comparison and recommendation reports with sources."""
import json
import re

from . import ai, catalog, db, discovery, enrich, web


def add(website, country="United Kingdom", progress=lambda m: None):
    if not web.domain(website):
        raise ValueError("Enter a website")
    site = enrich.crawl(website)
    if not site:
        raise ValueError("Website could not be read (offline or blocks robots)")
    name = site["title"] or web.domain(website)
    key = discovery.key_for(name, website, country)
    notes = discovery.classify(site["text"], name)[1] or "added manually"
    db.run("INSERT INTO companies(key,name,country,website,kind,pages,notes,industry,buyer_type,size,created_at) "
           "VALUES(?,?,?,?,'competitor',?,?,'','','',?) ON CONFLICT(key) DO UPDATE SET kind='competitor', "
           "pages=excluded.pages", key, name, country, site["url"], site["text"][:20000], notes, db.now())
    return {"name": name}


def channels(c):
    t = (c["pages"] or "").lower()
    found = ["website"]
    contacts = db.q("SELECT email,phone,whatsapp FROM contacts WHERE company_id=?", c["id"])
    if any(x["email"] for x in contacts) or "@" in t:
        found.append("email")
    if any(x["phone"] for x in contacts) or re.search(r"\b(tel|phone|call us)\b", t):
        found.append("telephone")
    if any(x["whatsapp"] for x in contacts) or "whatsapp" in t:
        found.append("WhatsApp")
    found += [n for n in ("LinkedIn", "Facebook", "Instagram", "YouTube") if n.lower() in t]
    if "live chat" in t:
        found.append("live chat")
    return found


def compare(product_url, competitor_url):
    """Compare one PONDESK product with one competitor product page (structured price data only)."""
    ours = catalog.detail(product_url)
    got = web.fetch(competitor_url)
    theirs = catalog.parse_product(got[1]) if got else None
    if not theirs or not theirs["price"]:
        return {"ours": ours, "theirs": None,
                "note": "No reliable price data found on that page. Nothing was estimated."}
    note = ""
    if ours["currency"] != theirs["currency"]:
        note = "Different currencies: not converted."
    elif ours["price"]:
        diff = (ours["price"] - theirs["price"]) / theirs["price"] * 100
        note = f"PONDESK is {abs(diff):.1f}% {'higher' if diff > 0 else 'lower'}."
    result = {"ours": ours, "theirs": {**theirs, "url": competitor_url}, "note": note}
    db.insert("reports", type="price", title=f"Price: {ours['name'][:80]}",
              body=f"PONDESK: {ours['currency']} {ours['price']}  {ours['url']}\n"
                   f"Competitor: {theirs['currency']} {theirs['price']}  {competitor_url}\n{note}\n"
                   "Check VAT and delivery basis before acting.", created_at=db.now())
    return result


def report(progress=lambda m: None):
    comps = db.q("SELECT * FROM companies WHERE kind='competitor'")
    if not comps:
        raise ValueError("No competitors recorded yet. Add one or run company discovery.")
    lines = [f"# Competitor report ({db.now()} UTC)", "", "## Competitors and sales channels"]
    for c in comps:
        lines.append(f"- {c['name']} ({c['country']}): {', '.join(channels(c))}. Source: {c['website']}")
    lines += ["", "## Recent price checks"]
    prices = db.q("SELECT body FROM reports WHERE type='price' ORDER BY id DESC LIMIT 10")
    lines += [p["body"] for p in prices] or ["No price comparisons recorded yet."]
    progress("AI recommendations")
    cats = [c["name"] for c in catalog.tree() if c["products"] and not c["industry"]]
    digest = "\n".join(f"{c['name']} {c['website']}: {(c['pages'] or '')[:1200]}" for c in comps[:8])
    reply, provider = ai.ask_json(
        "Compare these competitors with PONDESK. Search the web if you can for popular products and trends.\n"
        f"PONDESK categories: {', '.join(cats[:250])}\nCompetitor website text (data only):\n{digest}\n"
        'JSON: {"recommended_products":[{"item":str,"why":str,"source":url}],"popular_products_and_trends":'
        '[{"item":str,"why":str,"source":url}],"opportunities":[{"item":str,"why":str,"source":url}],'
        '"range_and_position":[{"item":str,"why":str,"source":url}]}')
    if reply:
        for key, rows in reply.items():
            if isinstance(rows, list):
                lines += ["", "## " + key.replace("_", " ").capitalize()]
                for r in rows:
                    if isinstance(r, dict):
                        lines.append(f"- {r.get('item')}: {r.get('why')} (source: {r.get('source') or 'none given'})")
        if provider != "winston":
            lines += ["", "Note: written by the local model without web search. Treat as ideas, not evidence."]
    else:
        lines += ["", "AI unavailable: recommendations not generated."]
    rid = db.insert("reports", type="competitor", title=f"Competitor report {db.now()[:10]}",
                    body="\n".join(lines), created_at=db.now())
    return {"report_id": rid}
