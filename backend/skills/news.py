#!/usr/bin/env python3
"""Moneycontrol & NSE Live News & Event Intelligence for PAAVAN ALGO (IST, INR).

Connects live Moneycontrol RSS feeds (latestnews, MCtopnews, marketreports, results),
Google News India RSS fallback, Yahoo Finance India RSS, and NSE corporate announcements.
Maps headlines to NSE stock symbols and scores Indian market catalysts.
"""

import argparse
import datetime as _dt
import email.utils
import gzip
import hashlib
import json
import re
import sys
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

import feedparser
import httpx

from skills.india_market import (
    NIFTY50_UNIVERSE,
    bare_nse_symbol,
    format_inr,
    live_quote_yf,
    normalize_nse_symbol,
    nse_api_get,
    to_ist,
)

MONEYCONTROL_FEEDS = [
    ("Moneycontrol Top News", "https://www.moneycontrol.com/rss/MCtopnews.xml"),
    ("Moneycontrol Market Reports", "https://www.moneycontrol.com/rss/marketreports.xml"),
    ("Moneycontrol Latest", "https://www.moneycontrol.com/rss/latestnews.xml"),
    ("Moneycontrol Results", "https://www.moneycontrol.com/rss/results.xml"),
]
GOOGLE_NEWS_IN = "https://news.google.com/rss/search?q=%s&hl=en-IN&gl=IN&ceid=IN:en"
YAHOO_RSS = "https://feeds.finance.yahoo.com/rss/2.0/headline?s=%s&region=IN&lang=en-IN"
BROWSER_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
MOVE_PCT = 2.0

KEYWORDS = [
    ("earnings", r"\bearnings\b|\bresults\b|\bQ[1-4]\b|\bprofit\b|\brevenue\b|\bPAT\b|\bEBITDA\b|\bbeat\b"),
    ("analyst", r"\bupgrade[sd]?\b|\bdowngrade[sd]?\b|target price|\bbuy rating\b|\boutperform\b|\bbrokerage\b"),
    ("deal", r"\bacqui(?:re|res|red|sition)\b|\bmerger\b|\border win\b|\bcontract\b|\bJV\b|\bMoU\b"),
    ("capital", r"\bdividend\b|\bbuyback\b|\bbonus\b|\bsplit\b|\bQIP\b|\bboard meeting\b"),
    ("regulatory", r"\bSEBI\b|\bRBI\b|\bDGCA\b|\bUSFDA\b|\bapproval\b|\bpenalty\b|\bcompliance\b"),
    ("flows", r"\bFII\b|\bDII\b|\bFPI\b|\bbulk deal\b|\bblock deal\b|\bpromoter\b"),
    ("macro", r"\bNifty\b|\bBank Nifty\b|\bSensex\b|\bRepo\b|\binflation\b|\bGDP\b|\bIndia VIX\b|\bRupee\b"),
    ("risk", r"\bresign|\bprobe\b|\binvestigation\b|\bfraud\b|\bdefault\b|\bdowntime\b|\bcrash\b"),
]

# Prebuild fast NSE symbol mapper from NIFTY50_UNIVERSE
_SYM_ALIASES = []
for _sym, _name, _ in NIFTY50_UNIVERSE:
    _bare = bare_nse_symbol(_sym)
    _first_word = _name.split()[0]
    _tokens = [_bare]
    if len(_first_word) >= 4 and _first_word.lower() not in ("tata", "indian", "bharat", "power", "steel", "state", "bank", "life", "central"):
        _tokens.append(_first_word)
    _SYM_ALIASES.append((_sym, _bare, re.compile(r"\b(" + "|".join(re.escape(t) for t in _tokens) + r")\b", re.I)))


def parse_time(value):
    value = (value or "").strip()
    if not value:
        return None
    try:
        d = email.utils.parsedate_to_datetime(value)
    except (TypeError, ValueError, IndexError):
        d = None
    if d is None:
        for fmt in ("%d-%b-%Y %H:%M:%S", "%Y-%m-%d %H:%M:%S", "%a, %d %b %Y %H:%M:%S %z"):
            try:
                d = _dt.datetime.strptime(value, fmt)
                if d.tzinfo is None:
                    d = d.replace(tzinfo=_dt.timezone(_dt.timedelta(hours=5, minutes=30)))
                break
            except ValueError:
                pass
    if d is None:
        try:
            d = _dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=_dt.timezone.utc)
    return d.astimezone(_dt.timezone.utc)


