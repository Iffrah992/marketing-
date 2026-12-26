"""Market research and segmentation for a category, industry or product (run before company discovery)."""
import json
import threading
import traceback

from . import ai, catalog, db, knowledge


def _baseline(label, context):
    ptype, market, apps, segs = knowledge.product_type(context)
    segments = []
    for rank, sid in enumerate(segs):
        name, customers, buyers, titles, _, keywords = knowledge.SEGMENTS[sid]
        segments.append({"id": sid, "name": name, "customers": customers, "strength": max(40, 90 - rank * 10),
                         "why": f"Typical use of {ptype.lower()}: {', '.join(apps[:2]).lower()}",
                         "buyer_types": buyers, "titles": titles})
    return {"product_type": ptype, "market": market, "applications": apps,
            "likely_buyers": [s["customers"] for s in segments],
            "suitability": ["Commercial", "Enterprise"] + (["Industrial"] if "Industrial" in ptype + market else []),
            "segments": segments, "summary": f"{label}: {ptype} in the {market} market."}


RUNNING = "quick rules (AI still working)"
_pending = set()


def _save(strategy, selection, label, data, source):
    db.run("INSERT INTO research(strategy,selection,label,data,source,created_at) VALUES(?,?,?,?,?,?) "
           "ON CONFLICT(strategy,selection) DO UPDATE SET data=excluded.data, source=excluded.source, "
           "label=excluded.label, created_at=excluded.created_at",
           strategy, selection, label, json.dumps(data), source, db.now())
    return db.one("SELECT id FROM research WHERE strategy=? AND selection=?", strategy, selection)


def run_research(strategy, selection, markets=None, progress=lambda m: None):
    markets = [m for m in markets or [] if m in knowledge.COUNTRIES] or ["United Kingdom"]
    products, label, extra, sid, relevant = [], selection, "", "", []
    if strategy in ("category", "industry"):
        cat = db.one("SELECT * FROM categories WHERE slug=? AND is_industry=?", selection, int(strategy == "industry"))
        if not cat:
            raise ValueError(f"Unknown {strategy}")
        label = cat["name"]
        products = catalog.products_in(selection)
        if not products:
            raise ValueError(f"No products in this {strategy} in the PONDESK database")
        extra = f"{len(products)} products, e.g. " + "; ".join(p["name"] for p in products[:25])
        context = label + " " + cat["url"]
        if strategy == "industry":
            sid = knowledge.industry_segment(label)
            relevant = catalog.categories_of_products_in(selection)
            extra += ". PONDESK product categories used in this industry: " + ", ".join(c["name"] for c in relevant)
    elif strategy == "product":
        p = catalog.detail(selection)
        label, products = p["name"], [p]
        names = " ".join(r["name"] for r in db.q("SELECT c.name FROM product_categories pc JOIN categories c ON "
                                                 "c.slug=pc.category WHERE pc.product_url=? AND c.is_industry=0", p["url"]))
        extra = f"Brand {p['brand']}, part number {p['mpn']}, categories {names}. {(p['description'] or '')[:1500]}"
        context = names + " " + label
    else:
        raise ValueError("Unknown strategy")

    if strategy == "industry":
        name, customers, buyers, titles, _, _ = knowledge.SEGMENTS[sid]
        data = {"product_type": "Industry campaign", "market": label, "applications": [],
                "likely_buyers": [customers], "suitability": ["Commercial", "Enterprise", "Industrial"],
                "relevant_categories": relevant,
                "segments": [{"id": sid, "name": name, "customers": customers, "strength": 90,
                              "why": f"Selected industry: {label}", "buyer_types": buyers, "titles": titles}],
                "summary": f"{label}: {len(products)} PONDESK products in {len(relevant)} categories."}
    else:
        data = _baseline(label, context)
    data["markets"] = markets
    data["sample_products"] = [{"name": p["name"], "url": p["url"]} for p in products[:15]]

    data["product_count"] = len(products)
    row = _save(strategy, selection, label, data, RUNNING)
    key = (strategy, selection, tuple(markets))
    if key not in _pending:  # one AI analysis at a time for the same request
        _pending.add(key)
        threading.Thread(target=_enhance, args=(key, label, extra, data), daemon=True).start()
    return row


def _enhance(key, label, extra, data):
    """Slow AI pass: improves the saved rule-based analysis when it finishes."""
    strategy, selection, markets = key
    source = "built-in rules"
    try:
        ids = ", ".join(f"{k}={v[0]}" for k, v in knowledge.SEGMENTS.items())
        reply, provider = ai.ask_json(
            f"You are a B2B market analyst for PONDESK, a UK IT hardware seller. Analyse this {strategy}: {label}. Target markets: {', '.join(markets)}\n"
            f"Details: {extra}\nAllowed segment ids: {ids}\n"
            'JSON shape: {"summary": str, "product_type": str, "market": str, "applications": [str], '
            '"likely_buyers": [str], "suitability": [subset of Commercial, Industrial, Enterprise, Consumer], '
            '"segments": [{"id": one allowed id, "strength": 0-100, "why": str}]}')
        if reply:
            for k in ("summary", "product_type", "market"):
                if isinstance(reply.get(k), str) and reply[k]:
                    data[k] = reply[k]
            for k in ("applications", "likely_buyers", "suitability"):
                if isinstance(reply.get(k), list) and reply[k]:
                    data[k] = [str(x) for x in reply[k]][:10]
            if strategy != "industry":
                segs = {}
                for s in reply.get("segments") or []:
                    sid_ = s.get("id") if isinstance(s, dict) else None
                    if sid_ in knowledge.SEGMENTS and sid_ not in segs:
                        n, cust, buyers, titles, _, _ = knowledge.SEGMENTS[sid_]
                        try:
                            strength = max(0, min(100, int(s.get("strength", 60))))
                        except (TypeError, ValueError):
                            strength = 60
                        segs[sid_] = {"id": sid_, "name": n, "customers": cust, "strength": strength,
                                      "why": str(s.get("why", "")), "buyer_types": buyers, "titles": titles}
                if segs:
                    data["segments"] = sorted(segs.values(), key=lambda s: -s["strength"])
        source = provider or source
    except Exception:
        traceback.print_exc()
    finally:
        _save(strategy, selection, label, data, source)
        _pending.discard(key)


def get(rid):
    r = db.one("SELECT * FROM research WHERE id=?", rid)
    if r:
        r["data"] = json.loads(r["data"])
    return r
