from __future__ import annotations

import datetime as dt
import json
from typing import Any

from infogap.models import Signal
from infogap.utils import canonicalize_url, clean_text, stable_id


def parse_reddit(source: dict[str, Any], raw: str, limit: int = 40, trust_notes: list[str] | None = None) -> list[Signal]:
    trust_notes = trust_notes or []
    data = json.loads(raw)
    items = []
    for child in data.get("data", {}).get("children", [])[:limit]:
        post = child.get("data", {})
        title = clean_text(post.get("title"))
        summary = clean_text(post.get("selftext", ""))
        permalink = post.get("permalink", "")
        url = "https://www.reddit.com" + permalink if permalink.startswith("/") else post.get("url", "")
        created = post.get("created_utc")
        published = dt.datetime.fromtimestamp(created, dt.UTC).isoformat() if created else ""
        if title and url:
            canonical = canonicalize_url(url)
            items.append(Signal(stable_id(source["name"], canonical, title), source["name"], title, url, summary, published, canonical, trust_notes[:]))
    return items

