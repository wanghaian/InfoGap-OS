from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from infogap.models import Opportunity


REQUIRED_PROJECT_FILES = [
    "offer.md",
    "sop.md",
    "faq.md",
    "prompts.md",
    "delivery_message.md",
    "listing_xianyu.md",
    "listing_xhs.md",
    "validation_sheet.csv",
    "customer_intake.md",
    "delivery_checklist.md",
    "version_log.md",
    "refund_boundary.md",
    "project.json",
]

SECRET_MARKERS = ["sk-", "Bearer ", "BEGIN OPENAI", "ANTHROPIC_API_KEY=", "OPENAI_API_KEY="]
FORBIDDEN_CREDENTIAL_REQUESTS = [
    "请提供账号密码",
    "提供密码",
    "提供验证码",
    "请提供 API key",
    "请提供api key",
    "收集 API key",
    "收集api key",
    "提供 cookie",
    "提供 session token",
    "收密码",
]


def run_artifact_qa(opportunities: list[Opportunity]) -> dict[str, Any]:
    results = [check_opportunity_artifacts(opp) for opp in opportunities]
    passed = all(item["status"] in {"pass", "skipped"} for item in results)
    return {
        "status": "pass" if passed else "fail",
        "checks": results,
        "summary": {
            "checked": len([item for item in results if item["status"] != "skipped"]),
            "skipped": len([item for item in results if item["status"] == "skipped"]),
            "failed": len([item for item in results if item["status"] == "fail"]),
        },
    }


def check_opportunity_artifacts(opp: Opportunity) -> dict[str, Any]:
    safety_findings: list[str] = []
    if opp.risk_review.level != "allow" and (opp.xianyu_titles or opp.xiaohongshu_titles or opp.channel_copy):
        safety_findings.append("未放行风险机会不应生成销售标题或渠道文案。")
    copy_text = json.dumps(
        {
            "xianyu_titles": opp.xianyu_titles,
            "xiaohongshu_titles": opp.xiaohongshu_titles,
            "channel_copy": opp.channel_copy,
            "fulfillment_plan": opp.fulfillment_plan,
        },
        ensure_ascii=False,
    )
    credential_terms = [term for term in FORBIDDEN_CREDENTIAL_REQUESTS if term in copy_text]
    if credential_terms:
        safety_findings.append(f"销售或交付文案包含凭证请求风险词：{', '.join(credential_terms)}")
    secret_terms = [term for term in SECRET_MARKERS if term in copy_text]
    if secret_terms:
        safety_findings.append(f"输出中疑似包含密钥或 Authorization 信息：{', '.join(secret_terms)}")
    if safety_findings:
        report = {
            "opportunity_id": opp.id,
            "product": opp.product,
            "status": "fail",
            "findings": safety_findings,
        }
        opp.quality_report = report
        return report
    if opp.risk_review.level != "allow" or opp.status not in {"approved", "needs_research"}:
        report = {
            "opportunity_id": opp.id,
            "product": opp.product,
            "status": "skipped",
            "findings": ["风险或机会状态未放行，项目包检查跳过。"],
        }
        opp.quality_report = report
        return report
    findings: list[str] = []
    if not opp.project_dir:
        report = {
            "opportunity_id": opp.id,
            "product": opp.product,
            "status": "skipped",
            "findings": ["本机会未被本轮 project_kit_limit 选中，项目包检查跳过。"],
        }
        opp.quality_report = report
        return report
    else:
        project_dir = Path(opp.project_dir)
        for name in REQUIRED_PROJECT_FILES:
            path = project_dir / name
            if not path.exists():
                findings.append(f"缺少项目包文件：{name}")
        project_json = project_dir / "project.json"
        if project_json.exists():
            try:
                json.loads(project_json.read_text(encoding="utf-8"))
            except json.JSONDecodeError as exc:
                findings.append(f"project.json 无法解析：{exc}")
        for name in ["offer.md", "faq.md", "delivery_message.md", "listing_xianyu.md", "listing_xhs.md"]:
            path = project_dir / name
            if path.exists():
                content = path.read_text(encoding="utf-8")
                if opp.risk_notes[-1] not in content:
                    findings.append(f"{name} 缺少风控边界说明。")
                leaked = [term for term in SECRET_MARKERS if term in content]
                if leaked:
                    findings.append(f"{name} 疑似包含密钥或 Authorization 信息：{', '.join(leaked)}")
                credential_terms = [term for term in FORBIDDEN_CREDENTIAL_REQUESTS if term in content]
                if credential_terms:
                    findings.append(f"{name} 包含凭证请求风险词：{', '.join(credential_terms)}")
    report = {
        "opportunity_id": opp.id,
        "product": opp.product,
        "status": "fail" if findings else "pass",
        "findings": findings,
    }
    opp.quality_report = report
    return report
