from __future__ import annotations

from infogap.models import Opportunity, RunMetadata


def render_markdown(opportunities: list[Opportunity], metadata: RunMetadata) -> str:
    lines = [
        "# InfoGap OS Report",
        "",
        f"Run: `{metadata.run_id}`",
        f"Generated: {metadata.generated_at}",
        "",
        "## Run Summary",
        "",
        f"- Raw signals: {metadata.raw_signal_count}",
        f"- Deduped signals: {metadata.deduped_signal_count}",
        f"- Opportunities: {metadata.opportunity_count}",
        f"- Blocked/review: {metadata.blocked_count}",
        "",
    ]
    if metadata.errors:
        lines.extend(["## Source Errors", ""])
        lines.extend([f"- {error}" for error in metadata.errors])
        lines.append("")
    if not opportunities:
        lines.extend(["## No Opportunities Found", "", "Try adding more keywords or widening source queries."])
        return "\n".join(lines)
    lines.extend(["## Top Opportunities", ""])
    for idx, opp in enumerate(opportunities, 1):
        lines.extend(render_opportunity(idx, opp))
    return "\n".join(lines)


def render_opportunity(idx: int, opp: Opportunity) -> list[str]:
    lines = [
        f"### {idx}. {opp.product}",
        "",
        f"- Score: {opp.score}/10",
        f"- Status: `{opp.status}`",
        f"- Council: {opp.council_verdict}",
        f"- Signal: [{opp.title}]({opp.url})",
        f"- Source: {opp.source}",
        f"- Keywords: {', '.join(opp.matched_keywords)}",
        f"- Target: {opp.target_user}",
        f"- Pain: {opp.pain}",
        f"- Project kit: {opp.project_dir or 'not generated'}",
        "",
        "Agent Decisions:",
    ]
    lines.extend([f"- {d.agent}: {d.score}/10 `{d.verdict}` - {d.reasoning}" for d in opp.agent_decisions])
    lines.extend(["", "Execution Score:"])
    lines.extend([f"- {key}: {value}" for key, value in opp.execution_score.items()])
    if opp.validation_summary:
        lines.extend(["", "Validation Summary:"])
        lines.extend(
            [
                f"- Decision: {opp.validation_summary.get('decision', 'untested')}",
                f"- Records: {opp.validation_summary.get('records', 0)}",
                f"- Impressions/Saves/Inquiries/Orders: {opp.validation_summary.get('impressions', 0)} / {opp.validation_summary.get('saves', 0)} / {opp.validation_summary.get('inquiries', 0)} / {opp.validation_summary.get('orders', 0)}",
                f"- Revenue: {opp.validation_summary.get('revenue', 0)}",
            ]
        )
    if opp.team_review:
        lines.extend(["", "Team Review:"])
        lines.extend(
            [
                f"- Mode: {opp.team_review.get('mode', '')}",
                f"- Final decision: {opp.team_review.get('final_decision', '')}",
                f"- Consensus: {opp.team_review.get('consensus', '')}",
                f"- QA gate: {opp.team_review.get('qa_gate', '')}",
            ]
        )
        dissent = opp.team_review.get("dissent", [])
        if dissent:
            lines.append(f"- Dissent: {'; '.join(dissent)}")
    lines.extend(["", "Market Validation:"])
    lines.extend([f"- Search keywords: {', '.join(opp.market_validation['search_keywords'])}", f"- Goal: {opp.market_validation['validation_goal']}", f"- Kill criteria: {opp.market_validation['kill_criteria']}"])
    lines.extend(["", "Pricing:"])
    lines.extend([f"- Entry/Core/Premium: {opp.pricing['entry_price']} / {opp.pricing['core_price']} / {opp.pricing['premium_price']}", f"- Upsell: {opp.pricing['upsell']}", f"- Refund risk: {opp.pricing['refund_risk']}"])
    if opp.finance_check:
        lines.extend(["", "Finance Check:"])
        lines.extend([f"- Build hours: {opp.finance_check.get('estimated_build_hours')}", f"- Delivery minutes/order: {opp.finance_check.get('estimated_delivery_minutes')}", f"- Unit economics: {opp.finance_check.get('go_note')}"])
    if opp.xianyu_titles:
        lines.extend(["", "Xianyu Titles:"])
        lines.extend([f"- {item}" for item in opp.xianyu_titles])
    if opp.xiaohongshu_titles:
        lines.extend(["", "Xiaohongshu Titles:"])
        lines.extend([f"- {item}" for item in opp.xiaohongshu_titles])
    if opp.channel_copy:
        lines.extend(["", "Channel Copy:"])
        lines.extend([f"- Description: {opp.channel_copy.get('xianyu_description', '')}", f"- Opening: {opp.channel_copy.get('opening_message', '')}"])
    lines.extend(["", "Fulfillment:"])
    lines.extend([f"- Type: {opp.fulfillment_plan['delivery_type']}", f"- Inputs: {', '.join(opp.fulfillment_plan['inputs_required'])}", f"- Outputs: {', '.join(opp.fulfillment_plan['output_files'])}", f"- SLA: {opp.fulfillment_plan['sla']}"])
    lines.extend(["", "Next Tasks:"])
    for stage, tasks in opp.next_tasks.items():
        lines.append(f"- {stage}: {', '.join(tasks)}")
    lines.extend(["", "Risk Review:"])
    lines.extend([f"- Level: `{opp.risk_review.level}`", f"- Tags: {', '.join(opp.risk_review.tags) or 'none'}"])
    lines.extend([f"- {note}" for note in opp.risk_notes])
    lines.append("")
    return lines
