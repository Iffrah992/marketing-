"""Transparent 100-point lead score."""
import json

from . import db


def score(company_id, research_id):
    c = db.one("SELECT * FROM companies WHERE id=?", company_id)
    m = db.one("SELECT * FROM matches WHERE company_id=? AND research_id=?", company_id, research_id)
    r = db.one("SELECT data FROM research WHERE id=?", research_id)
    if not (c and m and r):
        return
    seg = next((s for s in json.loads(r["data"])["segments"] if s["name"] == c["industry"]), None)
    contacts = db.q("SELECT * FROM contacts WHERE company_id=?", company_id)
    parts = []
    rel = round((seg["strength"] if seg else 40) * 0.25)
    parts.append((rel, 25, f"product/industry relevance ({c['industry']})"))
    hits = len(m["reason"].split(":")[1].split(",")) if m["reason"].startswith("Website mentions:") else 0
    ev = min(35, 14 + hits * 7) if m["verified"] else 5
    parts.append((ev, 35, "relevant activity on own website" if m["verified"] else "need not confirmed"))
    size = c["size"].lower()
    cap = 10 if any(w in size for w in ("large", "enterprise", "250", "500", "1000")) else (6 if size else 4)
    parts.append((cap, 10, f"size {c['size'] or 'unknown'}"))
    best = max((x["relevance"] for x in contacts if x["name"]), default=0)
    reach = any(x["email"] and x["email_status"] in ("verified", "domain_ok") for x in contacts)
    dm = 20 if best >= 80 else 12 if reach else 6 if any(x["phone"] for x in contacts) else 0
    parts.append((dm, 20, "named decision-maker" if best >= 80 else "general contact" if dm else "no contact found"))
    geo = {"United Kingdom": 10, "United States": 8, "Germany": 8}.get(c["country"], 7)
    parts.append((geo, 10, c["country"]))
    total = sum(p[0] for p in parts)
    rating = "High-Potential" if total >= 65 and m["verified"] else "Potential" if total >= 45 else "Low-Potential"
    why = "; ".join(f"{p[2]} {p[0]}/{p[1]}" for p in parts)
    db.run("UPDATE matches SET score=?, rating=?, explanation=? WHERE id=?", total, rating, why, m["id"])
