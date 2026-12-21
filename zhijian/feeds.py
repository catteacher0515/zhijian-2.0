import asyncio
import calendar
import hashlib
import json
import re
from datetime import UTC, datetime
from html.parser import HTMLParser
from urllib.parse import unquote_plus, urlsplit, urlunsplit
from xml.etree import ElementTree

import feedparser
import httpx

from .focus import CHANNELS, extract

# Only reviewed, fixed HTTPS endpoints. No user-supplied network destinations.
FEEDS = {
    "xmoney": ("𝕏 赚钱方式", "https://x.com/"),
    "hn": ("Hacker News", "https://news.ycombinator.com/"),
    "hot": ("AIHOT 精选", CHANNELS["hot"]),
    "stream": ("AIHOT 动态", CHANNELS["stream"]),
    "github": ("GitHub Changelog", "https://blog.github.com/changelog/feed/"),
    "hf": ("Hugging Face", "https://huggingface.co/blog/feed.xml"),
    "openai": ("OpenAI News", "https://openai.com/news/rss.xml"),
}


class Plain(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)


def excerpt(html):
    p = Plain()
    p.feed(html)
    s = " ".join(" ".join(p.parts).split())
    return s[:240] + ("…" if len(s) > 240 else "")


def canonical(url):
    u = urlsplit(url)
    if (
        u.scheme != "https"
        or u.username is not None
        or u.port not in (443, None)
        or not u.hostname
    ):
        raise ValueError("invalid URL")
    query = "&".join(
        p
        for p in u.query.split("&")
        if not re.match(
            r"^(utm_.*|fbclid|gclid)$", unquote_plus(p.partition("=")[0]), re.IGNORECASE
        )
    )
    return urlunsplit(("https", u.hostname, u.path.rstrip("/") or "/", query, ""))


def parse(data, source, initial):
    if b"<!DOCTYPE" in data.upper():
        raise ValueError("doctype")
    ElementTree.fromstring(data)  # reject truncated XML before accepting any cursor
    entries = feedparser.parse(data, resolve_relative_uris=False).entries
    if not entries:
        raise ValueError("empty feed")
    rows = {}
    bad = 0
    filtered = 0
    host = urlsplit(FEEDS[source][1]).hostname
    for item in entries[:10] if initial else entries:
        try:
            url = item.link.strip()
            key = canonical(url)
            if urlsplit(key).hostname not in {
                host,
                "github.blog" if source == "github" else host,
            }:
                raise ValueError("unexpected article host")
            title = " ".join(item.title.split())[:500]
            if not title:
                raise ValueError("no title")
            summary = excerpt(item.get("summary", ""))
            focus = None
            if source in CHANNELS:
                url, body, focus = extract(item, title)
                key = canonical(url)
                if focus["handle"]:
                    key = "https://x.com/i/status/" + url.split("/")[-1]
                if not focus["topic"]:
                    filtered += 1
                    continue
                summary = excerpt(body)
            pub = item.get("published_parsed") or item.get("updated_parsed")
            date = datetime.fromtimestamp(calendar.timegm(pub), UTC) if pub else None
            digest = hashlib.sha256(
                json.dumps(
                    [title, summary, str(date)] + ([focus] if focus else [])
                ).encode()
            ).hexdigest()
            rows.setdefault(
                key,
                {
                    "key": key,
                    "url": url,
                    "title": title,
                    "excerpt": summary,
                    "published": date,
                    "hash": digest,
                    "source": source,
                    "focus": focus,
                },
            )
        except (ValueError, AttributeError, OverflowError):
            bad += 1
    if not rows and not filtered:
        raise ValueError("no usable items")
    return list(rows.values()), bad


async def download(client, url, headers):
    for retry in range(3):
        try:
            async with (
                asyncio.timeout(50),
                client.stream("GET", url, headers=headers) as res,
            ):
                if res.status_code == 304:
                    return None, res.headers
                res.raise_for_status()
                data = bytearray()
                async for chunk in res.aiter_bytes():
                    data.extend(chunk)
                    if len(data) > 6_000_000:
                        raise ValueError("oversize")
                return bytes(data), res.headers
        except (httpx.TransportError, httpx.HTTPStatusError, TimeoutError) as e:
            if isinstance(e, httpx.HTTPStatusError) and e.response.status_code < 500:
                raise
            if retry == 2:
                raise
            await asyncio.sleep(2**retry)
