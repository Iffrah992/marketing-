"""Company discovery. A company is saved only with a country and evidence."""
import json
import re
import time
import urllib.parse
import urllib.request

from . import ai, config, db, enrich, knowledge, research, scoring, web

OVERPASS = ["https://overpass-api.de/api/interpreter", "https://overpass.kumi.systems/api/interpreter",
            "https://maps.mail.ru/osm/tools/overpass/api/interpreter"]
# Sells computer hardware = competitor signals (a shop with a basket plus hardware wording)
RETAIL = ["add to basket", "add to cart", "shopping cart", "shopping basket"]
HARDWARE = ["graphics card", "processor", "motherboard", "ssd", "server", "laptop", "router", "network switch"]
RESELLER = ["it hardware supplier", "hardware reseller", "it hardware distributor", "computer components",
            "wholesale it hardware", "buy computer hardware"]


def classify(text, name=""):
    t = (text + " " + name).lower()
    shop = any(w in t for w in RETAIL)
    hw = sum(w in t for w in HARDWARE)
    reseller = [w for w in RESELLER if w in t]
    if (shop and hw >= 3) or reseller:
        return "competitor", ("online store selling computer hardware" if shop and hw >= 3 else reseller[0])
    return "lead", ""


def key_for(name, website, country):
    d = web.domain(website)
    if d:
        return d
    n = re.sub(r"\b(ltd|limited|llc|inc|gmbh|plc|co)\b\.?", "", name.lower())
    return re.sub(r"[^a-z0-9]", "", n) + "|" + country.lower()


def excluded(name, website):
    d = web.domain(website)
    for r in db.q("SELECT value FROM exclusions"):
        v = r["value"].lower()
        if (d and (d == v or d.endswith("." + v))) or v == name.lower().strip():
            return True
    return d == "pondesk.com"


def _quote_found(quote, pages_text):
    norm = lambda s: re.sub(r"\W+", " ", s.lower()).strip()
    q = norm(quote)
    return len(q) >= 20 and q in norm(pages_text)


def _snippet(text, keyword):
    i = text.lower().find(keyword)
    if i < 0:
        return ""
    start = max(0, i - 90)
    return text[start:i + 160].strip()


def process(cand, rs, segment, progress=lambda m: None):
    """Verify one candidate against its own website, then store it. Returns outcome string."""
    name = str(cand.get("name") or "").strip()[:150]
    website = str(cand.get("website") or "").strip()
    country = cand.get("country") or ""
    if not country or not (name or website):
        return "rejected: no country"
    if website and not website.startswith("http"):
        website = "https://" + website
    if excluded(name, website):
        return "excluded"
    site = enrich.crawl(website) if website else None
    if site and not name:
        name = site["title"] or web.domain(website)
    text = site["text"] if site else ""
    kind, why_comp = classify(text, name)

    seg = knowledge.SEGMENTS[segment]
    hits = [k for k in seg[5] if k in text.lower()]
    quote = str(cand.get("evidence") or "").strip()
    sources = [u for u in [*(cand.get("sources") or []), site["url"] if site else ""]
               if isinstance(u, str) and u.startswith("http")]
    verified = 0
    if quote and _quote_found(quote, text):
        verified, evidence = 1, quote
    elif hits:
        verified, evidence = 1, _snippet(text, hits[0])
    elif cand.get("listing"):
        evidence = cand["listing"]
    else:
        return "rejected: no evidence on its website"
    if not sources:
        return "rejected: no source URL"
    reason = (f"Website mentions: {', '.join(hits[:4])}" if hits else
              str(cand.get("reason") or f"Listed as {seg[0]} business; need not yet confirmed"))

    key = key_for(name, website, country)
    row = db.one("SELECT id FROM companies WHERE key=?", key)
    if row:
        cid = row["id"]
    else:
        cid = db.insert("companies", key=key, name=name, country=country, city=cand.get("city", ""),
                        postcode=cand.get("postcode") or (site["postcode"] if site else ""), website=website,
                        industry=seg[0], buyer_type=cand.get("buyer_type") or seg[2][0], kind=kind,
                        size=str(cand.get("size") or ""), pages=text[:20000], notes=why_comp, created_at=db.now(),
                        enriched_at=db.now() if site else None)
        if site:
            enrich.save_contacts(cid, site, country, seg[3])
        elif cand.get("phone") or cand.get("email"):
            enrich.save_contacts(cid, {"emails": {cand.get("email", ""): website} if cand.get("email") else {},
                                       "phones": {cand.get("phone", ""): website} if cand.get("phone") else {},
                                       "whatsapp": [], "people": []}, country, seg[3])
    if db.one("SELECT 1 FROM matches WHERE company_id=? AND research_id=?", cid, rs["id"]):
        return "duplicate"
    db.insert("matches", ignore=True, company_id=cid, research_id=rs["id"], reason=reason, evidence=evidence,
              source_urls=sources, verified=verified, created_at=db.now())
    scoring.score(cid, rs["id"])
    return "competitor" if kind == "competitor" else "saved"


