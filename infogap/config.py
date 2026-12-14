from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any


DEFAULT_PIPELINE = [
    "collect",
    "normalize",
    "scout",
    "demand_analyst",
    "marketplace_researcher",
    "packager",
    "risk_guard",
    "ops_builder",
    "strategy_council",
    "pricing_strategist",
    "finance_checker",
    "fulfillment_engineer",
    "copywriter",
    "artifact_builder",
    "report",
]


def load_config(path: Path) -> dict[str, Any]:
    config = json.loads(path.read_text(encoding="utf-8"))
    validate_config(config)
    config.setdefault("pipeline", DEFAULT_PIPELINE)
    config.setdefault("outputs", {})
    config["outputs"].setdefault("run_dir", "runs")
    config["outputs"].setdefault("project_dir", "projects")
    config["outputs"].setdefault("save_intermediate", True)
    config.setdefault("agents", {})
    config.setdefault("ai_agents", {})
    config["ai_agents"].setdefault("enabled", False)
    config["ai_agents"].setdefault("fallback_to_deterministic", True)
    config.setdefault("model", {})
    config["model"].setdefault("provider", "openai_compatible")
    config["model"].setdefault("name", "gpt-4.1-mini")
    config["model"].setdefault("base_url", "https://api.openai.com/v1")
    config["model"].setdefault("api_key_env", "OPENAI_API_KEY")
    config["model"].setdefault("temperature", 0.2)
    config["model"].setdefault("timeout_seconds", 60)
    return config


def validate_config(config: dict[str, Any]) -> None:
    required = ["keywords", "sources"]
    missing = [key for key in required if key not in config]
    if missing:
        raise ValueError(f"Missing required config keys: {', '.join(missing)}")
    if not isinstance(config["keywords"], list) or not config["keywords"]:
        raise ValueError("Config `keywords` must be a non-empty list.")
    if not isinstance(config["sources"], list) or not config["sources"]:
        raise ValueError("Config `sources` must be a non-empty list.")
    for source in config["sources"]:
        for key in ["name", "type", "url"]:
            if key not in source:
                raise ValueError(f"Source missing `{key}`: {source}")
        if source["type"] not in {"rss", "reddit"}:
            raise ValueError(f"Unsupported source type: {source['type']}")
    if "model" in config and "api_key" in config["model"]:
        raise ValueError("Do not store model.api_key in config. Use model.api_key_env and an environment variable.")


def config_hash(config: dict[str, Any]) -> str:
    encoded = json.dumps(config, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()[:12]
