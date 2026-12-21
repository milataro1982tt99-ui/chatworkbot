import calendar
import html
import json
import logging
import re
from collections.abc import Container
from dataclasses import dataclass
from datetime import datetime, timezone

import feedparser
import requests

logger = logging.getLogger(__name__)

USER_AGENT = "chatworkbot/1.0 (+https://github.com/milataro1982tt99-ui/chatworkbot)"
_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")
SUMMARY_LIMIT = 400


@dataclass
class Article:
    title: str
    url: str
    source: str
    published: datetime | None = None
    summary: str = ""


def truncate(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[:limit].rstrip() + "…"


def clean_text(text: str, limit: int | None = None) -> str:
    text = _WS_RE.sub(" ", html.unescape(_TAG_RE.sub(" ", text or ""))).strip()
    return text if limit is None else truncate(text, limit)


def _published(entry) -> datetime | None:
    for key in ("published_parsed", "updated_parsed"):
        parsed = entry.get(key)
        if parsed:
            return datetime.fromtimestamp(calendar.timegm(parsed), tz=timezone.utc)
    return None


def _matches(article: Article, keywords: list[str]) -> bool:
    if not keywords:
        return True
    haystack = f"{article.title} {article.summary}".lower()
    return any(k.lower() in haystack for k in keywords)


def parse_feed(content: bytes, feed: dict) -> list[Article]:
    parsed = feedparser.parse(content)
    articles = []
    for entry in parsed.entries:
        url = entry.get("link")
        title = clean_text(entry.get("title", ""), limit=200)
        if not url or not title:
            continue
        articles.append(
            Article(
                title=title,
                url=url,
                source=feed["name"],
                published=_published(entry),
                summary=clean_text(entry.get("summary", "")),
            )
        )
    return articles


def parse_cisa_kev(content: bytes, feed: dict) -> list[Article]:
    """CISA Known Exploited Vulnerabilities カタログ（JSON）を記事として扱う。"""
    articles = []
    for v in json.loads(content).get("vulnerabilities", []):
        cve = v.get("cveID")
        if not cve or not v.get("dateAdded"):
            continue
        articles.append(
            Article(
                title=f"{cve} {v.get('vendorProject', '')} {v.get('product', '')}: {v.get('vulnerabilityName', '')}",
                url=f"https://nvd.nist.gov/vuln/detail/{cve}",
                source=feed["name"],
                published=datetime.strptime(v["dateAdded"], "%Y-%m-%d").replace(tzinfo=timezone.utc),
                summary=clean_text(f"対処: {v.get('requiredAction', '')} 概要: {v.get('shortDescription', '')}"),
            )
        )
    return articles


PARSERS = {"rss": parse_feed, "cisa_kev": parse_cisa_kev}


def fetch_feed(feed: dict, since: datetime, exclude: Container[str] = (), timeout: float = 20) -> list[Article]:
    resp = requests.get(feed["url"], headers={"User-Agent": USER_AGENT}, timeout=timeout)
    resp.raise_for_status()
    parser = PARSERS[feed.get("type", "rss")]
    articles = [
        a
        for a in parser(resp.content, feed)
        if a.published
        and a.published >= since
        and a.url not in exclude
        and _matches(a, feed.get("keywords", []))
    ]
    articles.sort(key=lambda a: a.published, reverse=True)
    articles = articles[: feed.get("max_items", 10)]
    for a in articles:
        a.summary = truncate(a.summary, SUMMARY_LIMIT)
    return articles


def fetch_all(feeds: list[dict], since: datetime, exclude: Container[str] = ()) -> list[Article]:
    seen: set[str] = set()
    result: list[Article] = []
    for feed in feeds:
        try:
            articles = fetch_feed(feed, since, exclude)
        except Exception as e:  # 1つの情報源の失敗で全体を止めない
            logger.warning("Failed to fetch %s: %s", feed["name"], e)
            continue
        logger.info("%s: %d new articles", feed["name"], len(articles))
        for a in articles:
            if a.url not in seen:
                seen.add(a.url)
                result.append(a)
    return result
