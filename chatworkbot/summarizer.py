import json
import logging
from dataclasses import dataclass

import requests

from .sources import Article

logger = logging.getLogger(__name__)

DEFAULT_PROMPT = """あなたはソフトウェア開発チーム向けに「AI駆動開発」の最新情報を届ける編集者です。
候補記事から、AIコーディングツール・AIエージェント・LLMを使った開発手法について、
開発者にとって実用的で重要なものを選び、日本語で要約してください。
重複する話題は1つにまとめ、宣伝色が強いだけの記事や関係の薄い記事は除外します。"""

OUTPUT_FORMAT = """
出力は次のJSONだけにしてください:
{"items": [{"index": <候補番号>, "summary": "<日本語で2〜3文の要約>"}]}
重要度が高い順に、最大 %d 件まで並べてください。"""


@dataclass
class DigestItem:
    article: Article
    summary: str | None = None


def fallback_select(articles: list[Article], max_items: int) -> list[DigestItem]:
    """AIを使わない場合: 情報源ごとに新しい順に並べ、偏らないよう順番に1件ずつ取る。"""
    ordered = sorted(articles, key=lambda a: a.published.timestamp() if a.published else 0, reverse=True)
    by_source: dict[str, list[Article]] = {}
    for a in ordered:
        by_source.setdefault(a.source, []).append(a)
    picked: list[Article] = []
    queues = list(by_source.values())
    while len(picked) < max_items and any(queues):
        for q in queues:
            if q and len(picked) < max_items:
                picked.append(q.pop(0))
    return [DigestItem(a) for a in picked]


def ai_select(
    articles: list[Article],
    max_items: int,
    api_key: str,
    model: str = "gpt-4o-mini",
    base_url: str = "https://api.openai.com/v1",
    prompt: str = DEFAULT_PROMPT,
    timeout: float = 120,
) -> list[DigestItem]:
    candidates = "\n\n".join(
        f"[{i}] {a.title}\n出典: {a.source}\n概要: {a.summary}" for i, a in enumerate(articles)
    )
    resp = requests.post(
        f"{base_url.rstrip('/')}/chat/completions",
        headers={"Authorization": f"Bearer {api_key}"},
        json={
            "model": model,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": prompt.strip() + OUTPUT_FORMAT % max_items},
                {"role": "user", "content": candidates},
            ],
        },
        timeout=timeout,
    )
    resp.raise_for_status()
    content = json.loads(resp.json()["choices"][0]["message"]["content"])
    if not isinstance(content.get("items"), list):
        raise ValueError(f"Unexpected AI response: {content!r}")
    items: list[DigestItem] = []
    used: set[int] = set()
    for item in content["items"]:
        idx = item.get("index")
        if isinstance(idx, int) and 0 <= idx < len(articles) and idx not in used:
            used.add(idx)
            items.append(DigestItem(articles[idx], (item.get("summary") or "").strip() or None))
    return items[:max_items]


def select(
    articles: list[Article],
    max_items: int,
    api_key: str | None = None,
    model: str = "gpt-4o-mini",
    base_url: str = "https://api.openai.com/v1",
    prompt: str | None = None,
) -> list[DigestItem]:
    if not articles:
        return []
    if api_key:
        try:
            return ai_select(articles, max_items, api_key, model, base_url, prompt or DEFAULT_PROMPT)
        except Exception as e:
            logger.warning("AI summarization failed, falling back to titles only: %s", e)
    return fallback_select(articles, max_items)
