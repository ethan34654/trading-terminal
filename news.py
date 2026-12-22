"""News for the trading app: the stocks you hold or watch, plus the wider market.

Uses free sources that need no account or key: Yahoo Finance, which carries many publishers, and the
public RSS feeds of CNBC and the Federal Reserve. Only the headline, a short summary and the link are used.
"""
import html
import re
import time
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit

import yfinance as yf

ARTICLES = 9
MARKET_ARTICLES = 3      # places kept for market news when your stocks have plenty of their own
MAX_STOCKS = 20          # most stocks to ask Yahoo about in one update
MAX_AGE = timedelta(days=7)
CACHE_SECONDS = 3600
SUMMARY_LENGTH = 220
MARKET = "Market"
FEEDS = {
    "CNBC": ["https://www.cnbc.com/id/10000664/device/rss/rss.html",     # finance
             "https://www.cnbc.com/id/20910258/device/rss/rss.html"],    # economy
    "Federal Reserve": ["https://www.federalreserve.gov/feeds/press_monetary.xml"],
}

cache = {}


def plain(text):
    """Text without HTML tags or repeated spaces."""
    return " ".join(html.unescape(re.sub(r"<[^>]*>", " ", text or "")).split())


def shorten(text):
    return text if len(text) <= SUMMARY_LENGTH else text[:SUMMARY_LENGTH].rsplit(" ", 1)[0] + "…"


def article(title, summary, url, source, when):
    """One article, or None if it has no headline, date or normal web link."""
    title, url = plain(title), (url or "").strip()
    try:
        link = urlsplit(url)
    except ValueError:
        return None
    if not title or not when or link.scheme not in ("http", "https") or not link.hostname:
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    site = link.hostname.removeprefix("www.")
    return {"title": title, "summary": shorten(plain(summary)), "url": url,
            "source": plain(source) or site, "site": site, "time": when.astimezone(timezone.utc)}


def from_yahoo(symbol):
    found = []
    for item in yf.Ticker(symbol).get_news(count=10):
        c = item.get("content") or {}
        if c.get("contentType") == "VIDEO":
            continue
        link = c.get("canonicalUrl") or c.get("clickThroughUrl") or {}
        try:
            when = datetime.fromisoformat((c.get("pubDate") or "").replace("Z", "+00:00"))    # Python 3.10 can't read the Z
        except ValueError:
            continue
        found.append(article(c.get("title"), c.get("summary") or c.get("description"), link.get("url"),
                             (c.get("provider") or {}).get("displayName"), when))
    return found


def from_feed(source, url):
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(request, timeout=15) as reply:
        items = ET.fromstring(reply.read()).iter("item")
    found = []
    for item in items:
        try:
            when = parsedate_to_datetime(item.findtext("pubDate") or "")
        except ValueError:
            continue
        found.append(article(item.findtext("title"), item.findtext("description"), item.findtext("link"), source, when))
    return found


def take_turns(lists, limit):
    """The newest article of every list, then each list's second newest and so on, so one busy stock can't fill the box."""
    ranked = [(turn, a) for articles in lists
              for turn, a in enumerate(sorted(articles, key=lambda a: a["time"], reverse=True))]
    ranked.sort(key=lambda r: (r[0], -r[1]["time"].timestamp()))
    return [a for _, a in ranked[:limit]]


def pick(by_stock, market, now):
    """Up to ARTICLES recent articles, newest first. by_stock is {symbol: articles}, market is a list of lists."""
    seen = {}
    lists = []
    for tag, articles in [*by_stock.items(), *((MARKET, m) for m in market)]:
        fresh = []
        for a in articles:
            if a is None or not now - MAX_AGE <= a["time"] <= now + timedelta(hours=1):
                continue
            key = a["title"].lower()
            if key not in seen:
                seen[key] = {**a, "about": [tag]}
                fresh.append(seen[key])
            elif tag != MARKET and tag not in seen[key]["about"]:
                seen[key]["about"].append(tag)    # the same story under several of your stocks
        lists.append(fresh)
    mine, general = lists[:len(by_stock)], lists[len(by_stock):]
    kept = min(MARKET_ARTICLES, sum(map(len, general)))
    chosen = take_turns(mine, ARTICLES - kept)
    chosen += take_turns(general, ARTICLES - len(chosen))
    return sorted(chosen, key=lambda a: a["time"], reverse=True)


def attempt(job):
    """The articles from one source, or None if it couldn't be reached."""
    load, *args = job
    try:
        return load(*args)
    except Exception:
        return None


def latest_news(symbols, fresh=False):
    """News for these stocks and the market. Remembered for an hour unless fresh is set.

    Returns None when no source could be reached.
    """
    symbols = list(dict.fromkeys(symbols))[:MAX_STOCKS]
    hit = cache.get("news")
    if hit and not fresh and hit["symbols"] == set(symbols) and time.time() - hit["at"] < CACHE_SECONDS:
        return {**hit["news"], "age": time.time() - hit["at"]}

    jobs = [("Yahoo Finance", from_yahoo, s) for s in [*symbols, "^GSPC"]]
    jobs += [(source, from_feed, source, url) for source, urls in FEEDS.items() for url in urls]
    with ThreadPoolExecutor(8) as pool:
        results = list(pool.map(attempt, [job[1:] for job in jobs]))
    if all(r is None for r in results):
        return None
    failed = list(dict.fromkeys(job[0] for job, r in zip(jobs, results) if r is None))
    found = [r or [] for r in results]
    articles = pick(dict(zip(symbols, found)), found[len(symbols):], datetime.now(timezone.utc))
    news = {"articles": [{**a, "time": a["time"].isoformat()} for a in articles], "failed": failed}
    cache["news"] = {"symbols": set(symbols), "at": time.time(), "news": news}
    return {**news, "age": 0}