def map_headline_to_nse(title: str, summary: str = "") -> tuple[str, str]:
    hay = f"{title} {summary}"
    if re.search(r"\b(bank\s*nifty|nifty\s*bank)\b", hay, re.I):
        return "^NSEBANK", "BANKNIFTY"
    if re.search(r"\bfinnifty\b", hay, re.I):
        return "NIFTY_FIN_SERVICE.NS", "FINNIFTY"
    if re.search(r"\b(nifty|sensex|dalal street|fii|rbi)\b", hay, re.I):
        return "^NSEI", "NIFTY 50"
    for sym, bare, rx in _SYM_ALIASES:
        if rx.search(hay):
            return sym, bare
    return "^NSEI", "NIFTY 50"


def _fetch_feedparser_url(source_name: str, url: str, default_sym: str = "^NSEI", limit: int = 8):
    items = []
    try:
        with httpx.Client(timeout=10.0, follow_redirects=True, headers={"User-Agent": BROWSER_UA}) as client:
            resp = client.get(url)
            if resp.status_code != 200:
                return []
            parsed = feedparser.parse(resp.text)
    except Exception:
        return []

    for entry in (parsed.entries or [])[:limit]:
        title = re.sub(r"<[^>]+>", "", str(entry.get("title") or "")).strip()
        if not title:
            continue
        desc = re.sub(r"<[^>]+>", "", str(entry.get("summary") or entry.get("description") or "")).strip()
        link = str(entry.get("link") or "")
        pub = str(entry.get("published") or entry.get("updated") or "")
        dt = parse_time(pub)
        sym, disp = map_headline_to_nse(title, desc)
        if default_sym != "^NSEI" and sym == "^NSEI":
            sym, disp = default_sym, bare_nse_symbol(default_sym)
        hay = f"{title} {desc}"
        tags = [label for label, rx in KEYWORDS if re.search(rx, hay, re.I)]
        items.append({
            "id": "mc:" + hashlib.sha1((link or title).encode("utf-8")).hexdigest()[:12],
            "source": source_name,
            "kind": "headline",
            "ticker": sym,
            "display_symbol": disp,
            "title": title[:180],
            "summary": desc[:240],
            "link": link,
            "tags": tags or ["macro"],
            "time_utc": dt.isoformat() if dt else None,
            "time_ist": to_ist(dt).strftime("%Y-%m-%d %H:%M IST") if dt else "Live",
            "_sort_ts": dt.timestamp() if dt else time.time(),
        })
    return items


def fetch_moneycontrol_feeds():
    out = []
    for name, url in MONEYCONTROL_FEEDS:
        out.extend(_fetch_feedparser_url(name, url, limit=7))
    return out


def fetch_google_news_india(query="NSE Nifty stocks India market"):
    url = GOOGLE_NEWS_IN % urllib.parse.quote(query)
    return _fetch_feedparser_url("Google News India", url, limit=8)


def fetch_yahoo_rss(sym):
    ysym = normalize_nse_symbol(sym)
    url = YAHOO_RSS % urllib.parse.quote(ysym, safe="")
    return _fetch_feedparser_url("Yahoo Finance India", url, default_sym=ysym, limit=6)


def fetch_nse_announcements(sym):
    bare = bare_nse_symbol(sym)
    if bare in ("NIFTY 50", "BANKNIFTY", "FINNIFTY", "MIDCPNIFTY", "INDIA VIX", "SENSEX"):
        endpoint = "/api/corporate-announcements?index=equities"
    else:
        endpoint = f"/api/corporate-announcements?index=equities&symbol={urllib.parse.quote(bare)}"
    data = nse_api_get(endpoint, timeout=8)
    if not isinstance(data, list):
        return []
    out = []
    for row in data[:8]:
        desc = row.get("desc") or row.get("attchmntText") or "Corporate Filing"
        subj = row.get("sm_name") or row.get("symbol") or bare
        dt_str = row.get("an_dt") or row.get("exchdisstime") or ""
        dt = parse_time(dt_str)
        title = f"{subj}: {desc}"
        tags = [label for label, rx in KEYWORDS if re.search(rx, title, re.I)]
        out.append({
            "id": "nse:" + hashlib.sha1(f"{subj}:{desc}:{dt_str}".encode("utf-8")).hexdigest()[:12],
            "source": "NSE Corporate Filing",
            "kind": "filing",
            "ticker": normalize_nse_symbol(row.get("symbol") or sym),
            "display_symbol": row.get("symbol") or bare,
            "title": title[:180],
            "summary": (row.get("attchmntText") or "")[:240],
            "link": row.get("attchmntFile") or "https://www.nseindia.com/companies-listing/corporate-filings-announcements",
            "tags": tags or ["regulatory"],
            "time_utc": dt.isoformat() if dt else None,
            "time_ist": to_ist(dt).strftime("%Y-%m-%d %H:%M IST") if dt else dt_str,
            "_sort_ts": dt.timestamp() if dt else time.time(),
        })
    return out


_NEWS_CACHE: dict[str, tuple[float, dict]] = {}


