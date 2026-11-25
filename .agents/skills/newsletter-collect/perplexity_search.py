#!/usr/bin/env python3
"""Find a client's news for the past week via the Perplexity Search API. Prints a JSON list.

  perplexity_search.py --industry "consumer lending" --topics "CFPB enforcement; state licensing" \
                       [--domains americanbanker.com,bankingdive.com] [--exclude links.txt]
  perplexity_search.py --selftest

Needs PERPLEXITY_API_KEY in the environment or in a .env file next to this script.
Runs one open-web search per batch of topics, plus one restricted to --domains if given.
--exclude is a file of URLs already in the client's database, one per line; hits matching
any of them are dropped, so the same article is never returned twice.
Results are raw search hits (real URLs, no generated text); ranking is the caller's job.
"""
import argparse
import json
import os
import pathlib
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

API = "https://api.perplexity.ai/search"


def api_key():
    key = os.environ.get("PERPLEXITY_API_KEY")
    env = pathlib.Path(__file__).with_name(".env")
    if not key and env.exists():
        for line in env.read_text().splitlines():
            name, _, value = line.partition("=")
            if name.strip() == "PERPLEXITY_API_KEY":
                key = value.strip().strip("\"'")
    if not key:
        sys.exit("PERPLEXITY_API_KEY not set (environment or .env next to this script)")
    return key


def payloads(industry, topics, domains=None):
    """One request body per 5 topics (the API takes at most 5 queries per call)."""
    queries = [f"{t.strip()} {industry} news" for t in topics.split(";") if t.strip()]
    for i in range(0, len(queries), 5):
        body = {"query": queries[i:i + 5], "max_results": 20, "search_recency_filter": "week"}
        if domains:
            body["search_domain_filter"] = domains[:200]  # API limit
        yield body


TRACKING = re.compile(r"^(utm_|fbclid$|gclid$|mc_cid$|mc_eid$|ref$|cmpid$)")


def norm(url):
    """Same article -> same key: ignores scheme, www., case, trailing slash, fragment, tracking params."""
    u = urllib.parse.urlparse(url.strip())
    query = urllib.parse.urlencode(
        sorted((k, v) for k, v in urllib.parse.parse_qsl(u.query) if not TRACKING.match(k.lower()))
    )
    return (u.netloc.lower().removeprefix("www.") + u.path.rstrip("/").lower() + ("?" + query if query else ""))


def parse(resp):
    return [
        {
            "title": r["title"],
            "url": r["url"],
            "source": urllib.parse.urlparse(r["url"]).netloc.removeprefix("www."),
            "published": r.get("date") or "",
            "summary": r.get("snippet", "")[:500],
        }
        for r in resp.get("results", [])
    ]


def search(body, key):
    req = urllib.request.Request(
        API, json.dumps(body).encode(),
        {"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return parse(json.load(r))
    except urllib.error.HTTPError as e:
        sys.exit(f"Perplexity API error {e.code}: {e.read()[:300].decode(errors='replace')}")


def dedupe(items, existing=()):
    seen, out = {norm(u) for u in existing if u.strip()}, []
    for i in items:
        if norm(i["url"]) not in seen:
            seen.add(norm(i["url"]))
            out.append(i)
    return out


def selftest():
    resp = {"results": [
        {"title": "A", "url": "https://www.a.com/x/", "snippet": "s", "date": "2026-11-18"},
        {"title": "A again", "url": "https://www.a.com/x", "snippet": "s", "date": None},
    ]}
    items = dedupe(parse(resp))
    assert [i["title"] for i in items] == ["A"], "same URL must appear once"
    assert items[0]["source"] == "a.com"
    assert norm("http://A.com/x?utm_source=n&id=2#top") == norm("https://www.a.com/x/?id=2")
    assert norm("https://a.com/x?id=1") != norm("https://a.com/x?id=2"), "real params must count"
    assert dedupe(parse(resp), existing=["http://a.com/x?utm_medium=email\n"]) == [], "existing links are dropped"
    bodies = list(payloads("ind", "t1; t2; t3; t4; t5; t6"))
    assert [len(b["query"]) for b in bodies] == [5, 1], "max 5 queries per call"
    assert "search_domain_filter" not in bodies[0]
    assert next(payloads("i", "t", ["d.com"]))["search_domain_filter"] == ["d.com"]
    print("ok")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--industry")
    p.add_argument("--topics")
    p.add_argument("--domains", default="")
    p.add_argument("--exclude", help="file of URLs already in the database, one per line")
    p.add_argument("--selftest", action="store_true")
    a = p.parse_args()
    if a.selftest:
        return selftest()
    if not (a.industry and a.topics):
        p.error("--industry and --topics are required")
    existing = pathlib.Path(a.exclude).read_text().splitlines() if a.exclude else []
    key = api_key()
    domains = [d.strip() for d in a.domains.split(",") if d.strip()]
    items = []
    for body in payloads(a.industry, a.topics):
        items += search(body, key)
    if domains:
        for body in payloads(a.industry, a.topics, domains):
            items += search(body, key)
    print(json.dumps(dedupe(items, existing), indent=2))


if __name__ == "__main__":
    main()
