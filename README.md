# PONDESK Marketing Intelligence Tool

Start: double-click `run.bat` (or `python run.py`). Open http://127.0.0.1:8600. Python 3.11+, no packages to install.

## Catalogue
Categories, industries and products come only from the PONDESK database backup named in `PONDESK_DB_DUMP`.
For newer data, point it at a newer backup and press **Reload database**. Only catalogue tables are read.

## Workflow
1. **Research**: choose a category, industry or product and analyse the market.
2. **Discover**: pick a segment, countries, city/postcode. Each company is checked against its website.
3. **Leads**: review score and evidence, approve contacts, set status and follow-up, log calls.
4. **Outreach**: edit a draft, approve it, send. Social posts and promotions are drafts for approval.
5. **Competitors**: add competitor websites, compare prices, generate a report, keep an exclusion list.

## Settings (`.env`, restart after changes)
| Setting | Purpose |
|---|---|
| WINSTON_API_URL / TOKEN | AI with web search (first choice) |
| OLLAMA_URL / MODEL | local AI fallback, no web search, slow on CPU |
| HUNTER_API_KEY | mailbox-level email verification (optional) |
| SERPER_API_KEY | Google results for company search (optional) |
| SMTP_* / SENDER_EMAIL | real sending. Empty = test mode, emails saved to `data/outbox` |
| IMAP_* | reading replies, bounces and UNSUBSCRIBE (use "Check inbox") |

Never commit or share `.env`: it holds your API token.

## Limits of this version
- Phone numbers are checked for format only. Without Hunter, only the email domain is checked.
- Price comparison works on two product URLs you give it, where the page publishes price data.
- A competitor report is generated weekly while the app is running, and on request.
- Social posts are not published automatically.
- CRM is built in (SQLite); no external CRM is connected.
- "Delivered" means accepted by the mail server and not bounced.

## Before real outreach
- Use a separate sending domain with SPF, DKIM and DMARC.
- Check your email provider allows cold B2B email. Brevo requires opted-in contacts.
- Germany, Italy, Spain and some other markets need prior consent; the tool warns, you decide.
- UK: sole traders and some partnerships need consent; limited companies can be emailed with an opt-out.

## Tests
`python -m unittest discover -s tests -t .`
