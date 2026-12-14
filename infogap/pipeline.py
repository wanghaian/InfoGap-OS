from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Any, Callable

from infogap.agents import AgentContext, build_opportunity
from infogap.agents.llm import load_llm_runtime
from infogap.collectors import collect_signals
from infogap.config import config_hash
from infogap.models import Opportunity, RunMetadata, Signal
from infogap.quality import run_artifact_qa
from infogap.report import render_markdown
from infogap.storage import build_project_kits, new_run_dir, persist_run, write_latest
from infogap.team import build_team_review
from infogap.utils import keyword_matches_text
from infogap.validation import attach_validation_summaries, load_validation_log


def run_scan(root: Path, config: dict[str, Any], config_path: Path, progress: Callable[[str, dict[str, Any]], None] | None = None) -> tuple[list[Opportunity], RunMetadata, Path]:
    emit(progress, "run_start", 1, "创建本轮扫描目录")
    run_id, run_dir = new_run_dir(root, config["outputs"]["run_dir"])
    runtime = load_llm_runtime(config)
    emit(progress, "collect", 5, "抓取公开信号源")
    raw_signals, source_stats, errors = collect_signals(config)
    emit(progress, "dedupe", 18, f"抓到 {len(raw_signals)} 条信号，正在去重")
    deduped = dedupe(raw_signals)
    emit(progress, "analyze", 25, f"{len(deduped)} 条去重信号进入机会分析")
    all_opportunities = analyze(config, deduped, progress)
    emit(progress, "rank", 76, f"生成 {len(all_opportunities)} 个机会，正在排序和预检")
    all_opportunities.sort(key=sort_key, reverse=True)
    attach_validation_summaries(all_opportunities, load_validation_log(root))
    for opportunity in all_opportunities:
        opportunity.team_review = build_team_review(opportunity)
    preflight_quality = run_artifact_qa(all_opportunities)
    apply_quality_gate(all_opportunities, preflight_quality)
    report_opportunities = all_opportunities[: config.get("output_limit", 8)]
    emit(progress, "project_kits", 84, "生成可交付项目包")
    build_project_kits(root, config["outputs"]["project_dir"], report_opportunities, config.get("project_kit_limit", 3), run_id)
    emit(progress, "qa", 90, "运行项目包 QA gate")
    quality_report = run_artifact_qa(report_opportunities)
    blocked_count = len([opp for opp in all_opportunities if opp.status in {"blocked", "needs_redesign"}])
    metadata = RunMetadata(
        run_id=run_id,
        generated_at=dt.datetime.now().isoformat(timespec="seconds"),
        config_path=str(config_path),
        config_hash=config_hash(config),
        raw_signal_count=len(raw_signals),
        deduped_signal_count=len(deduped),
        opportunity_count=len(all_opportunities),
        blocked_count=blocked_count,
        source_stats=source_stats,
        errors=errors,
        agent_mode="llm_multi_agent_team" if runtime.enabled else "deterministic_multi_agent_team",
        model_provider=runtime.provider if runtime.enabled else "",
        model_name=runtime.model if runtime.enabled else "",
    )
    emit(progress, "report", 96, "写入 latest 报告和 run 归档")
    report = render_markdown(report_opportunities, metadata)
    persist_run(run_dir, config, raw_signals, deduped, all_opportunities, metadata, report, quality_report)
    write_latest(root, report_opportunities, metadata, report)
    emit(progress, "done", 100, f"扫描完成：{len(report_opportunities)} 个报告机会")
    return report_opportunities, metadata, run_dir


def dedupe(signals: list[Signal]) -> list[Signal]:
    by_key: dict[str, Signal] = {}
    for signal in signals:
        key = signal.canonical_url or f"{signal.source}:{signal.title.lower()}"
        if key in by_key:
            existing = by_key[key]
            if signal.source not in existing.resonance_sources:
                existing.resonance_sources.append(signal.source)
            continue
        signal.resonance_sources = [signal.source]
        by_key[key] = signal
    return list(by_key.values())


def analyze(config: dict[str, Any], signals: list[Signal], progress: Callable[[str, dict[str, Any]], None] | None = None) -> list[Opportunity]:
    opportunities: list[Opportunity] = []
    total = max(len(signals), 1)
    runtime = load_llm_runtime(config)
    llm_limit = int(config.get("ai_agents", {}).get("max_signals", 5))
    llm_used = 0
    for index, signal in enumerate(signals, 1):
        text = f"{signal.title} {signal.summary}"
        matches = keyword_matches_text(text, config["keywords"])
        if not matches:
            continue
        percent = 25 + int((index / total) * 45)
        emit(progress, "signal_match", percent, f"命中关键词：{signal.title[:96]}", {"index": index, "total": len(signals), "matches": matches})
        context = AgentContext(signal=signal, matches=matches, text=text)
        effective_config = config
        if runtime.enabled:
            if llm_limit <= 0 or llm_used < llm_limit:
                llm_used += 1
                limit_label = "不限" if llm_limit <= 0 else str(llm_limit)
                emit(progress, "llm_selected", percent, f"进入云模型多 Agent 分析 ({llm_used}/{limit_label})：{signal.title[:80]}")
            else:
                effective_config = deterministic_config(config)
                emit(progress, "llm_limit", percent, f"已达到本轮设置的 AI 分析上限，本条使用本地规则：{signal.title[:80]}")
        opportunity = build_opportunity(context, effective_config, progress)
        if opportunity:
            opportunities.append(opportunity)
            emit(progress, "opportunity_built", percent, f"生成机会：{opportunity.product[:96]}", {"status": opportunity.status, "score": opportunity.score})
    return opportunities


def deterministic_config(config: dict[str, Any]) -> dict[str, Any]:
    copied = dict(config)
    copied["ai_agents"] = dict(config.get("ai_agents", {}))
    copied["ai_agents"]["enabled"] = False
    return copied


def sort_key(item: Opportunity) -> tuple[int, int]:
    status_rank = {"approved": 3, "needs_research": 2, "candidate": 1, "needs_redesign": 0, "blocked": -1}
    return status_rank.get(item.status, 0), item.score


def apply_quality_gate(opportunities: list[Opportunity], quality_report: dict[str, Any]) -> None:
    failed_ids = {
        item.get("opportunity_id")
        for item in quality_report.get("checks", [])
        if item.get("status") == "fail"
    }
    if not failed_ids:
        return
    for opportunity in opportunities:
        if opportunity.id not in failed_ids:
            continue
        opportunity.status = "needs_redesign"
        opportunity.council_verdict = "REVISE: QA gate failed before project-kit generation."
        opportunity.score = min(opportunity.score, 6)
        opportunity.xianyu_titles = []
        opportunity.xiaohongshu_titles = []
        opportunity.channel_copy = {}
        opportunity.risk_notes.append("QA gate blocked sales artifacts before project-kit generation; rewrite the offer boundary before publishing.")
        if opportunity.team_review:
            opportunity.team_review["qa_gate"] = "blocked"
            opportunity.team_review["final_decision"] = "Revise"


def emit(progress: Callable[[str, dict[str, Any]], None] | None, phase: str, percent: int, message: str, extra: dict[str, Any] | None = None) -> None:
    if not progress:
        return
    payload = {"phase": phase, "percent": max(0, min(100, percent)), "message": message}
    if extra:
        payload.update(extra)
    progress(phase, payload)
