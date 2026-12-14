from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from typing import Any, Iterable

from infogap.models import Opportunity, RunMetadata, Signal
from infogap.utils import slugify


def new_run_dir(root: Path, run_root: str = "runs") -> tuple[str, Path]:
    run_id = dt.datetime.now().strftime("%Y-%m-%d_%H%M%S")
    path = root / run_root / run_id
    path.mkdir(parents=True, exist_ok=True)
    return run_id, path


def write_json(path: Path, data: Any) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def write_jsonl(path: Path, rows: Iterable[dict[str, Any]]) -> None:
    path.write_text("\n".join(json.dumps(row, ensure_ascii=False) for row in rows) + "\n", encoding="utf-8")


def persist_run(run_dir: Path, config: dict[str, Any], raw_signals: list[Signal], deduped_signals: list[Signal], opportunities: list[Opportunity], metadata: RunMetadata, report: str, quality_report: dict[str, Any] | None = None) -> None:
    write_json(run_dir / "config.resolved.json", config)
    write_jsonl(run_dir / "00_raw_signals.jsonl", [signal.__dict__ for signal in raw_signals])
    write_jsonl(run_dir / "01_normalized_signals.jsonl", [signal.__dict__ for signal in deduped_signals])
    write_jsonl(
        run_dir / "02_agent_scores.jsonl",
        [
            {
                "opportunity_id": opp.id,
                "product": opp.product,
                "status": opp.status,
                "score": opp.score,
                "agent_decisions": [decision.__dict__ for decision in opp.agent_decisions],
                "team_review": opp.team_review,
            }
            for opp in opportunities
        ],
    )
    write_json(run_dir / "03_opportunities.json", [opp.to_dict() for opp in opportunities])
    write_json(run_dir / "04_risk_review.json", [{"id": opp.id, "product": opp.product, "risk_review": opp.risk_review.__dict__} for opp in opportunities])
    if quality_report is not None:
        write_json(run_dir / "05_quality_report.json", quality_report)
    write_json(run_dir / "audit.json", metadata.to_dict())
    (run_dir / "report.md").write_text(report, encoding="utf-8")


def write_latest(root: Path, opportunities: list[Opportunity], metadata: RunMetadata, report: str) -> None:
    reports = root / "reports"
    reports.mkdir(exist_ok=True)
    (reports / "latest.md").write_text(report, encoding="utf-8")
    write_json(reports / "opportunities.json", [opp.to_dict() for opp in opportunities])
    write_json(reports / "run_metadata.json", metadata.to_dict())


def build_project_kits(root: Path, project_root: str, opportunities: list[Opportunity], limit: int = 3, run_id: str = "") -> None:
    base = root / project_root
    base.mkdir(exist_ok=True)
    approved = [opp for opp in opportunities if opp.status in {"approved", "needs_research"} and opp.risk_review.level == "allow"]
    for opp in approved[:limit]:
        run_part = run_id or dt.datetime.now().strftime("%Y%m%d_%H%M%S")
        project_dir = base / f"{run_part}_{opp.id}_{slugify(opp.product, opp.id)}"
        project_dir.mkdir(parents=True, exist_ok=True)
        opp.project_dir = str(project_dir)
        (project_dir / "offer.md").write_text(render_offer(opp), encoding="utf-8")
        (project_dir / "sop.md").write_text(render_sop(opp), encoding="utf-8")
        (project_dir / "faq.md").write_text(render_faq(opp), encoding="utf-8")
        (project_dir / "prompts.md").write_text(render_prompts(opp), encoding="utf-8")
        (project_dir / "delivery_message.md").write_text(render_delivery(opp), encoding="utf-8")
        (project_dir / "listing_xianyu.md").write_text(render_xianyu(opp), encoding="utf-8")
        (project_dir / "listing_xhs.md").write_text(render_xhs(opp), encoding="utf-8")
        (project_dir / "validation_sheet.csv").write_text(render_validation_sheet(opp), encoding="utf-8")
        (project_dir / "customer_intake.md").write_text(render_customer_intake(opp), encoding="utf-8")
        (project_dir / "delivery_checklist.md").write_text(render_delivery_checklist(opp), encoding="utf-8")
        (project_dir / "version_log.md").write_text(render_version_log(opp), encoding="utf-8")
        (project_dir / "refund_boundary.md").write_text(render_refund_boundary(opp), encoding="utf-8")
        write_json(project_dir / "project.json", opp.to_dict())


def render_offer(opp: Opportunity) -> str:
    return f"""# {opp.product}

## Target
{opp.target_user}

## Pain
{opp.pain}

## Deliverables
{bullets(opp.deliverables)}

## Pricing
- Entry: {opp.pricing["entry_price"]}
- Core: {opp.pricing["core_price"]}
- Premium: {opp.pricing["premium_price"]}
- Upsell: {opp.pricing["upsell"]}

## Unit Economics
- Build hours: {opp.finance_check.get("estimated_build_hours", "n/a")}
- Delivery minutes/order: {opp.finance_check.get("estimated_delivery_minutes", "n/a")}
- Margin note: {opp.pricing["gross_margin_note"]}

## Boundary
{opp.risk_notes[-1]}

## Team Review
- Final decision: {opp.team_review.get("final_decision", "n/a")}
- Consensus: {opp.team_review.get("consensus", "n/a")}
- QA gate: {opp.team_review.get("qa_gate", "n/a")}
"""


