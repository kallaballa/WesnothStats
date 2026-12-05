import base64
import html as _html
import json
import re
import urllib.parse
import urllib.request

_UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
       "(KHTML, like Gecko) Chrome/120 Safari/537.36")
_STOP = {"the", "a", "an", "of", "to", "in", "on", "for", "and", "or", "is",
         "how", "what", "with", "vs", "at", "by"}

# HTTP statuses that mean "the engine showed an anti-bot challenge" rather than
# "the query had no results".  DuckDuckGo answers a headless client with 202.
_CHALLENGE = {202, 403, 429}


def _get(url, timeout, data=None, headers=None):
    h = {"User-Agent": _UA, "Accept": "text/html,application/json,*/*",
         "Accept-Language": "en-US,en;q=0.9"}
    if headers:
        h.update(headers)
    req = urllib.request.Request(url, data=data, headers=h)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.status, resp.read().decode("utf-8", "replace")


def _strip_tags(s):
    s = re.sub(r"<[^>]+>", "", s)
    return re.sub(r"\s+", " ", _html.unescape(s)).strip()


def _unwrap(url):
    u = _html.unescape(url)
    if "bing.com/ck/a" in u:
        m = re.search(r"[?&]u=a1([A-Za-z0-9_\-]+)", u)
        if m:
            b = m.group(1) + "=" * (-len(m.group(1)) % 4)
            try:
                return base64.urlsafe_b64decode(b).decode("utf-8", "replace")
            except Exception:
                pass
    if "uddg=" in u:
        return urllib.parse.unquote(u.split("uddg=", 1)[1].split("&", 1)[0])
    return u


def _ddg_html(query, limit, timeout):
    q = urllib.parse.quote_plus(query)
    status, body = _get("https://html.duckduckgo.com/html/?q=" + q, timeout)
    results = []
    for m in re.finditer(
            r'<a[^>]+class="result__a"[^>]*href="(?P<u>[^"]+)"[^>]*>(?P<t>.*?)</a>'
            r'(?:.*?class="result__snippet"[^>]*>(?P<s>.*?)</a>)?', body, re.S):
        results.append({"title": _strip_tags(m.group("t")),
                        "url": _unwrap(m.group("u")),
                        "snippet": _strip_tags(m.group("s") or "")})
        if len(results) >= limit:
            break
    return status, results


def _ddg_lite(query, limit, timeout):
    q = urllib.parse.quote_plus(query)
    status, body = _get("https://lite.duckduckgo.com/lite/?q=" + q, timeout)
    results = []
    for m in re.finditer(r'<a[^>]+class="result-link"[^>]*href="(?P<u>[^"]+)"[^>]*>(?P<t>.*?)</a>',
                         body, re.S):
        results.append({"title": _strip_tags(m.group("t")),
                        "url": _unwrap(m.group("u")), "snippet": ""})
        if len(results) >= limit:
            break
    return status, results


def _bing(query, limit, timeout):
    q = urllib.parse.quote_plus(query)
    status, body = _get("https://www.bing.com/search?q=" + q, timeout)
    results = []
    for m in re.finditer(r'<li class="b_algo".*?<h2><a[^>]+href="(?P<u>[^"]+)"[^>]*>'
                         r'(?P<t>.*?)</a></h2>(?:.*?<p[^>]*>(?P<s>.*?)</p>)?', body, re.S):
        results.append({"title": _strip_tags(m.group("t")),
                        "url": _unwrap(m.group("u")),
                        "snippet": _strip_tags(m.group("s") or "")})
        if len(results) >= limit:
            break
    return status, results