def _json_get(url, data=None, headers=None, timeout=90):
    req = urllib.request.Request(url, data, {"User-Agent": "pondesk-tool/1.0", **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def geocode(country, city="", postcode=""):
    params = {"format": "jsonv2", "limit": 1, "countrycodes": knowledge.COUNTRIES[country][0].lower()}
    params["q"] = ", ".join(x for x in (postcode, city, country) if x)
    hit = _json_get("https://nominatim.openstreetmap.org/search?" + urllib.parse.urlencode(params))
    if not hit:
        raise ValueError(f"Location not found: {params['q']}")
    return float(hit[0]["lat"]), float(hit[0]["lon"])


def from_openstreetmap(country, city, postcode, radius_km, segment, limit, skip=frozenset()):
    lat, lon = geocode(country, city, postcode)
    around = f"(around:{int(radius_km * 1000)},{lat},{lon})"
    parts = "".join(f'nwr{f}["name"]{around};' for f in knowledge.SEGMENTS[segment][4])
    query = f"[out:json][timeout:60];({parts});out center tags {limit * 4 + len(skip)};"
    err = None
    for attempt, url in enumerate(OVERPASS * 2):  # public servers are often busy: go round twice
        if attempt == len(OVERPASS):
            time.sleep(15)
        try:
            data = _json_get(url, urllib.parse.urlencode({"data": query}).encode())
            break
        except Exception as e:
            err = e
    else:
        raise RuntimeError(f"OpenStreetMap search is busy, try again: {err}")
    out = []
    for el in data.get("elements", []):
        t = el.get("tags", {})
        site = t.get("website") or t.get("contact:website") or ""
        out.append({"name": t["name"], "website": site, "country": country, "city": t.get("addr:city") or city,
                    "postcode": t.get("addr:postcode", ""), "phone": t.get("phone") or t.get("contact:phone"),
                    "email": t.get("email") or t.get("contact:email"),
                    "listing": f"OpenStreetMap business listing for {t['name']}",
                    "sources": [f"https://www.openstreetmap.org/{el['type']}/{el['id']}"]})
    out = [c for c in out if key_for(c["name"], c["website"], country) not in skip]
    out.sort(key=lambda c: not c["website"])
    return out[:limit]


def map_search(country, city, postcode, radius_km, segment, limit, rs, progress):
    """New map candidates. Without a city or postcode the country's main cities are searched in turn."""
    skip = {r["key"] for r in db.q("SELECT c.key FROM matches m JOIN companies c ON c.id=m.company_id "
                                   "WHERE m.research_id=?", rs["id"])}
    places = [city] if city or postcode else knowledge.CITIES.get(country, [])
    found, errors = [], []
    for place in places:
        progress(f"{country}: searching the map around {postcode or place}")
        try:
            batch = from_openstreetmap(country, place, postcode, radius_km, segment, limit - len(found), skip)
        except (RuntimeError, ValueError, OSError) as e:
            errors.append(str(e))
            if len(errors) >= 2:
                break
            continue
        skip |= {key_for(c["name"], c["website"], country) for c in batch}
        found += batch
        if len(found) >= limit:
            break
    if not found and errors:
        raise RuntimeError(errors[-1])
    return found


def from_ai(country, city, postcode, segment, rs, limit):
    seg = knowledge.SEGMENTS[segment]
    known = [r["name"] for r in db.q("SELECT c.name FROM matches m JOIN companies c ON c.id=m.company_id "
                                     "WHERE m.research_id=? LIMIT 200", rs["id"])]
    reply, _ = ai.ask_json(
        f"Search the web. Find up to {limit} real businesses in {' '.join(filter(None, [postcode, city, country]))} "
        f"that have a genuine, evidenced need for: {rs['label']}.\nSegment: {seg[0]} ({seg[1]}).\n"
        "Exclude IT hardware retailers, distributors and online computer stores (competitors). "
        f"Do not repeat: {', '.join(known) or 'none'}.\n"
        "For each give an evidence sentence copied word for word from the company's own website.\n"
        'JSON: {"companies":[{"name":str,"website":str,"city":str,"postcode":str,"buyer_type":str,"size":str,'
        '"reason":str,"evidence":str,"sources":[url]}]}', web=True)
    if reply is None:
        return None
    return [{**c, "country": country} for c in reply.get("companies", []) if isinstance(c, dict)][:limit]


def from_serper(country, city, postcode, segment, rs, limit):
    seg = knowledge.SEGMENTS[segment]
    body = {"q": f"{seg[1]} {postcode} {city} {country}", "gl": knowledge.COUNTRIES[country][0].lower(), "num": 20}
    data = _json_get("https://google.serper.dev/search", json.dumps(body).encode(),
                     {"X-API-KEY": config.get("SERPER_API_KEY"), "Content-Type": "application/json"})
    return [{"name": "", "website": f"https://{web.domain(r['link'])}", "country": country, "city": city,
             "sources": [r["link"]]} for r in data.get("organic", [])][:limit]


def discover(params, progress=lambda m: None):
    rs = research.get(int(params["research_id"]))
    if not rs:
        raise ValueError("Run market research first")
    segment = params.get("segment") or rs["data"]["segments"][0]["id"]
    countries = params.get("countries") or ["United Kingdom"]
    city, postcode = params.get("city", "").strip(), params.get("postcode", "").strip()
    limit = max(1, min(50, int(params.get("limit") or 15)))
    radius = max(1, min(50, float(params.get("radius_km") or 10)))
    method = params.get("method") or "auto"
    tally, notes = {}, []
    for country in countries:
        if country not in knowledge.COUNTRIES:
            continue
        cands = []
        if method == "urls":
            cands = [{"name": "", "website": u, "country": country, "sources": []}
                     for u in re.split(r"[\s,]+", params.get("urls", "")) if "." in u][:100]
        if method in ("auto", "ai"):
            progress(f"{country}: AI web search (can take a few minutes)")
            found = from_ai(country, city, postcode, segment, rs, limit)
            if found is None:
                notes.append("AI web search (Winston API) is offline, so the free map search was used.")
            else:
                cands += found
        if method in ("auto", "web") and config.get("SERPER_API_KEY"):
            cands += from_serper(country, city, postcode, segment, rs, limit)
        if method == "map" or (method == "auto" and not cands):
            try:
                found = map_search(country, city, postcode, radius, segment, limit, rs, progress)
                cands += found
                if not found:
                    notes.append(f"{country}: no new companies found on the map. Try another city or segment.")
            except RuntimeError as e:
                notes.append(f"{country}: {str(e)[:120]}")
        for i, cand in enumerate(cands, 1):
            progress(f"{country}: checking {i}/{len(cands)} {cand.get('name') or cand.get('website')}")
            try:
                outcome = process(cand, rs, segment)
            except Exception as e:
                outcome = "error: " + str(e)[:80]
            tally[outcome] = tally.get(outcome, 0) + 1
    return {"outcomes": tally, "notes": sorted(set(notes)), "segment": segment}
