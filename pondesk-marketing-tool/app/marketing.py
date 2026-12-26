"""Social content and sales promotions. Commercial terms always need a person's approval."""
from . import ai, db, research

PROMOTIONS = ["Special product offer", "Volume purchasing offer", "Bulk order promotion", "Seasonal campaign",
              "New product announcement", "Product bundle promotion", "Limited-time business offer",
              "Manufacturer-led promotion", "LinkedIn post", "Facebook post", "Instagram post", "X post",
              "YouTube video outline", "Industry campaign plan"]


def create(research_id, kind):
    rs = research.get(research_id)
    if not rs or kind not in PROMOTIONS:
        raise ValueError("Choose research and a content type")
    label = rs["label"]
    audience = ", ".join(s["name"] for s in rs["data"]["segments"][:3])
    title = f"{kind}: {label}"
    body = (f"{label} for {audience}.\n\nPONDESK supplies businesses with the hardware behind "
            f"{', '.join(rs['data'].get('applications', [])[:2]).lower() or 'their projects'}.\n"
            "Request a quotation at https://pondesk.com\n\n[Offer details to be confirmed]")
    reply, _ = ai.ask_json(
        f"Write a {kind} for PONDESK about {label}, audience: {audience}. No prices, discounts, stock or dates: put "
        '[TO BE CONFIRMED] where needed. JSON: {"title": str, "body": str}')
    if reply and reply.get("body"):
        title, body = str(reply.get("title") or title), str(reply["body"])
    return db.insert("promotions", type=kind, research_id=research_id, title=title, body=body,
                     terms="Price / discount / availability: not set", created_at=db.now())