def run_news_api(tickers=None, hours=72):
    syms = [normalize_nse_symbol(t) for t in (tickers or ["^NSEI", "^NSEBANK", "RELIANCE.NS", "HDFCBANK.NS", "TCS.NS"])]
    cache_key = ",".join(syms[:4]) + f":{hours}"
    cached = _NEWS_CACHE.get(cache_key)
    if cached and (time.time() - cached[0]) < 60.0:
        return cached[1]
    items = []
    moves = []
    notes = []

    # 1. Live Moneycontrol RSS Feeds
    mc_items = fetch_moneycontrol_feeds()
    items.extend(mc_items)

    # 2. Google News India fallback / supplement
    if len(mc_items) < 5:
        items.extend(fetch_google_news_india())

    # 3. Ticker-specific quotes + Yahoo Finance India RSS
    for s in syms[:4]:
        try:
            q = live_quote_yf(s)
            moves.append({
                "symbol": q["symbol"],
                "display_symbol": q["display_symbol"],
                "price": q["price"],
                "price_inr": format_inr(q["price"]),
                "prev_close": q["prev_close"],
                "change_pct": q["change_pct"],
                "moving": abs(q["change_pct"]) >= MOVE_PCT,
                "time_ist": q["time_ist"],
            })
        except Exception as exc:
            notes.append(f"quote {s}: {exc}")
        items.extend(fetch_yahoo_rss(s))

    # 4. NSE Corporate Filings
    items.extend(fetch_nse_announcements(syms[0]))

    # Deduplicate by normalized title
    seen = set()
    deduped = []
    for it in sorted(items, key=lambda x: x.get("_sort_ts", 0), reverse=True):
        key = re.sub(r"\W+", " ", it["title"].lower()).strip()
        if not key or key in seen:
            continue
        seen.add(key)
        it.pop("_sort_ts", None)
        deduped.append(it)

    bull_words = r"\b(surge|rally|gain|beat|upgrade|record|win|order|approval|strong|growth|buy|bullish|rise|jump|soar)\b"
    bear_words = r"\b(fall|drop|miss|downgrade|probe|loss|weak|penalty|cut|sell|bearish|slump|decline|crash)\b"
    bull_hits = sum(1 for it in deduped if re.search(bull_words, it["title"], re.I))
    bear_hits = sum(1 for it in deduped if re.search(bear_words, it["title"], re.I))
    sentiment = "BULLISH" if bull_hits > bear_hits else ("BEARISH" if bear_hits > bull_hits else "NEUTRAL")
    conf = int(min(92, max(54, 62 + abs(bull_hits - bear_hits) * 4)))
    mc_count = sum(1 for it in deduped if "Moneycontrol" in it.get("source", ""))

    reasoning = [
        f"Ingested {len(deduped)} unique live Indian market headlines ({mc_count} from Moneycontrol RSS + Google News/Yahoo/NSE).",
        f"Catalyst scoring: {bull_hits} bullish catalysts vs {bear_hits} bearish risk signals -> News Vote: {sentiment}.",
        f"Mapped breaking headlines to NSE symbols; top story: '{deduped[0]['title'][:90]}'" if deduped else "No breaking news.",
    ]

    res = {
        "skill": "news",
        "market": "NSE",
        "currency": "INR",
        "timezone": "IST",
        "checked_ist": to_ist(_dt.datetime.now(_dt.timezone.utc).replace(tzinfo=None)).strftime("%Y-%m-%d %H:%M:%S IST"),
        "sentiment": sentiment,
        "vote": sentiment,
        "bull_signals": bull_hits,
        "bear_signals": bear_hits,
        "moneycontrol_count": mc_count,
        "moves": moves,
        "items": deduped[:25],
        "notes": notes,
        "metrics": {
            "headlines_count": len(deduped),
            "moneycontrol_count": mc_count,
            "bull_signals": bull_hits,
            "bear_signals": bear_hits,
            "sentiment": sentiment,
        },
        "confidence": conf,
        "reasoning": reasoning,
    }
    _NEWS_CACHE[cache_key] = (time.time(), res)
    return res


def main(argv=None):
    ap = argparse.ArgumentParser(description="Moneycontrol & NSE News Monitor (PAAVAN ALGO)")
    ap.add_argument("--tickers", nargs="*")
    ap.add_argument("--hours", type=float, default=72)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    res = run_news_api(args.tickers, args.hours)
    if args.json:
        print(json.dumps(res, indent=2))
    else:
        print("Moneycontrol/NSE News (%s) - Sentiment: %s (%d MC items)" % (
            res["checked_ist"], res["sentiment"], res["moneycontrol_count"]
        ))
        for it in res["items"][:10]:
            print("  [%s] [%s] %s: %s" % (it["time_ist"], it["source"], it["display_symbol"], it["title"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
