from __future__ import annotations

from typing import Any

from infogap.models import Opportunity


ROLE_ORDER = ["CEO", "Market", "CTO", "Risk", "Ops", "QA"]


def build_team_review(opp: Opportunity) -> dict[str, Any]:
    decisions = {item.agent: item for item in opp.agent_decisions}
    risk = opp.risk_review.level
    validation = opp.validation_summary or {}
    market = decisions.get("marketplace_researcher")
    packager = decisions.get("packager")
    council = decisions.get("strategy_council")
    qa_gate = "pass" if opp.status in {"approved", "needs_research"} and risk == "allow" else "hold"
    if risk == "block":
        qa_gate = "blocked"

    dialogue = [
        {
            "role": "CEO",
            "stance": ceo_stance(opp, validation),
            "message": f"把机会收敛成可测试商品：{opp.product}。验证状态：{validation.get('decision', 'untested')}；当前结论是 {opp.council_verdict}",
        },
        {
            "role": "Market",
            "stance": "validate",
            "message": market_message(opp, validation),
        },
        {
            "role": "CTO",
            "stance": "ship_small",
            "message": f"保持半自动交付：{opp.fulfillment_plan['delivery_type']}；工具链为 {', '.join(opp.fulfillment_plan['tools'][:4])}。",
        },
        {
            "role": "Risk",
            "stance": risk,
            "message": "风控通过，可以生成上架文案。" if risk == "allow" else "风控未通过，禁止生成或发布销售文案。",
        },
        {
            "role": "Ops",
            "stance": "ready" if opp.project_dir or risk == "allow" else "blocked",
            "message": f"今日动作：{', '.join(opp.next_tasks.get('today', [])[:3])}",
        },
        {
            "role": "QA",
            "stance": qa_gate,
            "message": "质量门允许进入项目包和人工发布确认。" if qa_gate == "pass" else "质量门要求先补验证、重写边界或停止商品化。",
        },
    ]
    objections = []
    if market and market.verdict == "needs_market_check":
        objections.append("市场证据仍是待验证状态，不能把计划伪装成已验证需求。")
    if risk != "allow":
        objections.append("风险闸门未放行，copywriter 和 artifact_builder 只能保留分析，不可进入销售发布。")
    if opp.score < 8:
        objections.append("总分未达到强 Go 标准，建议先缩小人群或换标题测试。")
    if validation.get("decision") == "revise_or_kill":
        objections.append("验证数据已显示曝光后无咨询，下一轮必须换标题、人群或停止投入。")

    return {
        "mode": "deterministic_multi_agent_team",
        "roles": ROLE_ORDER,
        "dialogue": dialogue,
        "consensus": consensus_for(opp, qa_gate),
        "dissent": objections,
        "final_decision": final_decision_for(opp, qa_gate),
        "qa_gate": qa_gate,
        "stage_scores": {
            "market": market.score if market else 0,
            "packaging": packager.score if packager else 0,
            "strategy": council.score if council else 0,
            "risk": decisions.get("risk_guard").score if decisions.get("risk_guard") else 0,
            "finance": decisions.get("finance_checker").score if decisions.get("finance_checker") else 0,
        },
    }


def ceo_stance(opp: Opportunity, validation: dict[str, Any]) -> str:
    if validation.get("decision") == "double_down":
        return "double_down"
    if validation.get("decision") == "revise_or_kill":
        return "revise"
    return "go" if opp.status == "approved" else "revise" if opp.status == "needs_research" else "hold"


def market_message(opp: Opportunity, validation: dict[str, Any]) -> str:
    if validation.get("records", 0):
        return (
            f"已记录 {validation.get('records', 0)} 次验证：曝光 {validation.get('impressions', 0)}、"
            f"收藏 {validation.get('saves', 0)}、咨询 {validation.get('inquiries', 0)}、订单 {validation.get('orders', 0)}。"
        )
    return f"先用 {', '.join(opp.market_validation['search_keywords'][:3])} 做 48 小时货架验证；目标是 {opp.market_validation['validation_goal']}"


def consensus_for(opp: Opportunity, qa_gate: str) -> str:
    if qa_gate == "blocked":
        return "团队一致认为命中红线，保留学习记录但停止商品化。"
    if qa_gate == "pass":
        return "团队一致认为可以生成执行包，并进入人工确认后的 48 小时小额验证。"
    if opp.status == "needs_research":
        return "团队认为方向可保留，但必须先补平台搜索和真实咨询证据。"
    return "团队认为信号偏弱或边界不清，暂不作为优先机会。"


def final_decision_for(opp: Opportunity, qa_gate: str) -> str:
    if qa_gate == "blocked":
        return "Kill"
    if opp.status == "approved" and qa_gate == "pass":
        return "Go"
    if opp.status in {"needs_research", "candidate", "needs_redesign"}:
        return "Revise"
    return "Hold"
