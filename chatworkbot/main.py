import argparse
import logging
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import yaml

from . import sources, summarizer
from .chatwork import ChatworkClient
from .formatter import format_digest
from .store import PostedStore

JST = timezone(timedelta(hours=9))
logger = logging.getLogger("chatworkbot")


def parse_args(argv=None):
    p = argparse.ArgumentParser(description="RSSなどから集めたニュースのダイジェストをChatworkに投稿する")
    p.add_argument("--config", default="config/feeds.yaml")
    p.add_argument("--state", default="data/state.json")
    p.add_argument("--hours", type=int, default=48, help="何時間前までの記事を対象にするか（日付だけを配信するフィードがあるため1日より長くする）")
    p.add_argument("--max-items", type=int, default=8)
    p.add_argument("--dry-run", action="store_true", help="投稿せずに内容を表示する")
    return p.parse_args(argv)


def run(args, env=os.environ, now: datetime | None = None) -> int:
    now = now or datetime.now(timezone.utc)
    token, room_id = env.get("CHATWORK_API_TOKEN"), env.get("CHATWORK_ROOM_ID")
    if not args.dry_run and not (token and room_id):
        logger.error("CHATWORK_API_TOKEN and CHATWORK_ROOM_ID are required (or use --dry-run)")
        return 2

    config = yaml.safe_load(Path(args.config).read_text(encoding="utf-8"))
    store = PostedStore(Path(args.state))
    candidates = sources.fetch_all(config["feeds"], now - timedelta(hours=args.hours), exclude=store)
    logger.info("%d candidate articles", len(candidates))
    if not candidates:
        logger.info("No new articles; nothing to post")
        return 0

    items = summarizer.select(
        candidates,
        args.max_items,
        api_key=env.get("OPENAI_API_KEY"),
        model=env.get("OPENAI_MODEL") or "gpt-4o-mini",
        base_url=env.get("OPENAI_BASE_URL") or "https://api.openai.com/v1",
        prompt=config.get("prompt"),
    )
    if not items:
        logger.info("No relevant articles selected; nothing to post")
    else:
        body = format_digest(items, now.astimezone(JST), config.get("title", "AI駆動開発ニュース"))
        if args.dry_run:
            print(body)
            return 0
        message_id = ChatworkClient(token).post_message(room_id, body)
        logger.info("Posted message %s with %d items", message_id, len(items))

    if not args.dry_run:
        for a in candidates:
            store.add(a.url, now)
        store.save(now)
    return 0


def main(argv=None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    return run(parse_args(argv))


if __name__ == "__main__":
    sys.exit(main())
