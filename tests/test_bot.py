import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from chatworkbot import main as bot_main
from chatworkbot import sources, summarizer
from chatworkbot.chatwork import ChatworkClient
from chatworkbot.formatter import format_digest
from chatworkbot.sources import Article
from chatworkbot.store import PostedStore

NOW = datetime(2026, 12, 16, 0, 0, tzinfo=timezone.utc)

RSS = b"""<?xml version="1.0"?><rss version="2.0"><channel><title>t</title>
<item><title>Claude Code new release</title><link>https://ex.com/new</link>
<description>&lt;p&gt;Agent &lt;b&gt;coding&lt;/b&gt;&lt;/p&gt;</description>
<pubDate>Tue, 15 Dec 2026 12:00:00 GMT</pubDate></item>
<item><title>Cooking recipes</title><link>https://ex.com/cook</link>
<pubDate>Tue, 15 Dec 2026 13:00:00 GMT</pubDate></item>
<item><title>Old Claude Code post</title><link>https://ex.com/old</link>
<pubDate>Mon, 01 Dec 2026 12:00:00 GMT</pubDate></item>
</channel></rss>"""


class FakeResp:
    def __init__(self, payload=None, content=b"", status=200):
        self._payload, self.content, self.status_code = payload, content, status
        self.ok = status < 400
        self.text = json.dumps(payload) if payload is not None else ""

    def json(self):
        return self._payload

    def raise_for_status(self):
        if not self.ok:
            raise RuntimeError(self.status_code)


def article(n, hours_ago=1):
    return Article(f"title {n}", f"https://ex.com/{n}", "src", NOW - timedelta(hours=hours_ago), "s")


def test_fetch_feed_filters_by_date_and_keywords(monkeypatch):
    monkeypatch.setattr(sources.requests, "get", lambda *a, **k: FakeResp(content=RSS))
    feed = {"name": "F", "url": "u", "keywords": ["claude"]}
    got = sources.fetch_feed(feed, NOW - timedelta(days=2))
    assert [a.url for a in got] == ["https://ex.com/new"]
    assert got[0].summary == "Agent coding"


def test_fetch_all_skips_failing_feed_and_dedupes(monkeypatch):
    def fake_get(url, **k):
        if url == "bad":
            raise ConnectionError("down")
        return FakeResp(content=RSS)

    monkeypatch.setattr(sources.requests, "get", fake_get)
    feeds = [{"name": "A", "url": "bad"}, {"name": "B", "url": "u"}, {"name": "C", "url": "u"}]
    got = sources.fetch_all(feeds, NOW - timedelta(days=2))
    assert sorted(a.url for a in got) == ["https://ex.com/cook", "https://ex.com/new"]


def test_store_roundtrip_and_prune(tmp_path):
    path = tmp_path / "state.json"
    store = PostedStore(path, retention_days=30)
    store.add("https://old", NOW - timedelta(days=31))
    store.add("https://new", NOW)
    store.save(NOW)
    reloaded = PostedStore(path)
    assert "https://new" in reloaded and "https://old" not in reloaded


def test_fetch_feed_parses_cisa_kev(monkeypatch):
    kev = {"vulnerabilities": [
        {"cveID": "CVE-2026-1", "vendorProject": "Acme", "product": "Box", "vulnerabilityName": "Acme Box RCE",
         "dateAdded": "2026-12-15", "shortDescription": "Remote code execution.", "requiredAction": "Apply updates."},
        {"cveID": "CVE-2020-1", "vendorProject": "Old", "product": "X", "vulnerabilityName": "old", "dateAdded": "2020-01-01"},
    ]}
    monkeypatch.setattr(sources.requests, "get", lambda *a, **k: FakeResp(content=json.dumps(kev).encode()))
    got = sources.fetch_feed({"name": "KEV", "type": "cisa_kev", "url": "u"}, NOW - timedelta(days=2))
    assert [(a.title, a.url, a.summary) for a in got] == [
        ("CVE-2026-1 Acme Box: Acme Box RCE", "https://nvd.nist.gov/vuln/detail/CVE-2026-1",
         "対処: Apply updates. 概要: Remote code execution.")
    ]


