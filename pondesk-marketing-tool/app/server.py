"""Local web server and JSON API (standard library only)."""
import csv
import io
import json
import threading
import time
import traceback
import urllib.parse
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import (ai, catalog, competitors, config, db, discovery, enrich, knowledge, marketing, outreach, pondesk_db,
               research, scoring)

STATIC = config.ROOT / "static"
TYPES = {".html": "text/html", ".js": "text/javascript", ".css": "text/css"}
STATUSES = ["new", "approved", "contacted", "replied", "interested", "quote_requested", "customer", "rejected",
            "unsubscribed"]


def job(kind, fn):
    jid = db.insert("jobs", kind=kind, status="running", progress="starting", created_at=db.now())

    def work():
        try:
            out = fn(lambda m: db.run("UPDATE jobs SET progress=? WHERE id=?", m, jid))
            db.run("UPDATE jobs SET status='done', result=?, finished_at=? WHERE id=?",
                   json.dumps(out, default=str), db.now(), jid)
        except Exception as e:
            traceback.print_exc()
            db.run("UPDATE jobs SET status='failed', error=?, finished_at=? WHERE id=?", str(e)[:300], db.now(), jid)

    threading.Thread(target=work, daemon=True).start()
    return {"job": jid}


def leads(f):
    where, args = ["c.kind='lead'"], []
    for key, col in (("country", "c.country"), ("industry", "c.industry"), ("rating", "m.rating"),
                     ("status", "c.status"), ("buyer_type", "c.buyer_type"), ("research_id", "m.research_id")):
        if f.get(key):
            where.append(f"{col}=?")
            args.append(f[key])
    for key, cols in (("location", "c.city LIKE ? OR c.postcode LIKE ?"), ("text", "c.name LIKE ? OR c.website LIKE ?")):
        if f.get(key):
            where.append(f"({cols})")
            args += [f"%{f[key]}%"] * 2
    return db.q("SELECT c.id,c.name,c.country,c.city,c.postcode,c.website,c.industry,c.buyer_type,c.status,"
                "c.follow_up,m.research_id,r.label,m.score,m.rating,m.verified,m.reason,m.evidence,m.source_urls,"
                "m.explanation,(SELECT COUNT(*) FROM contacts k WHERE k.company_id=c.id) contacts "
                "FROM matches m JOIN companies c ON c.id=m.company_id JOIN research r ON r.id=m.research_id "
                f"WHERE {' AND '.join(where)} ORDER BY m.score DESC LIMIT 1000", *args)


def dashboard():
    n = lambda sql: db.one(sql)["n"]
    stats = {
        "Companies discovered": n("SELECT COUNT(*) n FROM companies WHERE kind='lead'"),
        "Qualified (High/Potential)": n("SELECT COUNT(DISTINCT company_id) n FROM matches m JOIN companies c ON "
                                        "c.id=m.company_id WHERE c.kind='lead' AND rating!='Low-Potential'"),
        "Verified contacts": n("SELECT COUNT(*) n FROM contacts WHERE email_status IN ('verified','domain_ok')"),
        "Competitors": n("SELECT COUNT(*) n FROM companies WHERE kind='competitor'"),
        "Emails delivered*": n("SELECT COUNT(*) n FROM messages WHERE status IN ('sent','replied')"),
        "Bounced": n("SELECT COUNT(*) n FROM messages WHERE status='bounced'"),
        "Replied": n("SELECT COUNT(*) n FROM messages WHERE status='replied'"),
        "Test emails saved": n("SELECT COUNT(*) n FROM messages WHERE status='test_saved'"),
        "Calls logged": n("SELECT COUNT(*) n FROM activities WHERE type='call'"),
        "Interested": n("SELECT COUNT(*) n FROM companies WHERE status='interested'"),
        "Quote requests": n("SELECT COUNT(*) n FROM companies WHERE status='quote_requested'"),
        "Customers": n("SELECT COUNT(*) n FROM companies WHERE status='customer'"),
    }
    good = "SUM(c.status IN ('replied','interested','quote_requested','customer')) responses"
    return {"stats": stats,
            "calls": db.q("SELECT outcome, COUNT(*) n FROM activities WHERE type='call' GROUP BY outcome"),
            "by_category": db.q(f"SELECT r.label name, COUNT(*) companies, {good} FROM matches m JOIN research r ON "
                                "r.id=m.research_id JOIN companies c ON c.id=m.company_id WHERE c.kind='lead' "
                                "GROUP BY r.id ORDER BY responses DESC, companies DESC LIMIT 10"),
            "by_market": db.q(f"SELECT c.country name, COUNT(*) companies, {good} FROM companies c WHERE "
                              "c.kind='lead' GROUP BY c.country ORDER BY responses DESC, companies DESC"),
            "follow_ups": db.q("SELECT id,name,follow_up,status FROM companies WHERE follow_up>'' "
                               "ORDER BY follow_up LIMIT 20")}


