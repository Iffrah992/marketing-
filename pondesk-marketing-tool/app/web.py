"""Polite page fetching: robots.txt respected, private addresses refused, size capped."""
import html
import ipaddress
import re
import socket
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser

UA = "Mozilla/5.0 (compatible; PondeskResearchBot/1.0)"
_robots = {}


def domain(url):
    if not url:
        return ""
    if "//" not in url:
        url = "https://" + url
    host = (urllib.parse.urlsplit(url).hostname or "").lower()
    return host[4:] if host.startswith("www.") else host


def _public(url):
    p = urllib.parse.urlsplit(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        return False
    try:
        infos = socket.getaddrinfo(p.hostname, None)
    except OSError:
        return False
    return all(ipaddress.ip_address(i[4][0].split("%")[0]).is_global for i in infos)


class _Guard(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not _public(newurl):
            return None
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_opener = urllib.request.build_opener(_Guard)


def _get(url, timeout, limit):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "en-GB,en"})
    with _opener.open(req, timeout=timeout) as r:
        raw = r.read(limit)
        return r.geturl(), raw.decode(r.headers.get_content_charset() or "utf-8", "replace")


def allowed(url):
    p = urllib.parse.urlsplit(url)
    base = f"{p.scheme}://{p.netloc}"
    if base not in _robots:
        rp = urllib.robotparser.RobotFileParser()
        try:
            rp.parse(_get(base + "/robots.txt", 10, 200_000)[1].splitlines())
        except urllib.error.HTTPError as e:
            rp.parse(["User-agent: *", "Disallow: /"] if e.code in (401, 403) else [])
        except Exception:
            rp.parse([])
        _robots[base] = rp
    return _robots[base].can_fetch("PondeskResearchBot", url)


def fetch(url, timeout=20, limit=12_000_000):
    """Return (final_url, html) or None."""
    if not url:
        return None
    if "//" not in url:
        url = "https://" + url
    url = urllib.parse.quote(url, safe=":/?&=%#[]@!$'()*+,;-._~")
    try:
        if not _public(url) or not allowed(url):
            return None
        return _get(url, timeout, limit)
    except Exception:
        return None


def text(page):
    page = re.sub(r"(?is)<(script|style|noscript|svg).*?</\1>", " ", page)
    page = re.sub(r"(?s)<[^>]+>", " ", page)
    return re.sub(r"\s+", " ", html.unescape(page)).strip()


def links(base, page):
    out = []
    for href, label in re.findall(r'(?is)<a\b[^>]*href=["\']([^"\']+)["\'][^>]*>(.*?)</a>', page):
        out.append((urllib.parse.urljoin(base, html.unescape(href)), text(label)))
    return out
