from __future__ import annotations

import email.utils
import xml.etree.ElementTree as ET
from typing import Any

from infogap.models import Signal
from infogap.utils import canonicalize_url, clean_text, stable_id


def parse_date(value: str | None) -> str:
    if not value:
        return ""
    try:
        return email.utils.parsedate_to_datetime(value).isoformat()
    except Exception:
        return value


def parse_rss(source: dict[str, Any], raw: str, limit: int = 40, trust_notes: list[str] | None = None) -> list[Signal]:
    trust_notes = trust_notes or []
    root = ET.fromstring(raw)
    items = []
    rss_items = root.findall(".//item")
    atom_entries = root.findall(".//{http://www.w3.org/2005/Atom}entry")
    for item in rss_items[:limit]:
        title = clean_text(item.findtext("title"))
        link = clean_text(item.findtext("link"))
        summary = clean_text(item.findtext("description") or item.findtext("{http://purl.org/rss/1.0/modules/content/}encoded"))
        published = parse_date(item.findtext("pubDate") or item.findtext("published"))
        if title and link:
            canonical = canonicalize_url(link)
            items.append(Signal(stable_id(source["name"], canonical, title), source["name"], title, link, summary, published, canonical, trust_notes[:]))
    for entry in atom_entries[:limit]:
        title = clean_text(entry.findtext("{http://www.w3.org/2005/Atom}title"))
        link_el = entry.find("{http://www.w3.org/2005/Atom}link")
        link = clean_text(link_el.attrib.get("href", "")) if link_el is not None else ""
        summary = clean_text(entry.findtext("{http://www.w3.org/2005/Atom}summary") or entry.findtext("{http://www.w3.org/2005/Atom}content"))
        published = parse_date(entry.findtext("{http://www.w3.org/2005/Atom}published") or entry.findtext("{http://www.w3.org/2005/Atom}updated"))
        if title and link:
            canonical = canonicalize_url(link)
            items.append(Signal(stable_id(source["name"], canonical, title), source["name"], title, link, summary, published, canonical, trust_notes[:]))
    return items