def meta():
    cats = [c for c in catalog.tree() if c["products"]]
    buyers = sorted({b for s in knowledge.SEGMENTS.values() for b in s[2]})
    date = db.one("SELECT value FROM settings WHERE key='catalog_date'")
    return {"countries": [{"name": k, "postcode": v[2], "consent": bool(v[3]), "region": knowledge.region(k)}
                          for k, v in knowledge.COUNTRIES.items()],
            "categories": [c for c in cats if not c["industry"]], "industries": [c for c in cats if c["industry"]],
            "segments": [s[0] for s in knowledge.SEGMENTS.values()], "buyer_types": buyers,
            "statuses": STATUSES, "promotions": marketing.PROMOTIONS, "channels": outreach.CHANNELS,
            "products": db.one("SELECT COUNT(*) n FROM products")["n"], "catalog_date": date["value"] if date else "",
            "loading": bool(db.one("SELECT 1 FROM jobs WHERE kind='catalogue' AND status='running'")),
            "test_mode": not config.get("SMTP_HOST")}


def company(cid):
    c = db.one("SELECT * FROM companies WHERE id=?", cid)
    if not c:
        raise ValueError("Company not found")
    c.pop("pages", None)
    return {"company": c,
            "contacts": db.q("SELECT * FROM contacts WHERE company_id=? ORDER BY relevance DESC", cid),
            "matches": db.q("SELECT m.*,r.label FROM matches m JOIN research r ON r.id=m.research_id "
                            "WHERE company_id=?", cid),
            "messages": db.q("SELECT * FROM messages WHERE company_id=? ORDER BY id DESC", cid),
            "activities": db.q("SELECT * FROM activities WHERE company_id=? ORDER BY id DESC", cid)}


def get(path, f):
    if path == "/api/meta":
        return meta()
    if path == "/api/status":
        return ai.status()
    if path == "/api/dashboard":
        return dashboard()
    if path == "/api/products":
        return catalog.search(f.get("q", ""), f.get("category", ""), f.get("brand", ""))
    if path == "/api/brands":
        return catalog.brands(f.get("category", ""))
    if path == "/api/researches":
        return db.q("SELECT id,strategy,label,source,created_at FROM research ORDER BY created_at DESC")
    if path == "/api/research":
        return research.get(int(f["id"]))
    if path == "/api/leads":
        return leads(f)
    if path == "/api/company":
        return company(int(f["id"]))
    if path == "/api/job":
        return db.one("SELECT * FROM jobs WHERE id=?", int(f["id"]))
    if path == "/api/competitors":
        return {"competitors": [{**{k: c[k] for k in ("id", "name", "country", "website", "notes")},
                                 "channels": competitors.channels(c)}
                                for c in db.q("SELECT * FROM companies WHERE kind='competitor'")],
                "reports": db.q("SELECT * FROM reports ORDER BY id DESC LIMIT 30"),
                "exclusions": db.q("SELECT * FROM exclusions")}
    if path == "/api/outreach":
        return {"messages": db.q("SELECT m.*,c.name company,c.country,k.email,k.approved contact_approved FROM "
                                 "messages m JOIN companies c ON c.id=m.company_id LEFT JOIN contacts k ON "
                                 "k.id=m.contact_id ORDER BY m.id DESC LIMIT 200"),
                "promotions": db.q("SELECT * FROM promotions ORDER BY id DESC"),
                "suppression": db.q("SELECT * FROM suppression ORDER BY created_at DESC")}
    raise LookupError(path)


