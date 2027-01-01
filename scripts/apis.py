#!/usr/bin/env python3
"""Free no-key API catalog for the beehive bees. English only.

Catalog: scripts/free_apis.json -- 169 APIs verified live on
2027-01-01 to answer without an account or API key, 158 of them with
CORS (callable directly from a browser on GitHub Pages). The other 11
(no CORS) and 5 HTTP-only entries are APK-only: a web app fetching
them will be blocked by the browser, so the critic gate flags that.

Bees must only use endpoints from this catalog and never invent one.
"""
import json, re
from pathlib import Path
from urllib.parse import urlparse

_CATALOG = json.loads(
    (Path(__file__).parent / "free_apis.json").read_text())
APIS = _CATALOG["apis"]
VERIFIED = _CATALOG.get("verified", len(APIS))
CORS_OK = _CATALOG.get("cors_ok", sum(1 for a in APIS if a["cors"]))


def _host(url):
    return (urlparse(url).hostname or "").lower()


# host -> catalog entry (first wins; several APIs share a host rarely)
_BY_HOST = {}
for _a in APIS:
    _BY_HOST.setdefault(_host(_a["base"]), _a)
    _BY_HOST.setdefault(_host(_a["example"]), _a)

# Hosts that are fine to reference but are not data APIs: fonts and
# image CDNs the catalog itself lists are already covered above.
_ALLOWED_NON_API_HOSTS = {
    "fonts.googleapis.com", "fonts.gstatic.com",
    # XML/SVG namespaces and schema identifiers are not network
    # calls; flagging them was a false positive on inline SVG.
    "www.w3.org", "w3.org", "schema.org", "www.schema.org",
    "localhost", "127.0.0.1",
}

_URL_RE = re.compile(r"https?://[^\s\"'`<>)\]]+")
_KEY_RE = re.compile(
    r"(api[_-]?key|apikey|access[_-]?token|client[_-]?secret)\s*[:=]",
    re.I)


def catalog_text(categories=None, cors_only=False):
    """Compact one-line-per-API catalog for bee prompts."""
    lines = []
    for a in APIS:
        if categories and a["category"] not in categories:
            continue
        if cors_only and not a["cors"]:
            continue
        flag = "cors" if a["cors"] else "APK-ONLY(no-cors)"
        if not a["https"]:
            flag += ",http-only"
        lines.append(
            f"{a['name']} [{a['category']}] {a['base']} ({flag}) "
            f"returns {a['returns']}; example {a['example']}")
    return "\n".join(lines)


def catalog_summary():
    cats = {}
    for a in APIS:
        cats[a["category"]] = cats.get(a["category"], 0) + 1
    return (f"{VERIFIED} verified free no-key APIs "
            f"({CORS_OK} CORS-ok for web, "
            f"{VERIFIED - CORS_OK} APK-only), categories: "
            + ", ".join(f"{k} {v}" for k, v in sorted(cats.items())))


def external_url_problems(files, typ="web"):
    """Critic gate: every external URL in generated code must be a
    catalog API usable for this output type. Unknown hosts (invented
    endpoints, CDNs, key-requiring APIs) are defects with a fix move.
    Local/relative URLs and data: URIs are fine."""
    problems = []
    code = "\n".join(files.values())
    seen = set()
    for url in _URL_RE.findall(code):
        url = url.rstrip(".,;")
        host = _host(url)
        if not host or host in seen:
            continue
        seen.add(host)
        if host in _ALLOWED_NON_API_HOSTS:
            continue
        entry = _BY_HOST.get(host)
        if entry is None:
            problems.append(
                f"api: external URL host '{host}' ({url[:90]}) is not "
                f"in the verified free-API catalog. Fix: use only a "
                f"catalog endpoint from context/free-apis.md (never "
                f"invent an endpoint, CDN or key-requiring API), or "
                f"drop the external call and compute locally.")
            continue
        if typ == "web" and not entry["cors"]:
            problems.append(
                f"api: '{entry['name']}' ({host}) has no CORS, so a "
                f"browser fetch from GitHub Pages will be blocked. "
                f"Fix: pick a CORS-ok catalog API for web output "
                f"(this one is APK-only), or load it via <img> if it "
                f"is an image.")
        if typ == "web" and not entry["https"]:
            problems.append(
                f"api: '{entry['name']}' ({host}) is HTTP-only; "
                f"GitHub Pages is HTTPS so the browser blocks it as "
                f"mixed content. Fix: pick an HTTPS catalog API for "
                f"web output (this one is APK-only).")
    if _KEY_RE.search(code):
        problems.append(
            "api: code references an API key/token. Fix: beehive apps "
            "use only free no-key catalog APIs; remove the key and "
            "use a catalog endpoint that needs no account.")
    # A fetch with no error handling turns a network failure into a
    # silent blank. Require a visible fallback path in code.
    if re.search(r"\bfetch\s*\(", code) and not re.search(
            r"\.catch\s*\(|catch\s*\(|try\s*\{", code):
        problems.append(
            "api: fetch() without try/catch or .catch -- a network "
            "failure would leave a silent blank. Fix: wrap the call, "
            "show a loading state, and on failure show a visible "
            "error/empty state (never fake data presented as real).")
    return problems[:8]
