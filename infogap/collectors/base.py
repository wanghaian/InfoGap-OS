from __future__ import annotations

from pathlib import Path
import urllib.error
import urllib.request
from typing import Any

from .reddit import parse_reddit
from .rss import parse_rss


def fetch_url(url: str, timeout: int = 18) -> tuple[str, list[str]]:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "InfoGapOS/0.2 (+https://local)",
            "Accept": "application/rss+xml, application/json, text/xml, */*",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as response:
        return response.read(4_000_000).decode("utf-8", errors="replace"), []


def collect_signals(config: dict[str, Any]) -> tuple[list, dict[str, Any], list[str]]:
    signals = []
    errors = []
    stats: dict[str, Any] = {}
    for source in config["sources"]:
        if source.get("enabled", True) is False:
            stats[source["name"]] = {"status": "disabled", "count": 0}
            continue
        limit = int(source.get("limit", 40))
        try:
            if source['url']=='fixture:sample':
                raw=(Path(__file__).resolve().parents[2]/'tests/fixtures/sample.rss').read_text(encoding='utf-8')
                trust_notes=[]
            else:
                raw, trust_notes = fetch_url(source["url"], int(source.get("timeout", 18)))
            if source["type"] == "rss":
                parsed = parse_rss(source, raw, limit, trust_notes)
            elif source["type"] == "reddit":
                parsed = parse_reddit(source, raw, limit, trust_notes)
            else:
                parsed = []
            signals.extend(parsed)
            stats[source["name"]] = {"status": "ok", "count": len(parsed), "trust_notes": trust_notes}
        except Exception as exc:
            errors.append(f"{source['name']}: {exc}")
            stats[source["name"]] = {"status": "error", "count": 0, "error": str(exc)}
    return signals, stats, errors