def render_sop(opp: Opportunity) -> str:
    return f"""# SOP

## Inputs Required
{bullets(opp.fulfillment_plan["inputs_required"])}

## Output Files
{bullets(opp.fulfillment_plan["output_files"])}

## Steps
{bullets(opp.validation_steps)}

## Demand Validation Formula
{bullets(opp.market_validation.get("validation_criteria", []))}

## Daily 30-Minute Training Loop
{bullets(opp.market_validation.get("daily_training_loop", []))}

## Fulfillment
{bullets(opp.automation_stack)}
"""


def render_faq(opp: Opportunity) -> str:
    replies = opp.channel_copy.get("objection_replies", {})
    lines = [f"# FAQ\n", f"## 售后边界\n{opp.risk_notes[-1]}\n"]
    for question, answer in replies.items():
        lines.append(f"## {question}\n{answer}\n")
    return "\n".join(lines)


def render_prompts(opp: Opportunity) -> str:
    return f"""# Prompts / Templates

## 需求澄清
请描述你的场景、目标结果、已有素材和限制条件。我会判断适合自助模板还是报告/配置版。

## 交付检查
目标用户：{opp.target_user}
痛点：{opp.pain}
交付物：{", ".join(opp.deliverables)}
"""


def render_delivery(opp: Opportunity) -> str:
    return f"""# Delivery Message

你好，已收到。请先确认你的需求属于以下哪种：

{bullets(opp.fulfillment_plan["inputs_required"])}

模板版会自动发送固定链接；报告/配置版一般 24 小时内交付。

边界说明：{opp.risk_notes[-1]}
"""


def render_xianyu(opp: Opportunity) -> str:
    return f"""# Xianyu Listing

## Titles
{bullets(opp.xianyu_titles)}

## Description
{opp.channel_copy.get("xianyu_description", "")}

## Opening Message
{opp.channel_copy.get("opening_message", "")}

## Boundary
{opp.risk_notes[-1]}
"""


def render_xhs(opp: Opportunity) -> str:
    return f"""# Xiaohongshu Listing

## Titles
{bullets(opp.xiaohongshu_titles)}

## Note Structure
- 痛点开场：{opp.pain}
- 前后对比：展示使用前后的时间/步骤变化。
- 模板截图：展示交付物目录，不展示客户隐私。
- 评论引导：需要模板或诊断可以说你的场景。

## Boundary
{opp.risk_notes[-1]}
"""


def render_validation_sheet(opp: Opportunity) -> str:
    return "\n".join(
        [
            "date,channel,title_variant,impressions,saves,inquiries,orders,refunds,revenue,notes",
            f",xianyu,{csv_cell((opp.xianyu_titles or [''])[0])},0,0,0,0,0,0,",
            f",xiaohongshu,{csv_cell((opp.xiaohongshu_titles or [''])[0])},0,0,0,0,0,0,",
        ]
    ) + "\n"


def render_customer_intake(opp: Opportunity) -> str:
    return f"""# Customer Intake

## 购买前只问这些
{bullets(opp.fulfillment_plan["inputs_required"])}

## 不收集
- 账号密码
- API key
- Cookie 或 session token
- 验证码

## 适配判断
- 用户场景：
- 目标结果：
- 需要自助模板还是报告/配置版：

## Boundary
{opp.risk_notes[-1]}
"""


def render_delivery_checklist(opp: Opportunity) -> str:
    return f"""# Delivery Checklist

## Before Delivery
- 确认用户输入不包含账号密码、API key、cookie 或验证码。
- 确认交付内容只包含教程、模板、诊断或配置建议。
- 确认不承诺平台结果、排名、收益或官方授权。

## Output Files
{bullets(opp.fulfillment_plan["output_files"])}

## Auto Reply Flow
{bullets(opp.fulfillment_plan.get("auto_reply_flow", []))}

## Boundary
{opp.risk_notes[-1]}
"""


def render_version_log(opp: Opportunity) -> str:
    return f"""# Version Log

## v0.1
- 初版产品：{opp.product}
- 初始验证目标：{opp.market_validation.get("validation_goal", "")}
- Kill criteria：{opp.market_validation.get("kill_criteria", "")}

## 每次更新记录
- 日期：
- 新增用户问题：
- 修改了哪些标题/FAQ/SOP：
- 数据变化：
"""


def render_refund_boundary(opp: Opportunity) -> str:
    return f"""# Refund Boundary

## 可退款情况
- 交付文件缺失或无法打开。
- 实际交付内容与页面说明不一致。

## 不承诺
- 不保证销量、排名、搜索曝光或平台审核结果。
- 不提供账号代登、账号转售、付费绕过、凭证收集或官方身份冒充。

## Boundary
{opp.risk_notes[-1]}
"""


def csv_cell(value: str) -> str:
    text = str(value).replace('"', '""')
    return f'"{text}"'


def bullets(items: list[str]) -> str:
    return "\n".join(f"- {item}" for item in items)
