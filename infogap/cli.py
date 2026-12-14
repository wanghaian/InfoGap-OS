from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from infogap.config import load_config, validate_config
from infogap.pipeline import run_scan


ROOT = Path(__file__).resolve().parents[1]


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] == "--config":
        argv = ["scan", *argv]
    parser = argparse.ArgumentParser(description="InfoGap OS: opportunity-to-cash pipeline.")
    sub = parser.add_subparsers(dest="command")

    scan = sub.add_parser("scan", help="Collect signals and generate opportunity execution packs.")
    scan.add_argument("--config", default="demo.json")

    legacy = sub.add_parser("run", help="Alias for scan.")
    legacy.add_argument("--config", default="demo.json")

    agents = sub.add_parser("agents", help="List the multi-agent pipeline.")
    agents.add_argument("--json", action="store_true")

    validate = sub.add_parser("validate-config", help="Validate a config file.")
    validate.add_argument("config")

    args = parser.parse_args(argv)
    if args.command is None:
        args.command = "scan"
        args.config = "demo.json"

    if args.command in {"scan", "run"}:
        config_path = resolve(args.config)
        config = load_config(config_path)
        opportunities, metadata, run_dir = run_scan(ROOT, config, config_path)
        print(f"Run: {metadata.run_id}")
        print(f"Signals collected: {metadata.raw_signal_count}")
        print(f"Signals after dedupe: {metadata.deduped_signal_count}")
        print(f"Opportunities generated: {len(opportunities)}")
        print(f"Run dir: {run_dir}")
        print(f"Markdown report: {ROOT / 'reports' / 'latest.md'}")
        print(f"JSON report: {ROOT / 'reports' / 'opportunities.json'}")
        print(f"Quality report: {run_dir / '05_quality_report.json'}")
        if opportunities:
            print()
            print("Top 3:")
            for item in opportunities[:3]:
                decision = item.team_review.get("final_decision", "n/a")
                print(f"- {item.score}/10 [{item.status}/{decision}] {item.product}")
        return 0

    if args.command == "agents":
        pipeline = [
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
        ]
        if args.json:
            print(json.dumps(pipeline, ensure_ascii=False, indent=2))
        else:
            for idx, name in enumerate(pipeline, 1):
                print(f"{idx}. {name}")
        return 0

    if args.command == "validate-config":
        config_path = resolve(args.config)
        validate_config(json.loads(config_path.read_text(encoding="utf-8")))
        print(f"OK: {config_path}")
        return 0

    parser.print_help()
    return 2


def resolve(path: str) -> Path:
    config_path = Path(path)
    if not config_path.is_absolute():
        config_path = ROOT / config_path
    if not config_path.exists():
        print(f"Config not found: {config_path}", file=sys.stderr)
        raise SystemExit(2)
    return config_path
