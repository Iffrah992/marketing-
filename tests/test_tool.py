import email
import json
import os
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from app import ai, catalog, config, db, discovery, enrich, knowledge, outreach, pondesk_db, research, scoring, server, web

PAGE = ('<html><title>Acme Hosting | Home</title><a href="mailto:procurement@acme.test">mail</a>'
        '<a href="tel:+44 (0)1753 000123">call</a><a href="https://wa.me/447700900123">wa</a>'
        '<p>Our data centre offers colocation and server hosting. Jane Smith, IT Manager</p></html>')


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.old = db.PATH, config.DATA, enrich.mx_status, enrich.crawl
        db.PATH, config.DATA = Path(self.tmp.name) / "t.db", Path(self.tmp.name)
        enrich.mx_status = lambda d: "ok"
        os.environ["SMTP_HOST"] = ""
        os.environ["HUNTER_API_KEY"] = ""
        db.init()
        e, p, w, ppl = enrich.extract("https://acme.test", PAGE)
        enrich.crawl = lambda u: {"url": u, "emails": e, "phones": p, "whatsapp": w, "people": ppl,
                                  "text": web.text(PAGE), "postcode": "", "title": "Acme Hosting"}
        self.rid = db.insert("research", strategy="category", selection="servers", label="Servers", source="test",
                             data={"segments": [{"id": "data_centres", "name": "Data Centres", "strength": 90}],
                                   "applications": []}, created_at=db.now())

    def tearDown(self):
        db.PATH, config.DATA, enrich.mx_status, enrich.crawl = self.old
        self.tmp.cleanup()

    def add(self, **kw):
        cand = {"name": "Acme Hosting", "website": "https://acme.test", "country": "United Kingdom", **kw}
        return discovery.process(cand, {"id": self.rid, "label": "Servers"}, "data_centres")


