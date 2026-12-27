"""News for the trading app: the stocks you hold or watch, plus the wider market.

Uses public RSS feeds that need no account or key. Yahoo Finance covers each stock with stories from many
publishers. Only the headline, a short summary and the link are used.
"""
import html
import re
import time
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import quote, urlsplit

import yfinance as yf

from backend.common.yahoo import BROWSER

ARTICLES = 9
MARKET_ARTICLES = 3      # places kept for market news when your stocks have plenty of their own
MAX_STOCKS = 20          # most stocks to ask Yahoo about in one update
MAX_AGE = timedelta(days=7)
CACHE_SECONDS = 3600
SUMMARY_LENGTH = 220
MARKET = "Market"
YAHOO = "https://feeds.finance.yahoo.com/rss/2.0/headline?region=US&lang=en-US&s="
FEEDS = {
    "The Wall Street Journal": "https://feeds.content.dowjones.io/public/rss/RSSMarketsMain",
    "MarketWatch": "https://feeds.content.dowjones.io/public/rss/mw_topstories",
    "Federal Reserve": "https://www.federalreserve.gov/feeds/press_monetary.xml",
}
SITES = {"finance.yahoo.com": "Yahoo Finance"}    # Yahoo links straight to other publishers, known only by their site
NAME_ENDINGS = r"(?i)(,? (inc|corp|corporation|company|co|ltd|limited|plc|holdings?|group|technologies|platforms|n\.v|s\.a)\.?|\.com|,? & co\.?)+$"
# Headings that some summaries start with, often with their line break lost, as in "Key TakeawaysA firm"
HEADING = re.compile(r"^(Key Takeaways?|Key Points|Quick Read)(?! (?:From|For|Of|In|On) ) ?(?=[A-Z0-9$“‘\"'])")
# Numbers split after the decimal point, as in "$92. 71 billion". After a month, as in "on Dec. 21. 30% of", two sentences meet instead
SPLIT_NUMBER = re.compile(r"((?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.? )?(?<![\d.,])(\d{1,3}(?:,\d{3})*)\. "
                          r"(?=\d+(?:%| (?:million|billion|trillion)\b))")
# The same for prices, as in "$155. 07 on Friday"
SPLIT_PRICE = re.compile(r"(\$\d[\d,]*)\. (?=\d\d\b)")

names = {}
cache = {}


def plain(text):
    """Text without HTML tags or repeated spaces."""
    return " ".join(html.unescape(re.sub(r"<[^>]*>", " ", text or "")).split())


def mend(text):
    """Joins the split numbers that some publishers send."""
    text = SPLIT_NUMBER.sub(lambda m: m[0] if m[1] else f"{m[2]}.", text)
    return SPLIT_PRICE.sub(r"\1.", text)


def shorten(text):
    return text if len(text) <= SUMMARY_LENGTH else text[:SUMMARY_LENGTH].rsplit(" ", 1)[0] + "…"


def article(title, summary, url, source, when):
    """One article, or None if it has no headline, date or normal web link."""
    title, url = mend(plain(title)), (url or "").strip()
    try:
        link = urlsplit(url)
    except ValueError:
        return None
    if not title or not when or link.scheme not in ("http", "https") or not link.hostname:
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    site = link.hostname.removeprefix("www.")
    return {"title": title, "summary": shorten(HEADING.sub(r"\1: ", mend(plain(summary)))), "url": url,
            "source": source or SITES.get(site, site), "site": site, "time": when.astimezone(timezone.utc)}


def company(symbol):
    """The everyday company name, such as Apple for Apple Inc., or None if Yahoo doesn't give one."""
    if symbol not in names:
        ticker = yf.Ticker(symbol)
        ticker.history(period="5d")
        name = ticker.history_metadata.get("longName") or ""
        names[symbol] = re.sub(NAME_ENDINGS, "", re.sub(r"^The ", "", name)).strip() or None
    return names[symbol]


def for_stock(symbol):
    """Yahoo's news for one stock. Its list includes stories about other companies, so keep those that name this one."""
    found = [a for a in from_feed(None, YAHOO + quote(symbol)) if a]
    try:
        name = company(symbol)
    except Exception:
        name = None
    words = [rf"\b{re.escape(symbol)}\b" if len(symbol) > 2 else rf"[(:]{re.escape(symbol)}\)"]    # IT and ON are also words
    if name:
        words.append(rf"(?i:\b{re.escape(name)}\b)")
    named = [a for a in found if re.search("|".join(words), f"{a['title']} {a['summary']}")]
    return named or found


def from_feed(source, url):
    request = urllib.request.Request(url, headers=BROWSER)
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

    jobs = [("Yahoo Finance", for_stock, s) for s in symbols]
    jobs += [(source, from_feed, source, url) for source, url in FEEDS.items()]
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