def post(path, d):
    if path == "/api/sync":
        what = d.get("what")
        if what == "catalogue":
            return job("catalogue", pondesk_db.import_dump)
        if what == "inbox":
            return job("inbox", outreach.sync_inbox)
    if path == "/api/research":
        return job("research", lambda p: research.run_research(d["strategy"], d["selection"], d.get("markets"), p))
    if path == "/api/discover":
        return job("discover", lambda p: discovery.discover(d, p))
    if path == "/api/company/update":
        cid = int(d["id"])
        if d.get("status") in STATUSES:
            db.run("UPDATE companies SET status=? WHERE id=?", d["status"], cid)
            if d["status"] == "unsubscribed":
                for k in db.q("SELECT email FROM contacts WHERE company_id=? AND email!=''", cid):
                    outreach.opt_out(k["email"])
        if "follow_up" in d:
            db.run("UPDATE companies SET follow_up=? WHERE id=?", d["follow_up"], cid)
        if d.get("kind") in ("lead", "competitor"):
            db.run("UPDATE companies SET kind=? WHERE id=?", d["kind"], cid)
        return company(cid)
    if path == "/api/activity":
        db.insert("activities", company_id=int(d["company_id"]), type=d["type"], outcome=d.get("outcome", ""),
                  note=d.get("note", ""), created_at=db.now())
        return {"ok": True}
    if path == "/api/contact/approve":
        db.run("UPDATE contacts SET approved=? WHERE id=?", 1 if d.get("approved") else 0, int(d["id"]))
        return {"ok": True}
    if path == "/api/contact/add":
        status, note, generic = enrich.verify_email(d["email"]) if d.get("email") else ("none", "", 0)
        phone = ("", "")
        if d.get("phone"):
            c = db.one("SELECT country FROM companies WHERE id=?", int(d["company_id"]))
            phone = enrich.check_phone(d["phone"], c["country"]) or ("", "")
            if not phone[0]:
                raise ValueError("Phone number is not valid")
        if not db.insert("contacts", ignore=True, company_id=int(d["company_id"]), name=d.get("name", ""),
                         title=d.get("title", ""), email=d.get("email", "").strip().lower(), phone=phone[0],
                         phone_type=phone[1], whatsapp="", email_status=status, email_note=note, generic=generic,
                         relevance=enrich.relevance(d.get("title", ""), "", []), source_url="added by user",
                         created_at=db.now()):
            raise ValueError("Duplicate contact")
        for m in db.q("SELECT research_id FROM matches WHERE company_id=?", int(d["company_id"])):
            scoring.score(int(d["company_id"]), m["research_id"])
        return {"ok": True}
    if path == "/api/draft":
        args = (int(d["company_id"]), int(d["research_id"]), d["channel"], d.get("contact_id"))
        return job("draft", lambda p: {"message": outreach.draft(*args)})
    if path == "/api/message":
        mid = int(d["id"])
        if d["action"] == "approve":
            outreach.approve(mid)
        elif d["action"] == "edit":
            outreach.edit(mid, d["subject"], d["body"])
        elif d["action"] == "send":
            return outreach.send(mid)
        elif d["action"] == "discard":
            db.run("DELETE FROM messages WHERE id=? AND status IN ('draft','approved','failed')", mid)
        return {"ok": True}
    if path == "/api/optout":
        outreach.opt_out(d["value"], "added manually")
        return {"ok": True}
    if path == "/api/exclude":
        v = d["value"].strip().lower()
        if "." in v and " " not in v:
            v = __import__("app.web", fromlist=["x"]).domain(v)
        if not v:
            raise ValueError("Enter a company name or domain")
        db.run("INSERT OR IGNORE INTO exclusions VALUES(?,?,?)", v, d.get("reason", "manual"), db.now())
        for c in db.q("SELECT id,name,website FROM companies WHERE kind='lead'"):
            if discovery.excluded(c["name"], c["website"]):
                db.run("UPDATE companies SET status='rejected' WHERE id=?", c["id"])
        return {"ok": True}
    if path == "/api/competitor/add":
        return job("competitor", lambda p: competitors.add(d["website"], d.get("country") or "United Kingdom", p))
    if path == "/api/competitor/report":
        return job("report", competitors.report)
    if path == "/api/competitor/compare":
        return job("compare", lambda p: competitors.compare(d["product_url"], d["competitor_url"]))
    if path == "/api/promotion":
        if d.get("id"):
            db.run("UPDATE promotions SET body=?, terms=?, status=? WHERE id=?", d["body"], d["terms"],
                   "approved" if d.get("approve") else "draft", int(d["id"]))
            return {"ok": True}
        return job("promotion", lambda p: {"id": marketing.create(int(d["research_id"]), d["type"])})
    raise LookupError(path)


