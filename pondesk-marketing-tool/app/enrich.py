"""Contact discovery from a company's own website, plus email and phone verification."""
import json
import re
import urllib.parse
import urllib.request

from . import config, db, knowledge, web

EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
GENERIC = {"info", "sales", "procurement", "purchasing", "contact", "hello", "enquiries", "enquiry", "admin",
           "office", "support", "accounts", "mail", "team", "help", "service", "marketing", "careers", "jobs", "hr"}
BUYING = {"procurement", "purchasing", "sales", "info", "contact", "hello", "enquiries", "enquiry", "office"}
DISPOSABLE = {"mailinator.com", "guerrillamail.com", "10minutemail.com", "tempmail.com", "yopmail.com"}
TITLES = ["procurement manager", "purchasing manager", "head of procurement", "it manager", "head of it",
          "it director", "technical director", "chief technology officer", "cto", "operations manager",
          "operations director", "engineering manager", "infrastructure manager", "network manager",
          "data centre manager", "managing director", "buyer"]
_mx = {}


def mx_status(dom):
    """'ok', 'none' or 'unknown' using DNS-over-HTTPS."""
    if dom not in _mx:
        try:
            req = urllib.request.Request(
                "https://cloudflare-dns.com/dns-query?type=MX&name=" + urllib.parse.quote(dom),
                headers={"accept": "application/dns-json"})
            with urllib.request.urlopen(req, timeout=8) as r:
                d = json.load(r)
            answers = [a for a in d.get("Answer", []) if a.get("type") == 15 and not a["data"].endswith(" .")]
            _mx[dom] = "ok" if answers else "none"
        except Exception:
            return "unknown"
    return _mx[dom]


def verify_email(email):
    """Returns (status, note, generic). Status: verified, domain_ok, risky, invalid, unknown."""
    email = email.strip().lower()
    if not EMAIL.fullmatch(email) or ".." in email:
        return "invalid", "bad format", 0
    local, dom = email.split("@")
    generic = int(local in GENERIC)
    if dom in DISPOSABLE:
        return "invalid", "disposable domain", generic
    mx = mx_status(dom)
    if mx == "none":
        return "invalid", "domain cannot receive email", generic
    if mx == "unknown":
        return "unknown", "DNS check failed", generic
    key = config.get("HUNTER_API_KEY")
    if key:
        try:
            url = "https://api.hunter.io/v2/email-verifier?" + urllib.parse.urlencode({"email": email, "api_key": key})
            with urllib.request.urlopen(url, timeout=20) as r:
                s = json.load(r)["data"]["status"]
            return {"valid": "verified", "invalid": "invalid"}.get(s, "risky"), "Hunter: " + s, generic
        except Exception:
            pass
    return "domain_ok", "domain accepts mail; mailbox not tested", generic


def check_phone(raw, country):
    """Returns (E.164-like number, type) or None."""
    dial = knowledge.COUNTRIES.get(country, ("", ""))[1]
    s = re.sub(r"\(0\)", "", str(raw).split(";")[0])
    plus = s.strip().startswith("+") or s.strip().startswith("00")
    digits = re.sub(r"\D", "", s)
    if plus:
        digits = digits[2:] if s.strip().startswith("00") else digits
    elif dial == "1":
        digits = "1" + digits[-10:] if len(digits) in (10, 11) else digits
    else:
        digits = dial + digits.lstrip("0")
    if not 9 <= len(digits) <= 15 or len(set(digits)) <= 2:
        return None
    kind = "business / switchboard"
    if digits.startswith("447"):
        kind = "mobile (possible direct line)"
    elif digits.startswith(("44800", "44808", "1800", "1888", "1877", "1866")):
        kind = "freephone switchboard"
    return "+" + digits, kind


def extract(url, page):
    text = web.text(page)
    emails, phones, wa, people = {}, {}, [], []
    for href, _ in web.links(url, page):
        low = href.lower()
        if low.startswith("mailto:"):
            emails[urllib.parse.unquote(href[7:]).split("?")[0].lower()] = url
        elif low.startswith("tel:"):
            phones[urllib.parse.unquote(href[4:])] = url
        m = re.search(r"(?:wa\.me/|whatsapp\.com/send\?phone=)\+?(\d{8,15})", low)
        if m:
            wa.append("+" + m[1])
    for e in EMAIL.findall(text):
        if not e.lower().endswith((".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg")):
            emails.setdefault(e.lower(), url)
    if not phones:
        for m in re.findall(r"(?:Tel|Telephone|Phone|Call us)[^+\d]{0,12}(\+?[\d ()\-]{9,20}\d)", text, re.I)[:3]:
            phones[m] = url
    name = r"([A-Z][a-z]+(?:[ -][A-Z][a-z'’]+){1,2})"
    for title in TITLES:
        for m in re.finditer(name + r"\s*[,\-–|]\s*(?i:" + title + r")\b", text):
            people.append({"name": m[1], "title": title.title(), "source": url})
    return emails, phones, wa, people


