"""AI providers: the winston-tool API (Claude with web search) first, local Ollama as fallback."""
import json
import re
import time
import urllib.error
import urllib.request

from . import config

_down_until = {}
last_error = {}


def _post(url, payload, headers, timeout):
    req = urllib.request.Request(url, json.dumps(payload).encode(),
                                 {"Content-Type": "application/json", "User-Agent": "pondesk-tool", **headers})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def _winston(prompt, system):
    token = config.get("WINSTON_API_TOKEN")
    if not token:
        raise RuntimeError("WINSTON_API_TOKEN is empty")
    body = {"prompt": prompt}
    if system:
        body["system"] = system
    return _post(config.get("WINSTON_API_URL"), body, {"Authorization": "Bearer " + token}, 420)["result"]


def _ollama(prompt, system):
    msgs = ([{"role": "system", "content": system}] if system else []) + [{"role": "user", "content": prompt}]
    return _post(config.get("OLLAMA_URL", "http://127.0.0.1:11434") + "/api/chat",
                 {"model": config.get("OLLAMA_MODEL", "qwen3:4b-instruct"), "messages": msgs, "stream": False,
                  "format": "json", "think": False, "options": {"num_ctx": 8192, "temperature": 0.2}},
                 {}, 600)["message"]["content"]


PROVIDERS = {"winston": _winston, "ollama": _ollama}


def parse_json(s):
    s = re.sub(r"(?s)<think>.*?</think>", "", s or "")
    m = re.search(r"(?s)[\[{].*[\]}]", s)
    if not m:
        return None
    try:
        return json.loads(m.group())
    except ValueError:
        return None


def ask_json(prompt, system="", web=False):
    """Return (dict, provider) or (None, None). web=True requires a provider that can search the web."""
    system = (system + "\nReply with one valid JSON object only. Never invent companies, people, URLs or prices.").strip()
    for name in (["winston"] if web else ["winston", "ollama"]):
        if _down_until.get(name, 0) > time.time():
            continue
        try:
            data = parse_json(PROVIDERS[name](prompt, system))
            if isinstance(data, dict):
                last_error.pop(name, None)
                return data, name
            last_error[name] = "reply was not JSON"
        except (urllib.error.URLError, OSError, RuntimeError, KeyError, ValueError) as e:
            last_error[name] = str(e)[:200]
            _down_until[name] = time.time() + 60
    return None, None


def status():
    out = {}
    for name, url in (("winston", config.get("WINSTON_API_URL").replace("/api/ask", "/health")),
                      ("ollama", config.get("OLLAMA_URL") + "/api/tags")):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "pondesk-tool"}),
                                        timeout=6):
                out[name] = {"ok": True}
        except Exception as e:
            out[name] = {"ok": False, "error": str(e)[:160]}
    return out
