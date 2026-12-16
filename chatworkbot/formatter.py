from datetime import datetime

from .summarizer import DigestItem


def format_digest(items: list[DigestItem], date: datetime) -> str:
    """Chatworkのメッセージ記法（[info][title]...[/title]...[/info]）でダイジェストを組み立てる。"""
    blocks = []
    for i, item in enumerate(items, 1):
        lines = [f"{i}. {item.article.title}（{item.article.source}）"]
        if item.summary:
            lines.append(item.summary)
        lines.append(item.article.url)
        blocks.append("\n".join(lines))
    title = f"AI駆動開発ニュース {date.month}/{date.day}（{len(items)}件）"
    return f"[info][title]{title}[/title]" + "\n[hr]".join(blocks) + "[/info]"