def crawl(website):
    """Home page plus up to four contact/about/team pages of one company."""
    got = web.fetch(website)
    if not got:
        return None
    url, page = got
    pages = [(url, page)]
    wanted = []
    for href, label in web.links(url, page):
        href = href.split("#")[0]
        if web.domain(href) == web.domain(url) and href != url and href not in wanted and re.search(
                r"contact|about|team|people|impressum|services", (href + " " + label).lower()):
            wanted.append(href)
    for href in wanted[:4]:
        sub = web.fetch(href, timeout=12)
        if sub:
            pages.append(sub)
    out = {"url": url, "emails": {}, "phones": {}, "whatsapp": [], "people": [], "text": "", "postcode": ""}
    m = re.search(r"(?is)<title[^>]*>(.*?)</title>", page)
    out["title"] = re.split(r"\s*[|\-–:]\s+", web.text(m[1]))[0][:100] if m else ""
    for u, p in pages:
        e, ph, wa, ppl = extract(u, p)
        for k, v in e.items():
            out["emails"].setdefault(k, v)
        for k, v in ph.items():
            out["phones"].setdefault(k, v)
        out["whatsapp"] += wa
        out["people"] += ppl
        out["text"] += " " + web.text(p)[:8000]
    pc = re.search(r"\b[A-Z]{1,2}\d[A-Z\d]? ?\d[A-Z]{2}\b", out["text"])
    out["postcode"] = pc[0] if pc else ""
    return out


def relevance(title, local, wanted):
    t = (title or "").lower()
    if t:
        if any(w.lower() in t for w in wanted):
            return 100
        if any(k in t for k in ("procure", "purchas", "buyer")):
            return 95
        if any(k in t for k in ("it ", "technical", "technology", "infrastructure", "engineer", "cto")):
            return 85
        return 60
    if local in ("procurement", "purchasing"):
        return 80
    return 50 if local in BUYING else (20 if local in GENERIC else 55)


def save_contacts(company_id, site, country, wanted):
    phones = []
    for raw, src in site["phones"].items():
        p = check_phone(raw, country)
        if p and p[0] not in [x[0] for x in phones]:
            phones.append((p[0], p[1], src))
    whatsapp = site["whatsapp"][0] if site["whatsapp"] else ""
    people, used = site["people"], set()
    main = phones[0] if phones else ("", "", "")
    for email, src in list(site["emails"].items())[:15]:
        status, note, generic = verify_email(email)
        local = email.split("@")[0]
        person = next((p for p in people if p["name"].split()[0].lower() in local
                       or p["name"].split()[-1].lower() in local), None)
        if person:
            used.add(person["name"])
        if db.one("SELECT 1 FROM contacts WHERE company_id=? AND email=?", company_id, email):
            continue
        other = db.one("SELECT company_id FROM contacts WHERE email=?", email)
        if other:
            note += "; duplicate of another company's contact"
        db.insert("contacts", ignore=True, company_id=company_id, name=person["name"] if person else "",
                  title=person["title"] if person else "", email=email, phone=main[0], phone_type=main[1],
                  whatsapp=whatsapp, email_status="duplicate" if other else status, email_note=note,
                  generic=generic, relevance=relevance(person["title"] if person else "", local, wanted),
                  source_url=src, created_at=db.now())
    for p in people:
        if p["name"] not in used:
            used.add(p["name"])
            if not db.one("SELECT 1 FROM contacts WHERE company_id=? AND name=?", company_id, p["name"]):
                db.insert("contacts", ignore=True, company_id=company_id, name=p["name"], title=p["title"], email="",
                          phone="", phone_type="", whatsapp="", email_status="none", email_note="", generic=0,
                          relevance=relevance(p["title"], "", wanted), source_url=p["source"], created_at=db.now())
    have = {r["phone"] for r in db.q("SELECT phone FROM contacts WHERE company_id=?", company_id)}
    for number, kind, src in phones[:4]:
        if number not in have:
            db.insert("contacts", ignore=True, company_id=company_id, name="", title="", email="", phone=number,
                      phone_type=kind, whatsapp=whatsapp, email_status="none", email_note="", generic=1,
                      relevance=30, source_url=src, created_at=db.now())