def test_ai_select_uses_custom_prompt(monkeypatch):
    captured = {}

    def fake_post(url, headers, json, timeout):
        captured["system"] = json["messages"][0]["content"]
        return FakeResp({"choices": [{"message": {"content": '{"items": []}'}}]})

    monkeypatch.setattr(summarizer.requests, "post", fake_post)
    summarizer.select([article(0)], 3, api_key="k", prompt="セキュリティ担当です。")
    assert captured["system"].startswith("セキュリティ担当です。") and "最大 3 件" in captured["system"]


def test_ai_select_parses_response_and_ignores_bad_indexes(monkeypatch):
    content = {"items": [{"index": 1, "summary": "要約B"}, {"index": 9, "summary": "x"}, {"index": 1, "summary": "dup"}]}
    captured = {}

    def fake_post(url, headers, json, timeout):
        captured.update(url=url, headers=headers, body=json)
        return FakeResp({"choices": [{"message": {"content": __import__("json").dumps(content)}}]})

    monkeypatch.setattr(summarizer.requests, "post", fake_post)
    items = summarizer.select([article(0), article(1)], 5, api_key="k")
    assert [(i.article.url, i.summary) for i in items] == [("https://ex.com/1", "要約B")]
    assert captured["url"] == "https://api.openai.com/v1/chat/completions"
    assert captured["headers"]["Authorization"] == "Bearer k"


def test_select_falls_back_without_key_or_on_error(monkeypatch):
    arts = [article(0, hours_ago=5), article(1, hours_ago=1), article(2, hours_ago=3)]
    assert [i.article.url for i in summarizer.select(arts, 2)] == ["https://ex.com/1", "https://ex.com/2"]

    def boom(*a, **k):
        raise RuntimeError("api down")

    monkeypatch.setattr(summarizer.requests, "post", boom)
    items = summarizer.select(arts, 2, api_key="k")
    assert len(items) == 2 and all(i.summary is None for i in items)


def test_format_digest():
    items = [summarizer.DigestItem(article(0), "要約"), summarizer.DigestItem(article(1))]
    body = format_digest(items, datetime(2026, 12, 16))
    assert body == (
        "[info][title]AI駆動開発ニュース 12/16（2件）[/title]"
        "1. title 0（src）\n要約\nhttps://ex.com/0"
        "\n[hr]"
        "2. title 1（src）\nhttps://ex.com/1"
        "[/info]"
    )


def test_format_digest_neutralizes_chatwork_tags():
    a = Article("[toall][To:123] hi", "https://ex.com/x", "src", NOW, "")
    body = format_digest([summarizer.DigestItem(a, "[info]x[/info]")], datetime(2026, 12, 16))
    assert "[toall]" not in body and "[To:123]" not in body and "［info］x［/info］" in body


def test_chatwork_client(monkeypatch):
    captured = {}

    def fake_post(url, headers, data, timeout):
        captured.update(url=url, headers=headers, data=data)
        return FakeResp({"message_id": "123"})

    monkeypatch.setattr("chatworkbot.chatwork.requests.post", fake_post)
    assert ChatworkClient("tok").post_message("42", "hi") == "123"
    assert captured == {
        "url": "https://api.chatwork.com/v2/rooms/42/messages",
        "headers": {"X-ChatWorkToken": "tok"},
        "data": {"body": "hi"},
    }

    monkeypatch.setattr("chatworkbot.chatwork.requests.post", lambda *a, **k: FakeResp({"errors": ["x"]}, status=401))
    with pytest.raises(RuntimeError, match="401"):
        ChatworkClient("tok").post_message("42", "hi")