def _ddg_api(query, limit, timeout):
    """DuckDuckGo Instant Answer API — the one engine that keeps working here.

    The HTML endpoints answer headless clients with a 202 challenge, and Bing
    serves off-topic pages for long-tail queries; the Instant Answer API instead
    returns a clean entity abstract (usually Wikipedia) plus related topics.  It
    only answers *entity* queries (an empty result is normal for a general
    query), so it is a knowledge-answer source, not a general SERP, and it is
    labelled ``kind: "answer"`` in the payload.
    """
    q = urllib.parse.quote_plus(query)
    url = ("https://api.duckduckgo.com/?q=" + q +
           "&format=json&no_html=1&no_redirect=1&t=agenticos")
    status, body = _get(url, timeout)
    results = []
    try:
        data = json.loads(body)
    except ValueError:
        return status, results
    abstract = (data.get("AbstractText") or data.get("Answer") or "").strip()
    if abstract:
        results.append({"title": data.get("Heading") or query,
                        "url": data.get("AbstractURL") or "",
                        "snippet": _strip_tags(abstract),
                        "kind": "answer",
                        "source": data.get("AbstractSource") or ""})

    def add_topics(topics):
        for t in topics:
            if not isinstance(t, dict):
                continue
            if t.get("Topics"):
                add_topics(t["Topics"])
                continue
            u = t.get("FirstURL") or ""
            txt = _strip_tags(t.get("Text") or "")
            if u and txt and len(results) < limit:
                results.append({"title": txt.split(" - ")[0][:120], "url": u,
                                "snippet": txt, "kind": "related"})

    add_topics(data.get("RelatedTopics") or [])
    return status, results


_ENGINES = {"ddg-html": _ddg_html, "ddg-lite": _ddg_lite, "bing": _bing,
            "ddg-api": _ddg_api}


def _relevance(query, r):
    toks = [t for t in re.findall(r"\w+", query.lower()) if t not in _STOP and len(t) > 1]
    if not toks:
        return 0.0
    hay = (r.get("title", "") + " " + r.get("snippet", "") + " " +
           r.get("url", "")).lower()
    hit = sum(1 for t in toks if t in hay)
    return round(hit / float(len(toks)), 3)


def run(input, ctx):
    query = input.get("query")
    if not query:
        return {"error": "query is required"}
    engines = input.get("engines") or ["ddg-html", "ddg-lite", "ddg-api", "bing"]
    limit = int(input.get("limit") or 10)
    timeout = float(input.get("timeout_ms") or 20000) / 1000.0

    tried, merged, seen = [], [], set()
    for name in engines:
        fn = _ENGINES.get(name)
        if not fn:
            tried.append({"engine": name, "status": "unknown-engine"})
            continue
        try:
            status, res = fn(query, limit * 2, timeout)
            if res:
                st = "ok"
            elif status in _CHALLENGE:
                # 202/403/429 is an anti-bot challenge, not "no matches" — say so,
                # so a caller does not read a blocked engine as a real zero.
                st = "challenge"
            else:
                st = "empty"
            tried.append({"engine": name, "status": st, "http": status, "n": len(res)})
            for r in res:
                if r["url"] and r["url"] not in seen:
                    seen.add(r["url"])
                    merged.append({**r, "engine": name})
        except Exception as e:
            tried.append({"engine": name, "status": "error", "detail": str(e)[:200]})

    for r in merged:
        r["relevance"] = _relevance(query, r)
    merged.sort(key=lambda r: (-r["relevance"],))

    # An engine that answered with a challenge contributes nothing; when the only
    # surviving results are off-topic (relevance 0) they are still better than an
    # empty list for a human, so they are kept but the payload says so loudly.
    best = merged[0]["relevance"] if merged else 0.0
    weak = bool(merged) and best < 0.34
    blocked = [t["engine"] for t in tried if t["status"] == "challenge"]
    degraded = len(merged) < limit or any(t["status"] not in ("ok",) for t in tried) or weak
    notes = []
    if len(merged) < limit:
        notes.append("fewer than limit results; never padded")
    if blocked:
        notes.append("engines returned an anti-bot challenge: " + ", ".join(blocked))
    if weak:
        notes.append("no result matches the query well — results are off-topic")
    out = {"query": query, "results": merged[:limit], "n": min(len(merged), limit),
           "tried": tried, "degraded": degraded}
    if notes:
        out["note"] = "; ".join(notes)
    return out