class Tests(Base):
    def test_discovery_dedupes_scores_and_keeps_evidence(self):
        self.assertEqual(self.add(), "saved")
        self.assertEqual(self.add(website="http://www.acme.test/"), "duplicate")
        self.assertEqual(db.one("SELECT COUNT(*) n FROM companies")["n"], 1)
        m = db.one("SELECT * FROM matches")
        self.assertEqual((m["verified"], m["rating"]), (1, "High-Potential"))

    def test_rejects_without_country_evidence_or_when_excluded(self):
        self.assertIn("rejected", self.add(country=""))
        enrich.crawl = lambda u: None
        self.assertIn("rejected", self.add())
        db.run("INSERT INTO exclusions VALUES('acme.test','x','now')")
        self.assertEqual(self.add(), "excluded")

    def test_competitor_detection(self):
        kind, _ = discovery.classify("Add to basket graphics card processor motherboard SSD")
        self.assertEqual(kind, "competitor")
        self.assertEqual(discovery.classify("We run a data centre with servers")[0], "lead")

    def test_contacts(self):
        self.add()
        k = db.one("SELECT * FROM contacts WHERE email='procurement@acme.test'")
        self.assertEqual((k["generic"], k["phone"], k["whatsapp"]), (1, "+441753000123", "+447700900123"))
        self.assertTrue(db.one("SELECT 1 FROM contacts WHERE name='Jane Smith'"))
        self.assertEqual(enrich.verify_email("bad@@x")[0], "invalid")
        self.assertIsNone(enrich.check_phone("12", "United Kingdom"))

    def test_email_needs_approval_and_respects_opt_out(self):
        self.add()
        c = db.one("SELECT id FROM companies")["id"]
        k = db.one("SELECT id FROM contacts WHERE email!=''")["id"]
        real, outreach.ai.ask_json = outreach.ai.ask_json, lambda *a, **k: (None, None)
        try:
            mid = outreach.draft(c, self.rid, "email", k)
        finally:
            outreach.ai.ask_json = real
        with self.assertRaisesRegex(ValueError, "Approve the message"):
            outreach.send(mid)
        outreach.approve(mid)
        with self.assertRaisesRegex(ValueError, "Approve the contact"):
            outreach.send(mid)
        db.run("UPDATE contacts SET approved=1")
        self.assertEqual(outreach.send(mid)["status"], "test_saved")
        outreach.approve(mid)
        outreach.opt_out("procurement@acme.test")
        with self.assertRaises(ValueError):
            outreach.send(mid)
        self.assertNotIn(b"procurement@", server.export_csv("contacts", {}))

    def test_inbound_classification(self):
        msg = lambda f, s, b: email.message_from_string(f"From: {f}\nSubject: {s}\n\n{b}")
        self.assertEqual(outreach.classify_inbound(msg("a@b.com", "Re: x", "UNSUBSCRIBE"))[0], "optout")
        self.assertEqual(outreach.classify_inbound(
            msg("a@b.com", "Re: x", "Yes please\n> reply with UNSUBSCRIBE"))[0], "reply")
        self.assertEqual(outreach.classify_inbound(
            msg("mailer-daemon@x.com", "Failed", "Final-Recipient: rfc822; z@b.com")), ("bounce", "z@b.com"))

    def test_database_backup_import(self):
        sql = ("insert  into `categories`(`id`,`name`,`slug`,`status`,`parent_id`,`is_industry`) values \n"
               "(1,'Memory','mem','Published',0,0),\n(2,'DDR4','ddr4','Published',1,0),\n"
               "(3,'Marine','marine','Published',0,1);\n"
               "insert  into `users`(`id`,`email`) values \n(1,'private@example.com');\n"
               "insert  into `products`(`id`,`name`,`slug`,`status`,`deleted_at`,`price_gbp`,`cost_price`) values \n"
               "(10,'Stick (8GB); it\\'s','a','Published',NULL,5,1),\n(11,'Draft','b','Draft',NULL,5,1),(12,'Twin','a','Published',NULL,5,1);\n"
               "insert  into `product_categories`(`id`,`product_id`,`category_id`) values \n(1,10,2),(2,10,3),(3,11,2);\n")
        path = Path(self.tmp.name) / "dump.sql"
        path.write_text(sql, encoding="utf-8")
        res = pondesk_db.import_dump(path=path)
        self.assertEqual((res["categories"], res["products"]), (3, 2))
        self.assertEqual(db.one("SELECT COUNT(*) n FROM products")["n"], 2)
        self.assertEqual([p["name"] for p in catalog.products_in("mem")], ["Stick (8GB); it's"])
        self.assertEqual(catalog.categories_of_products_in("marine")[0]["name"], "DDR4")
        self.assertEqual({c["name"]: c["products"] for c in catalog.tree()}, {"Memory": 1, "DDR4": 1, "Marine": 1})

    def test_research_saves_quick_result_then_ai_improves_it(self):
        db.run("INSERT INTO categories(slug,name,url,is_industry) VALUES('gpu','Graphics Cards','u',0)")
        db.run("INSERT INTO products(url,name) VALUES('p1','Card')")
        db.run("INSERT INTO product_categories VALUES('gpu','p1')")
        gate = threading.Event()

        def slow_ai(*a, **k):
            gate.wait(5)
            return {"summary": "from AI"}, "ollama"

        real, research.ai.ask_json = research.ai.ask_json, slow_ai
        try:
            rid = research.run_research("category", "gpu")["id"]
            self.assertEqual(research.get(rid)["source"], research.RUNNING)
            gate.set()
            for _ in range(100):
                if research.get(rid)["source"] == "ollama":
                    break
                time.sleep(0.05)
            r = research.get(rid)
            self.assertEqual((r["source"], r["data"]["summary"], r["data"]["product_count"]), ("ollama", "from AI", 1))
        finally:
            research.ai.ask_json = real

    def test_company_search_uses_the_ask_api(self):
        seen = {}

        class Api(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                seen["auth"] = self.headers["Authorization"]
                seen["body"] = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                reply = 'Here:\n```json\n{"companies":[{"name":"Acme Hosting","website":"https://acme.test"}]}\n```'
                out = json.dumps({"result": reply, "session_id": "s"}).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(out)))
                self.end_headers()
                self.wfile.write(out)

        srv = HTTPServer(("127.0.0.1", 0), Api)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        old = {k: os.environ.get(k, "") for k in ("WINSTON_API_URL", "WINSTON_API_TOKEN")}
        os.environ.update(WINSTON_API_URL=f"http://127.0.0.1:{srv.server_address[1]}/api/ask", WINSTON_API_TOKEN="t")
        ai._down_until.clear()
        try:
            out = discovery.discover({"research_id": self.rid, "countries": ["United Kingdom"]})
        finally:
            os.environ.update(old)
            srv.shutdown()
            srv.server_close()
        self.assertEqual(out["outcomes"], {"saved": 1})
        self.assertEqual(seen["auth"], "Bearer t")
        self.assertIn("Search the web", seen["body"]["prompt"])

    def test_product_parsing_and_types(self):
        p = catalog.parse_product('<script type="application/ld+json">{"@type":"Product","name":"A","offers":'
                                  '{"price":"10.5","priceCurrency":"GBP"}}</script>')
        self.assertEqual((p["price"], p["currency"]), (10.5, "GBP"))
        self.assertEqual(knowledge.product_type("Graphics Cards")[0], "Graphics / compute accelerator")

    def test_private_addresses_are_not_fetched(self):
        self.assertIsNone(web.fetch("http://127.0.0.1:11434/api/tags"))


if __name__ == "__main__":
    unittest.main()
