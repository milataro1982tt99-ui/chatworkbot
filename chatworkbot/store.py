import json
from datetime import datetime, timedelta, timezone
from pathlib import Path


class PostedStore:
    """投稿済み（評価済み）URLを保存し、重複投稿を防ぐ。"""

    def __init__(self, path: Path, retention_days: int = 30):
        self.path = Path(path)
        self.retention = timedelta(days=retention_days)
        self.urls: dict[str, str] = {}
        if self.path.exists():
            self.urls = json.loads(self.path.read_text(encoding="utf-8")).get("urls", {})

    def __contains__(self, url: str) -> bool:
        return url in self.urls

    def add(self, url: str, now: datetime | None = None) -> None:
        self.urls[url] = (now or datetime.now(timezone.utc)).isoformat()

    def save(self, now: datetime | None = None) -> None:
        cutoff = (now or datetime.now(timezone.utc)) - self.retention
        self.urls = {u: t for u, t in self.urls.items() if datetime.fromisoformat(t) >= cutoff}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(
            json.dumps({"urls": self.urls}, ensure_ascii=False, indent=2), encoding="utf-8"
        )
