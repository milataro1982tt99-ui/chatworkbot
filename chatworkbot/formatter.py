from datetime import datetime

from .summarizer import DigestItem


def neutralize(text: str) -> str:
    """外部由来の文字列に含まれる [To:123] や [toall] などのChatwork記法を無効化する。"""
    return text.replace("[", "［").replace("]", "］")


def format_digest(items: list[DigestItem], date: datetime, title: str = "AI駆動開発ニュース") -> str:
    """Chatworkのメッセージ記法（[info][title]...[/title]...[/info]）でダイジェストを組み立てる。"""
    blocks = []
    for i, item in enumerate(items, 1):
        lines = [f"{i}. {neutralize(item.article.title)}（{neutralize(item.article.source)}）"]
        if item.summary:
            lines.append(neutralize(item.summary))
        lines.append(item.article.url)
        blocks.append("\n".join(lines))
    heading = f"{title} {date.month}/{date.day}（{len(items)}件）"
    return f"[info][title]{heading}[/title]" + "\n[hr]".join(blocks) + "[/info]"