@pytest.fixture
def run_env(tmp_path, monkeypatch):
    config = tmp_path / "feeds.yaml"
    config.write_text("title: 脆弱性情報\nprompt: セキュリティ担当\nfeeds:\n  - name: F\n    url: u\n", encoding="utf-8")
    monkeypatch.setattr(bot_main.sources, "fetch_all", lambda feeds, since, exclude: [a for a in (article(0), article(1)) if a.url not in exclude])
    posted = []
    monkeypatch.setattr(bot_main.ChatworkClient, "post_message", lambda self, room, body: posted.append((room, body)) or "1")
    args = bot_main.parse_args(["--config", str(config), "--state", str(tmp_path / "state.json")])
    return args, posted


def test_run_posts_once_and_skips_already_posted(run_env):
    args, posted = run_env
    env = {"CHATWORK_API_TOKEN": "t", "CHATWORK_ROOM_ID": "42"}
    assert bot_main.run(args, env, NOW) == 0
    assert len(posted) == 1 and posted[0][0] == "42" and "https://ex.com/1" in posted[0][1]
    assert posted[0][1].startswith("[info][title]脆弱性情報 12/16")
    assert bot_main.run(args, env, NOW) == 0
    assert len(posted) == 1


def test_run_requires_credentials_unless_dry_run(run_env, capsys):
    args, posted = run_env
    assert bot_main.run(args, {}, NOW) == 2
    args.dry_run = True
    assert bot_main.run(args, {}, NOW) == 0
    assert "脆弱性情報" in capsys.readouterr().out and not posted


def test_fallback_select_round_robins_sources():
    a = [Article(f"t{i}", f"https://ex.com/{s}{i}", s, NOW - timedelta(hours=i), "") for s in "AB" for i in range(3)]
    a.append(Article("c", "https://ex.com/c", "C", NOW - timedelta(hours=9), ""))
    got = [i.article.url for i in summarizer.fallback_select(a, 4)]
    assert got == ["https://ex.com/A0", "https://ex.com/B0", "https://ex.com/c", "https://ex.com/A1"]


def test_select_falls_back_on_malformed_ai_response(monkeypatch):
    resp = {"choices": [{"message": {"content": '{"result": []}'}}]}
    monkeypatch.setattr(summarizer.requests, "post", lambda *a, **k: FakeResp(resp))
    items = summarizer.select([article(0)], 5, api_key="k")
    assert [i.article.url for i in items] == ["https://ex.com/0"]


def test_fetch_feed_matches_keywords_beyond_summary_limit(monkeypatch):
    long_desc = "x " * 300 + "Claude"
    rss = RSS.replace(b"<title>Cooking recipes</title>", b"<title>Cooking recipes</title><description>" + long_desc.encode() + b"</description>")
    monkeypatch.setattr(sources.requests, "get", lambda *a, **k: FakeResp(content=rss))
    got = sources.fetch_feed({"name": "F", "url": "u", "keywords": ["claude"]}, NOW - timedelta(days=2))
    assert "https://ex.com/cook" in [a.url for a in got]
    assert all(len(a.summary) <= sources.SUMMARY_LIMIT + 1 for a in got)


def test_fetch_feed_applies_max_items_after_excluding_posted(monkeypatch):
    monkeypatch.setattr(sources.requests, "get", lambda *a, **k: FakeResp(content=RSS))
    feed = {"name": "F", "url": "u", "max_items": 1}
    got = sources.fetch_feed(feed, NOW - timedelta(days=2), exclude={"https://ex.com/cook"})
    assert [a.url for a in got] == ["https://ex.com/new"]


def test_fetch_feed_keeps_escaped_code_in_summary(monkeypatch):
    rss = RSS.replace(b"&lt;p&gt;Agent &lt;b&gt;coding&lt;/b&gt;&lt;/p&gt;", b"use &amp;lt;div&amp;gt; claude")
    monkeypatch.setattr(sources.requests, "get", lambda *a, **k: FakeResp(content=rss))
    got = sources.fetch_feed({"name": "F", "url": "u", "keywords": ["claude"]}, NOW - timedelta(days=2))
    assert got[0].summary == "use <div> claude"
