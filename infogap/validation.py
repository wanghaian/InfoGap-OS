from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from typing import Any

from infogap.models import Opportunity, ValidationRecord


EMPTY_VALIDATION_SUMMARY = {
    "records": 0,
    "impressions": 0,
    "saves": 0,
    "inquiries": 0,
    "orders": 0,
    "refunds": 0,
    "revenue": 0,
    "conversion_rate": 0,
    "decision": "untested",
    "last_recorded_at": "",
}


def validation_log_path(root: Path) -> Path:
    return root / "reports" / "validation_log.json"


def load_validation_log(root: Path, strict: bool = False) -> list[dict[str, Any]]:
    path = validation_log_path(root)
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        if strict:
            raise ValueError(f"validation_log.json is invalid JSON: {exc}") from exc
        return []
    if not isinstance(data, list):
        if strict:
            raise ValueError("validation_log.json must contain a list")
        return []
    return data


def write_validation_log(root: Path, records: list[dict[str, Any]]) -> None:
    path = validation_log_path(root)
    path.parent.mkdir(exist_ok=True)
    temp_path = path.with_suffix(".json.tmp")
    temp_path.write_text(json.dumps(records, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temp_path.replace(path)


def append_validation_record(root: Path, payload: dict[str, Any]) -> ValidationRecord:
    record = ValidationRecord(
        opportunity_id=clean_text(payload.get("opportunity_id"), 120),
        recorded_at=dt.datetime.now().isoformat(timespec="seconds"),
        channel=clean_text(payload.get("channel") or "manual", 40),
        impressions=non_negative_int(payload.get("impressions")),
        saves=non_negative_int(payload.get("saves")),
        inquiries=non_negative_int(payload.get("inquiries")),
        orders=non_negative_int(payload.get("orders")),
        refunds=non_negative_int(payload.get("refunds")),
        revenue=non_negative_float(payload.get("revenue")),
        notes=clean_text(payload.get("notes"), 500),
    )
    if not record.opportunity_id:
        raise ValueError("Missing opportunity_id")
    records = load_validation_log(root, strict=True)
    records.append(record.to_dict())
    write_validation_log(root, records)
    return record


def attach_validation_summaries(opportunities: list[Opportunity], records: list[dict[str, Any]]) -> None:
    by_id: dict[str, list[dict[str, Any]]] = {}
    for record in records:
        opportunity_id = str(record.get("opportunity_id") or "")
        if opportunity_id:
            by_id.setdefault(opportunity_id, []).append(record)
    for opportunity in opportunities:
        opportunity.validation_summary = summarize_records(by_id.get(opportunity.id, []))


def summarize_records(records: list[dict[str, Any]]) -> dict[str, Any]:
    if not records:
        return dict(EMPTY_VALIDATION_SUMMARY)
    summary = dict(EMPTY_VALIDATION_SUMMARY)
    summary["records"] = len(records)
    for key in ["impressions", "saves", "inquiries", "orders", "refunds"]:
        summary[key] = sum(non_negative_int(record.get(key)) for record in records)
    summary["revenue"] = round(sum(non_negative_float(record.get("revenue")) for record in records), 2)
    summary["last_recorded_at"] = max(str(record.get("recorded_at") or "") for record in records)
    summary["conversion_rate"] = round(summary["orders"] / summary["impressions"], 4) if summary["impressions"] else 0
    summary["decision"] = validation_decision(summary)
    return summary


def validation_decision(summary: dict[str, Any]) -> str:
    if summary["orders"] > 0:
        return "double_down"
    if summary["inquiries"] >= 3 or summary["saves"] >= 10:
        return "keep_testing"
    if summary["records"] >= 2 and summary["impressions"] >= 100 and summary["inquiries"] == 0:
        return "revise_or_kill"
    return "untested"


def clean_text(value: Any, limit: int) -> str:
    return str(value or "").strip()[:limit]


def non_negative_int(value: Any) -> int:
    try:
        return max(0, int(float(value or 0)))
    except (TypeError, ValueError):
        return 0


def non_negative_float(value: Any) -> float:
    try:
        return max(0, float(value or 0))
    except (TypeError, ValueError):
        return 0