def export_csv(what, f):
    rows = leads(f) if what == "companies" else db.q(
        "SELECT c.name company,c.country,k.name,k.title,k.email,k.email_status,k.phone,k.phone_type,k.whatsapp,"
        "k.approved,k.source_url FROM contacts k JOIN companies c ON c.id=k.company_id WHERE c.kind='lead' AND "
        "c.status NOT IN ('rejected','unsubscribed') AND lower(k.email) NOT IN (SELECT value FROM suppression)")
    out = io.StringIO()
    if rows:
        w = csv.DictWriter(out, rows[0].keys())
        w.writeheader()
        for r in rows:  # stop spreadsheet formula injection from scraped text
            w.writerow({k: "'" + v if isinstance(v, str) and v[:1] in "=@-\t" else v for k, v in r.items()})
    return out.getvalue().encode("utf-8-sig")


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def reply(self, code, body, ctype="application/json", extra=()):
        self.send_response(code)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        for k, v in extra:
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def local(self):
        port = self.server.server_address[1]
        return self.headers.get("Host") in (f"127.0.0.1:{port}", f"localhost:{port}")

    def handle_api(self, fn):
        try:
            self.reply(200, json.dumps(fn(), default=str).encode())
        except LookupError:
            self.reply(404, b'{"error":"not found"}')
        except ValueError as e:
            self.reply(400, json.dumps({"error": str(e)}).encode())
        except Exception as e:
            traceback.print_exc()
            self.reply(500, json.dumps({"error": str(e)[:300]}).encode())

    def do_GET(self):
        if not self.local():
            return self.reply(403, b"{}")
        url = urllib.parse.urlsplit(self.path)
        f = dict(urllib.parse.parse_qsl(url.query))
        if url.path.startswith("/api/export/"):
            what = url.path.rsplit("/", 1)[1]
            return self.reply(200, export_csv(what, f), "text/csv",
                              [("Content-Disposition", f"attachment; filename=pondesk-{'companies' if what == 'companies' else 'contacts'}.csv")])
        if url.path.startswith("/api/"):
            return self.handle_api(lambda: get(url.path, f))
        name = "index.html" if url.path == "/" else url.path.lstrip("/")
        p = STATIC / name
        if "/" in name or "\\" in name or p.suffix not in TYPES or not p.is_file():
            return self.reply(404, b"{}")
        self.reply(200, p.read_bytes(), TYPES[p.suffix])

    def do_POST(self):
        # JSON content type forces a CORS preflight, so other websites cannot post to this local server
        if not self.local() or not self.headers.get("Content-Type", "").startswith("application/json"):
            return self.reply(403, b"{}")

        def fn():
            n = int(self.headers.get("Content-Length") or 0)
            if n > 1_000_000:
                raise ValueError("Request too large")
            return post(self.path, json.loads(self.rfile.read(n) or b"{}"))

        self.handle_api(fn)


def weekly_report():
    """A competitor report every 7 days while the app is running."""
    while True:
        try:
            last = db.one("SELECT MAX(created_at) d FROM reports WHERE type='competitor'")["d"]
            week_ago = (datetime.now(timezone.utc) - timedelta(days=7)).strftime("%Y-%m-%d %H:%M:%S")
            if (not last or last < week_ago) and db.one("SELECT 1 FROM companies WHERE kind='competitor'"):
                competitors.report()
        except Exception:
            traceback.print_exc()
        time.sleep(3600)


def main(open_browser=True):
    db.init()
    if not db.one("SELECT 1 FROM categories"):
        job("catalogue", pondesk_db.import_dump)
    threading.Thread(target=weekly_report, daemon=True).start()
    port = int(config.get("PORT", "8600"))
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    url = f"http://127.0.0.1:{port}"
    print(f"PONDESK Marketing Tool running at {url}  (Ctrl+C to stop)")
    if open_browser:
        threading.Timer(1, lambda: __import__("webbrowser").open(url)).start()
    server.serve_forever()
