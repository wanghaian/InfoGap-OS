from __future__ import annotations

from typing import Any, Callable

from .base import AgentContext, decision, has_any
from .llm import load_llm_runtime, run_llm_agent_pipeline
from .risk import compliance_boundary, review_risk
from infogap.models import AgentDecision, Opportunity
from infogap.team import build_team_review
from infogap.utils import stable_id


GENERIC_KEYWORDS = {"ai", "workflow", "automation"}
VALIDATION_CRITERIA = [
    "强需求：用户是否正在主动搜索这个问题。",
    "认知门槛：懂的人觉得简单，小白觉得复杂。",
    "时间窗口：是否刚出现、竞争还少。",
    "交付简单：能否做成教程、模板、代配置或自动化服务。",
    "成本可控：单次交付成本是否远低于售价。",
    "风险可控：不碰账号转卖、盗版、违规绕过和虚假承诺。",
]
DAILY_TRAINING_LOOP = [
    "10 分钟扫 Product Hunt、Hacker News、Reddit、趋势榜和社群信号。",
    "10 分钟搜闲鱼/小红书/淘宝：记录竞品价格、想要数、评论问题。",
    "10 分钟填表：关键词、目标用户、痛点、交付物、成本、售价、风险、自动化方式。",
]


def build_opportunity(context: AgentContext, config: dict[str, Any] | None = None, progress: Callable[[str, dict[str, Any]], None] | None = None) -> Opportunity | None:
    config = config or {}
    blueprint = blueprint_for(context.text, context.matches)
    risk = review_risk(context.text, blueprint["product"])
    decisions = build_decisions(context, blueprint, risk.level)
    team_mode = "deterministic_multi_agent_team"

    runtime = load_llm_runtime(config)
    if runtime.enabled:
        try:
            state = deterministic_state_for(context, blueprint, decisions)
            ai_state = run_llm_agent_pipeline(context.signal, context.matches, state, runtime, progress)
            blueprint = blueprint_from_state(ai_state, blueprint)
            risk = review_risk(risk_text_for(context.text, blueprint), blueprint["product"])
            decisions = decisions_from_state(ai_state, context, blueprint, risk.level)
            team_mode = "llm_multi_agent_team"
        except Exception:
            if not runtime.fallback_to_deterministic:
                raise
            team_mode = "deterministic_fallback_after_llm_error"

    total = weighted_score(decisions, context.matches, risk.level, config)
    status = status_for(total, risk.level, blueprint["specificity"])
    if status == "filtered":
        return None
    execution_score = execution_score_for(decisions, risk.level)
    product = blueprint["product"]
    risk_notes = risk.notes + [compliance_boundary(product)]
    opp_id = stable_id(context.signal.canonical_url or context.signal.url, product)
    opportunity = Opportunity(
        id=opp_id,
        title=context.signal.title,
        source=context.signal.source,
        url=context.signal.url,
        summary=context.signal.summary[:500],
        matched_keywords=context.matches,
        score=total,
        status=status,
        council_verdict=council_verdict(status, risk.level),
        agent_decisions=decisions,
        target_user=blueprint["target_user"],
        pain=blueprint["pain"],
        product=product,
        deliverables=blueprint["deliverables"],
        xianyu_titles=[] if risk.level != "allow" else blueprint["xianyu_titles"],
        xiaohongshu_titles=[] if risk.level != "allow" else blueprint["xiaohongshu_titles"],
        price_test=blueprint["price_test"],
        validation_steps=blueprint["validation_steps"],
        automation_stack=blueprint["automation_stack"],
        risk_notes=risk_notes,
        risk_review=risk,
        market_validation=blueprint["market_validation"],
        pricing=blueprint["pricing"],
        finance_check=blueprint["finance_check"],
        channel_copy={} if risk.level != "allow" else blueprint["channel_copy"],
        fulfillment_plan=blueprint["fulfillment_plan"],
        next_tasks=blueprint["next_tasks"],
        execution_score=execution_score,
    )
    opportunity.team_review = build_team_review(opportunity)
    opportunity.team_review["mode"] = team_mode
    return opportunity


def deterministic_state_for(context: AgentContext, blueprint: dict[str, Any], decisions: list[AgentDecision]) -> dict[str, Any]:
    return {
        "agent_mode": "deterministic_seed",
        "title": context.signal.title,
        "summary": context.signal.summary[:500],
        "matched_keywords": context.matches,
        "target_user": blueprint["target_user"],
        "pain": blueprint["pain"],
        "product": blueprint["product"],
        "deliverables": blueprint["deliverables"],
        "xianyu_titles": blueprint["xianyu_titles"],
        "xiaohongshu_titles": blueprint["xiaohongshu_titles"],
        "price_test": blueprint["price_test"],
        "validation_steps": blueprint["validation_steps"],
        "automation_stack": blueprint["automation_stack"],
        "market_validation": blueprint["market_validation"],
        "pricing": blueprint["pricing"],
        "channel_copy": blueprint["channel_copy"],
        "fulfillment_plan": blueprint["fulfillment_plan"],
        "next_tasks": blueprint["next_tasks"],
        "specificity": blueprint["specificity"],
        "agent_decisions": [item.__dict__ for item in decisions],
    }


def blueprint_from_state(state: dict[str, Any], fallback: dict[str, Any]) -> dict[str, Any]:
    blueprint = dict(fallback)
    for key in [
        "product",
        "target_user",
        "pain",
        "deliverables",
        "xianyu_titles",
        "xiaohongshu_titles",
        "price_test",
        "validation_steps",
        "automation_stack",
        "market_validation",
        "pricing",
        "finance_check",
        "channel_copy",
        "fulfillment_plan",
        "next_tasks",
        "specificity",
    ]:
        if key in state and state[key] not in (None, "", [], {}):
            blueprint[key] = state[key]
    normalize_blueprint(blueprint, fallback)
    return blueprint


def normalize_blueprint(blueprint: dict[str, Any], fallback: dict[str, Any]) -> None:
    list_keys = ["deliverables", "xianyu_titles", "xiaohongshu_titles", "validation_steps", "automation_stack"]
    dict_keys = ["market_validation", "pricing", "finance_check", "channel_copy", "fulfillment_plan", "next_tasks"]
    for key in list_keys:
        if not isinstance(blueprint.get(key), list):
            blueprint[key] = fallback[key]
        blueprint[key] = [str(item) for item in blueprint[key] if item][:12]
    for key in dict_keys:
        if not isinstance(blueprint.get(key), dict):
            blueprint[key] = fallback[key]
    if not isinstance(blueprint.get("specificity"), int):
        try:
            blueprint["specificity"] = int(blueprint.get("specificity", fallback["specificity"]))
        except (TypeError, ValueError):
            blueprint["specificity"] = fallback["specificity"]
    blueprint["specificity"] = max(1, min(5, blueprint["specificity"]))
    ensure_market_validation(blueprint, fallback)
    ensure_pricing(blueprint, fallback)
    ensure_finance_check(blueprint, fallback)
    ensure_fulfillment_plan(blueprint, fallback)
    ensure_channel_copy(blueprint, fallback)
    ensure_next_tasks(blueprint, fallback)


def ensure_market_validation(blueprint: dict[str, Any], fallback: dict[str, Any]) -> None:
    market = blueprint["market_validation"]
    base = fallback["market_validation"]
    market.setdefault("search_keywords", base["search_keywords"])
    market.setdefault("platforms", base["platforms"])
    market.setdefault("validation_goal", base["validation_goal"])
    market.setdefault("kill_criteria", base["kill_criteria"])
    market.setdefault("evidence_needed", base["evidence_needed"])
    market.setdefault("validation_criteria", VALIDATION_CRITERIA)
    market.setdefault("daily_training_loop", DAILY_TRAINING_LOOP)
    for key in ["search_keywords", "platforms", "evidence_needed", "validation_criteria", "daily_training_loop"]:
        market[key] = clean_string_list(market.get(key), base.get(key, []))


def ensure_pricing(blueprint: dict[str, Any], fallback: dict[str, Any]) -> None:
    pricing = blueprint["pricing"]
    base = fallback["pricing"]
    for key in ["entry_price", "core_price", "premium_price", "upsell", "refund_risk", "gross_margin_note"]:
        pricing.setdefault(key, base[key])
    for key in ["entry_price", "core_price", "premium_price"]:
        pricing[key] = safe_int(pricing.get(key), base[key])


def ensure_finance_check(blueprint: dict[str, Any], fallback: dict[str, Any]) -> None:
    finance = blueprint["finance_check"]
    base = fallback["finance_check"]
    for key in ["estimated_build_hours", "estimated_delivery_minutes", "gross_margin_score", "refund_burden", "go_note"]:
        finance.setdefault(key, base[key])
    finance["estimated_build_hours"] = max(0, safe_float(finance.get("estimated_build_hours"), base["estimated_build_hours"]))
    finance["estimated_delivery_minutes"] = max(0, safe_int(finance.get("estimated_delivery_minutes"), base["estimated_delivery_minutes"]))
    finance["gross_margin_score"] = max(1, min(5, safe_int(finance.get("gross_margin_score"), base["gross_margin_score"])))


def ensure_fulfillment_plan(blueprint: dict[str, Any], fallback: dict[str, Any]) -> None:
    plan = blueprint["fulfillment_plan"]
    base = fallback["fulfillment_plan"]
    for key in ["delivery_type", "inputs_required", "output_files", "sla", "automation_level", "tools"]:
        plan.setdefault(key, base[key])
    for key in ["inputs_required", "output_files", "tools"]:
        if not isinstance(plan.get(key), list):
            plan[key] = base[key]
        plan[key] = clean_string_list(plan.get(key), base[key])
    if "auto_reply_flow" not in plan:
        plan["auto_reply_flow"] = base.get("auto_reply_flow", [])
    plan["auto_reply_flow"] = clean_string_list(plan.get("auto_reply_flow"), base.get("auto_reply_flow", []))


def ensure_channel_copy(blueprint: dict[str, Any], fallback: dict[str, Any]) -> None:
    copy = blueprint["channel_copy"]
    base = fallback["channel_copy"]
    for key in ["xianyu_description", "opening_message", "objection_replies"]:
        copy.setdefault(key, base[key])
    if not isinstance(copy.get("objection_replies"), dict):
        copy["objection_replies"] = base["objection_replies"]
    else:
        copy["objection_replies"] = {
            str(question): str(answer)
            for question, answer in copy["objection_replies"].items()
            if question and answer
        } or base["objection_replies"]


def ensure_next_tasks(blueprint: dict[str, Any], fallback: dict[str, Any]) -> None:
    tasks = blueprint["next_tasks"]
    base = fallback["next_tasks"]
    for key in ["today", "48h", "after_first_order"]:
        tasks.setdefault(key, base[key])
        if not isinstance(tasks[key], list):
            tasks[key] = base[key]
        tasks[key] = clean_string_list(tasks[key], base[key])


def risk_text_for(text: str, blueprint: dict[str, Any]) -> str:
    copy = blueprint.get("channel_copy", {})
    return " ".join(
        [
            text,
            blueprint.get("product", ""),
            " ".join(blueprint.get("deliverables", [])),
            " ".join(blueprint.get("xianyu_titles", [])),
            " ".join(blueprint.get("xiaohongshu_titles", [])),
            str(copy.get("xianyu_description", "")) if isinstance(copy, dict) else "",
            str(copy.get("opening_message", "")) if isinstance(copy, dict) else "",
        ]
    )


def decisions_from_state(state: dict[str, Any], context: AgentContext, blueprint: dict[str, Any], risk_level: str) -> list[AgentDecision]:
    items = state.get("agent_decisions", [])
    decisions: list[AgentDecision] = []
    if isinstance(items, list):
        for item in items:
            if not isinstance(item, dict) or "agent" not in item:
                continue
            decisions.append(
                decision(
                    str(item["agent"]),
                    safe_int(item.get("score", 5), 5),
                    str(item.get("verdict", f"{item['agent']}_done")),
                    str(item.get("reasoning", "")),
                    [str(evidence) for evidence in item.get("evidence", []) if evidence] if isinstance(item.get("evidence", []), list) else [],
                )
            )
    expected = [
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
    fallback = {item.agent: item for item in build_decisions(context, blueprint, risk_level)}
    by_agent = {item.agent: item for item in decisions}
    ordered = [by_agent.get(agent) or fallback[agent] for agent in expected]
    ordered[4] = hard_risk_decision(ordered[4], risk_level)
    if risk_level != "allow":
        ordered[10] = decision("copywriter", 1, "copy_blocked", ordered[10].reasoning or "风险闸门未放行，禁止生成销售文案。", ordered[10].evidence)
        ordered[11] = decision("artifact_builder", 1, "kit_blocked", ordered[11].reasoning or "风险闸门未放行，禁止生成项目销售包。", ordered[11].evidence)
    return ordered


def hard_risk_decision(item: AgentDecision, risk_level: str) -> AgentDecision:
    score = {"allow": 9, "review": 5, "block": 1}[risk_level]
    return decision("risk_guard", score, risk_level, item.reasoning or "本地风控硬闸门复核完成。", item.evidence)


def safe_int(value: Any, default: int) -> int:
    try:
        return int(round(float(value)))
    except (TypeError, ValueError):
        return default


def safe_float(value: Any, default: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def clean_string_list(value: Any, fallback: list[Any], limit: int = 12) -> list[str]:
    if not isinstance(value, list):
        value = fallback
    return [str(item) for item in value if item][:limit]


def build_decisions(context: AgentContext, blueprint: dict[str, Any], risk_level: str) -> list[AgentDecision]:
    text = context.text.lower()
    matches = context.matches
    specificity = blueprint["specificity"]
    risk_score = {"allow": 9, "review": 5, "block": 1}[risk_level]
    demand_score = min(10, 3 + specificity + (2 if has_any(text, ["how", "cost", "follow", "brand", "privacy", "overwhelmed", "broke"]) else 0))
    packager_score = min(10, 4 + len(blueprint["deliverables"]) // 2 + specificity)
    marketplace_score = min(10, 4 + specificity)
    fulfillment_score = min(10, 4 + specificity + (2 if blueprint["fulfillment_plan"]["automation_level"] != "manual" else 0))
    pricing_score = min(10, 5 + specificity + (1 if blueprint["pricing"]["refund_risk"] != "高" else -1))
    finance_score = min(10, 4 + safe_int(blueprint["finance_check"]["gross_margin_score"], 4) + (1 if blueprint["finance_check"]["refund_burden"] != "高" else -1))
    fulfillment_engineer_score = min(10, fulfillment_score + (1 if "auto_reply_flow" in blueprint["fulfillment_plan"] else 0))
    copy_score = min(10, 4 + specificity + (1 if blueprint["xianyu_titles"] and blueprint["xiaohongshu_titles"] else 0))
    artifact_score = min(10, 4 + len(blueprint["fulfillment_plan"]["output_files"]) + (1 if blueprint["next_tasks"] else 0))
    if risk_level == "block":
        council_score = 1
        council_verdict_label = "kill"
        council_reasoning = "命中合规红线，不能进入商品化执行。"
    elif risk_level == "review":
        council_score = 5
        council_verdict_label = "revise"
        council_reasoning = "需要重写交付边界和承诺方式后再验证。"
    else:
        council_score = min(10, (demand_score + packager_score + marketplace_score + fulfillment_score) // 4 + 1)
        council_verdict_label = "go_candidate" if council_score >= 7 else "revise_candidate"
        council_reasoning = "需求、包装、渠道验证和交付链路已能进入小额 48 小时测试。"
    return [
        decision("scout", min(10, 3 + len(matches) + (2 if has_any(text, ["new", "launch", "released", "beta", "trend"]) else 0) + specificity), "signal_found", "信号与关键词匹配，并具备一定时间窗口。", matches),
        decision("demand_analyst", demand_score, "demand_detected", blueprint["pain"], [blueprint["target_user"]]),
        decision("marketplace_researcher", marketplace_score, "needs_market_check", "已生成平台搜索词和 48 小时验证指标，仍需真实平台数据确认。", blueprint["market_validation"]["search_keywords"]),
        decision("packager", packager_score, "offer_packaged", f"可包装为：{blueprint['product']}", blueprint["deliverables"][:3]),
        decision("risk_guard", risk_score, risk_level, "先过合规闸门，再生成商品化输出。", []),
        decision("ops_builder", fulfillment_score, "fulfillment_planned", blueprint["fulfillment_plan"]["delivery_type"], blueprint["fulfillment_plan"]["tools"]),
        decision("strategy_council", council_score, council_verdict_label, council_reasoning, blueprint["validation_steps"][:2]),
        decision("pricing_strategist", pricing_score if risk_level == "allow" else min(pricing_score, 5), "pricing_ladder_ready", "入口/Core/Premium 三档价格已生成，并标注退款风险和毛利边界。", [blueprint["price_test"]]),
        decision("finance_checker", finance_score if risk_level == "allow" else min(finance_score, 5), "unit_economics_ready", blueprint["finance_check"]["go_note"], [f"交付约 {blueprint['finance_check']['estimated_delivery_minutes']} 分钟/单", f"毛利评分 {blueprint['finance_check']['gross_margin_score']}/5"]),
        decision("fulfillment_engineer", fulfillment_engineer_score if risk_level == "allow" else min(fulfillment_engineer_score, 5), "fulfillment_loop_ready", "首单后可沉淀固定链接、自动回复、FAQ 和版本更新记录。", blueprint["fulfillment_plan"].get("output_files", [])[:3]),
        decision("copywriter", copy_score if risk_level == "allow" else 1, "copy_ready" if risk_level == "allow" else "copy_blocked", "为闲鱼和小红书生成结果导向标题、详情页开场和异议回复。", blueprint["xianyu_titles"][:2]),
        decision("artifact_builder", artifact_score if risk_level == "allow" else 1, "kit_ready" if risk_level == "allow" else "kit_blocked", "可生成 offer、SOP、FAQ、prompt、交付消息和平台 listing。", blueprint["fulfillment_plan"]["output_files"]),
    ]


def weighted_score(decisions: list[AgentDecision], matches: list[str], risk_level: str, config: dict[str, Any] | None = None) -> int:
    config = config or {}
    weights = {
        "scout": 0.10,
        "demand_analyst": 0.16,
        "marketplace_researcher": 0.10,
        "packager": 0.13,
        "risk_guard": 0.15,
        "ops_builder": 0.09,
        "strategy_council": 0.07,
        "pricing_strategist": 0.04,
        "finance_checker": 0.05,
        "fulfillment_engineer": 0.05,
        "copywriter": 0.03,
        "artifact_builder": 0.03,
    }
    for agent_name, agent_config in config.get("agents", {}).items():
        if isinstance(agent_config, dict) and "weight" in agent_config:
            weights[agent_name] = float(agent_config["weight"])
    raw = sum(dec.score * weights.get(dec.agent, 0.1) for dec in decisions)
    if risk_level == "block":
        return min(4, round(raw))
    if risk_level == "review":
        return min(6, round(raw))
    if set(match.lower() for match in matches).issubset(GENERIC_KEYWORDS):
        return min(5, round(raw))
    return round(raw)


def status_for(score: int, risk_level: str, specificity: int) -> str:
    if risk_level == "block":
        return "blocked"
    if risk_level == "review":
        return "needs_redesign"
    if specificity < 2 and score < 6:
        return "filtered"
    if score >= 8:
        return "approved"
    if score >= 6:
        return "needs_research"
    return "candidate"


def council_verdict(status: str, risk_level: str) -> str:
    if risk_level == "block":
        return "KILL: 合规红线命中，禁止商品化。"
    if status == "approved":
        return "GO: 可生成执行包，并进入 48 小时验证。"
    if status == "needs_research":
        return "REVISE: 先补市场验证，再决定是否上架。"
    return "HOLD: 信号偏弱，只保留观察。"


def execution_score_for(decisions: list[AgentDecision], risk_level: str) -> dict[str, Any]:
    by_agent = {item.agent: item.score for item in decisions}
    risk_score = 10 - by_agent.get("risk_guard", 1)
    priority = "P0" if risk_level == "allow" and min(by_agent.get("demand_analyst", 0), by_agent.get("packager", 0)) >= 7 else "P1"
    if risk_level != "allow":
        priority = "P2"
    return {
        "demand_score": by_agent.get("demand_analyst", 0),
        "packaging_score": by_agent.get("packager", 0),
        "fulfillment_score": by_agent.get("ops_builder", 0),
        "channel_fit_score": by_agent.get("marketplace_researcher", 0),
        "risk_score": risk_score,
        "finance_score": by_agent.get("finance_checker", 0),
        "execution_priority": priority,
    }


def blueprint_for(text: str, matches: list[str]) -> dict[str, Any]:
    lower = text.lower()
    if has_any(lower, ["notebooklm", "notebook lm"]) or ("pdf" in lower and has_any(lower, ["paper", "research", "论文", "文献", "资料"])):
        return specialized_blueprint(
            product="NotebookLM 资料整理/论文阅读工作流包：从 PDF 到摘要、问题清单和汇报提纲",
            target="学生、研究者、需要快速消化论文/行业报告/长资料的职场人",
            pain="用户知道 NotebookLM 能读资料，但不知道怎么导入 PDF、怎么提问、怎么把结果整理成综述提纲或汇报材料。",
            deliverables=["论文/报告速读 SOP", "NotebookLM 提问模板 30 条", "摘要/问题清单/汇报提纲案例", "5-10 分钟录屏脚本", "中文 PDF 与英文资料 FAQ"],
            keywords=["NotebookLM论文阅读", "NotebookLM文献综述", "AI PDF资料整理", "论文速读提示词"],
            xianyu=["NotebookLM论文阅读教程｜AI文献综述模板｜PDF资料整理提示词", "NotebookLM资料整理工作流｜30分钟读完论文/报告", "AI论文速读模板｜NotebookLM提示词+案例文件"],
            xhs=["我用 NotebookLM 30 分钟整理完一篇论文", "学生党真的该学会这个 AI 资料整理法", "从 PDF 到汇报提纲，我把 NotebookLM 流程整理好了"],
            specificity=5,
            fulfillment_type="PDF/飞书文档 + 录屏 + 提示词模板包",
            inputs=["用户自备 NotebookLM/Gemini 账号", "待阅读 PDF 或网页资料", "目标产出：摘要/综述/汇报提纲/问题清单"],
            outputs=["工作流文档", "提示词模板", "案例文件", "FAQ"],
            tools=["NotebookLM", "Gemini", "Feishu", "Quark Drive", "Xianyu auto reply"],
            price_test="入口版 29 元；完整模板包 49 元；定制资料整理/开题提纲 99 元起。",
            pricing={"entry_price": 29, "core_price": 49, "premium_price": 99, "upsell": "按用户资料做一版示范输出/提纲优化", "refund_risk": "低-中", "gross_margin_note": "交付以教程、模板和案例为主；不代登账号、不承诺论文质量结果，边际成本低。"},
        )
    if has_any(lower, ["brand appears", "competitor", "seo gaps", "ad patterns"]):
        return specialized_blueprint(
            product="AI 搜索品牌可见度体检报告：ChatGPT/Gemini/Perplexity 曝光与竞品对比",
            target="独立站卖家、创业公司、品牌主理人、营销顾问",
            pain="品牌主不知道自己的产品在 AI 搜索答案里有没有被提到，也不知道竞品为什么被推荐。",
            deliverables=["品牌 URL 体检表", "ChatGPT/Gemini/Perplexity 提问模板", "竞品出现位置截图清单", "SEO/内容补洞建议", "7 天内容修复行动表"],
            keywords=["AI搜索品牌体检", "ChatGPT品牌曝光", "独立站SEO诊断"],
            xianyu=["AI搜索品牌体检｜ChatGPT/Gemini里能不能搜到你", "独立站AI曝光诊断｜竞品对比+SEO内容建议", "品牌AI可见度报告｜AI搜索采样诊断"],
            xhs=["你的品牌在 ChatGPT 里可能根本不存在", "我帮一个独立站做了 AI 搜索体检，问题很明显", "以后 SEO 不只看百度谷歌，还要看 AI 怎么回答"],
            specificity=4,
            fulfillment_type="人工报告 + 模板包",
            inputs=["品牌 URL", "3 个竞品 URL", "目标市场/关键词"],
            outputs=["PDF 报告", "飞书表格", "截图文件夹"],
            tools=["Feishu", "Notion", "Quark Drive", "Xianyu auto reply"],
        )
    if has_any(lower, ["subscription costs", "ai subscription", "costs lately"]):
        return specialized_blueprint(
            product="AI 订阅降本方案：工具替代清单 + 使用场景分流表",
            target="同时订阅多个 AI 工具、想降本的职场人和自由职业者",
            pain="用户同时订阅多个 AI 工具但不知道哪些能替代、哪些该保留，月费越来越高。",
            deliverables=["AI 工具订阅盘点表", "按场景选择模型/工具的决策表", "官方免费层与替代工具清单", "取消订阅检查清单", "个人版和小团队版两套方案"],
            keywords=["AI订阅省钱", "ChatGPT Claude Cursor怎么选", "AI工具降本"],
            xianyu=["AI订阅省钱方案｜ChatGPT Claude Cursor怎么选", "AI工具降本清单｜每月少花冤枉会员费", "AI会员取舍指南｜官方替代工具对比"],
            xhs=["别再同时乱买一堆 AI 会员了", "我把常见 AI 订阅按场景重新分了一遍", "ChatGPT、Claude、Cursor 到底该留哪个"],
            specificity=4,
            fulfillment_type="模板包 + 可选咨询",
            inputs=["当前订阅工具", "每月预算", "主要使用场景"],
            outputs=["订阅盘点表", "工具取舍建议", "替代清单"],
            tools=["Feishu", "Notion", "Xianyu auto reply"],
        )
    if "gmail" in lower or ("email" in lower and has_any(lower, ["follow ups", "follow-ups", "follow up", "follow-up"])):
        return specialized_blueprint(
            product="Gmail 客户跟进自动化模板：提醒、标签、话术、复盘表",
            target="销售、猎头、自由职业者、客户成功和项目经理",
            pain="销售和自由职业者容易漏跟进客户，邮件散在收件箱里，没有稳定提醒和话术。",
            deliverables=["Gmail 标签/过滤器配置 SOP", "客户跟进表格模板", "7/14/30 天跟进话术", "自动提醒配置教程", "客户状态看板模板"],
            keywords=["Gmail客户跟进", "销售邮件提醒", "自由职业者客户管理"],
            xianyu=["Gmail客户跟进模板｜销售邮件提醒自动化", "客户不漏跟进SOP｜Gmail标签+表格模板", "自由职业者客户管理模板｜邮件跟进话术包"],
            xhs=["客户没回不是结束，是你忘了跟进", "我用 Gmail 搭了一个客户跟进系统", "自由职业者一定要有自己的跟进模板"],
            specificity=4,
            fulfillment_type="模板包 + 配置教程",
            inputs=["邮箱使用场景", "客户跟进周期", "业务类型"],
            outputs=["Gmail 配置 SOP", "跟进表格", "话术包"],
            tools=["Gmail", "Google Sheets", "Feishu", "Xianyu auto reply"],
        )
    if has_any(lower, ["chatgpt chats", "deleting old", "chat history"]):
        return specialized_blueprint(
            product="ChatGPT 历史记录整理与隐私清理 SOP",
            target="重度使用 ChatGPT、担心隐私和历史记录管理的用户",
            pain="重度用户积累大量 ChatGPT 对话，不知道如何备份、清理、分类，也担心敏感信息残留。",
            deliverables=["历史记录导出/清理步骤", "敏感信息检查清单", "对话分类命名规则", "个人知识库迁移模板", "隐私设置截图教程"],
            keywords=["ChatGPT历史记录整理", "AI聊天记录清理", "ChatGPT隐私检查"],
            xianyu=["ChatGPT历史记录整理｜隐私清理备份教程", "ChatGPT对话太乱怎么办｜分类归档SOP", "AI聊天记录清理模板｜敏感信息检查清单"],
            xhs=["你的 ChatGPT 历史记录可能该清理了", "我终于把几百条 AI 对话整理清楚了", "ChatGPT 重度用户必做的隐私检查"],
            specificity=4,
            fulfillment_type="自助教程 + 模板包",
            inputs=["用户自己本地操作", "不提供账号密码", "不上传聊天记录"],
            outputs=["自助 SOP", "隐私检查清单", "归档模板"],
            tools=["Feishu", "Notion", "Xianyu auto reply"],
        )
    if has_any(lower, ["ai agents", "side project", "what actually broke"]):
        return specialized_blueprint(
            product="AI Agent 做 MVP 避坑包：任务拆解、验收清单、失败案例",
            target="想用 AI agents 做产品原型的独立开发者和创业者",
            pain="独立开发者想让 AI agent 写产品，但经常卡在需求拆解、上下文管理、测试和验收。",
            deliverables=["MVP 需求拆解模板", "多 agent 分工提示词", "代码验收 checklist", "常见失败案例库", "一周原型冲刺流程"],
            keywords=["AI Agent做产品", "MVP任务拆解", "AI写代码验收"],
            xianyu=["AI Agent做产品避坑包｜MVP任务拆解模板", "Cursor/Claude多Agent开发SOP｜独立开发者可用", "AI写代码验收清单｜从想法到原型流程"],
            xhs=["别再让 AI agent 乱写你的项目了", "我用多 Agent 做 MVP，真正卡住的是这些地方", "独立开发者需要一套 AI 验收清单"],
            specificity=4,
            fulfillment_type="模板包 + 案例库",
            inputs=["产品想法", "目标功能", "技术栈"],
            outputs=["任务拆解", "验收清单", "冲刺流程"],
            tools=["Cursor", "Claude", "GitHub", "Feishu"],
        )
    keyword = matches[0] if matches else "AI"
    scenario = scenario_for(lower, keyword)
    return specialized_blueprint(
        product=f"{scenario}：从 0 到可复用结果的中文 SOP + 模板包",
        target=target_for(lower),
        pain=f"{target_for(lower)}知道工具存在，但不知道怎么配置、怎么提问、怎么得到稳定结果。",
        deliverables=["10 分钟录屏教程", "图文 SOP 文档", "可复制提示词/模板", "3 个真实案例", "常见问题 FAQ"],
        keywords=[f"{keyword}中文教程", f"{scenario}模板", f"{keyword}工作流"],
        xianyu=[f"{keyword}中文教程｜{scenario}｜AI工作流模板", f"{scenario}现成包｜AI工具配置教程｜小白可用", f"{keyword}提示词模板包｜资料整理/效率提升教程"],
        xhs=[f"我用 {keyword} 把这件事省了一半时间", f"{scenario}，这个 AI 工作流真的能落地", "别只收藏 AI 工具了，直接照这个模板跑"],
        specificity=2 if keyword.lower() not in GENERIC_KEYWORDS else 1,
        fulfillment_type="模板包 + 自助教程",
        inputs=["使用场景", "目标结果", "工具账号由用户自备"],
        outputs=["SOP 文档", "模板包", "FAQ"],
        tools=["Feishu", "Notion", "Quark Drive"],
    )


def specialized_blueprint(product: str, target: str, pain: str, deliverables: list[str], keywords: list[str], xianyu: list[str], xhs: list[str], specificity: int, fulfillment_type: str, inputs: list[str], outputs: list[str], tools: list[str], price_test: str | None = None, pricing: dict[str, Any] | None = None) -> dict[str, Any]:
    pricing = pricing or {"entry_price": 39, "core_price": 199, "premium_price": 599, "upsell": "7 天更新/配置陪跑", "refund_risk": "中", "gross_margin_note": "主要成本是首次制作与人工诊断时间；模板复用后边际成本低。"}
    return {
        "product": product,
        "target_user": target,
        "pain": pain,
        "deliverables": deliverables,
        "xianyu_titles": xianyu,
        "xiaohongshu_titles": xhs,
        "price_test": price_test or "入口版 39 元；报告/配置版 199 元；陪跑或定制版 599 元起。",
        "validation_steps": ["闲鱼上架 3 个标题版本，观察 48 小时曝光、想要、咨询。", "小红书发 2 篇场景笔记：问题前后对比 + 模板截图。", "把前 10 个咨询问题写进 FAQ，再更新详情页。", "出现第 5 单后，改成固定链接 + 自动回复交付。"],
        "automation_stack": ["交付物放飞书文档/Notion/网盘固定链接。", "闲鱼自动回复发送购买说明和售后 FAQ。", "用表格记录咨询关键词、成交原因、退款原因。", "每周把高频问题补进模板包，形成版本更新。"],
        "market_validation": {"search_keywords": keywords, "platforms": ["xianyu", "xiaohongshu"], "validation_goal": "48 小时内获得 3 个咨询或 10 个收藏。", "kill_criteria": "48 小时曝光低于 100 且无咨询，则换标题/人群；第二轮仍无咨询则 kill。", "evidence_needed": ["竞品截图", "用户评论痛点", "搜索结果数量"], "validation_criteria": VALIDATION_CRITERIA, "daily_training_loop": DAILY_TRAINING_LOOP},
        "pricing": pricing,
        "finance_check": {
            "estimated_build_hours": 3 if specificity >= 4 else 1.5,
            "estimated_delivery_minutes": 20 if fulfillment_type.startswith("模板") or "自助" in fulfillment_type else 45,
            "gross_margin_score": 5 if pricing["core_price"] >= 99 else 4,
            "refund_burden": pricing["refund_risk"],
            "go_note": "模板/链接型交付占比高，首版完成后边际成本低；适合先做 48 小时小额测试。",
        },
        "channel_copy": {"xianyu_description": f"适合{target}。交付 {', '.join(deliverables[:3])}，帮你从问题直接走到可复用结果。", "opening_message": "你是想自助照着做，还是想让我帮你做一版诊断/配置？发我你的场景，我先判断适不适合。", "objection_replies": {"太贵了": "入口版是自助模板，报告/配置版会给到截图、建议和可执行清单。", "多久交付": "模板版自动发，报告/配置版一般 24 小时内交付。", "能保证效果吗": "不做结果保证，只交付诊断、模板和可执行步骤。"}},
        "fulfillment_plan": {"delivery_type": fulfillment_type, "inputs_required": inputs, "output_files": outputs, "sla": "模板版自动交付；定制版 24 小时内交付。", "automation_level": "semi_auto", "tools": tools, "auto_reply_flow": ["询问场景与版本", "发送购买/交付边界说明", "付款后发送固定链接与 FAQ", "收集问题进入版本日志"]},
        "next_tasks": {"today": ["制作 1 份样例交付物", "写 3 版闲鱼详情页", "上架 3 个标题测试"], "48h": ["记录曝光/想要/咨询", "整理前 10 个用户问题", "决定继续、换标题或放弃"], "after_first_order": ["沉淀交付模板", "生成 FAQ", "设置自动回复"]},
        "specificity": specificity,
    }


def target_for(lower: str) -> str:
    if has_any(lower, ["student", "research", "paper", "pdf", "notebooklm"]):
        return "学生、研究者、需要快速消化资料的职场人"
    if has_any(lower, ["video", "image", "creator", "canva"]):
        return "内容创作者、小红书/短视频运营、个体商家"
    if has_any(lower, ["cursor", "code", "developer"]):
        return "编程新手、独立开发者、需要搭建 MVP 的创业者"
    return "想省时间尝鲜 AI 工具的普通用户"


def scenario_for(lower: str, keyword: str) -> str:
    if has_any(lower, ["notebooklm", "research", "pdf", "paper"]):
        return "论文/报告/资料快速整理工作流"
    if "cursor" in lower:
        return "Cursor 从想法到小工具的实战工作流"
    if "video" in lower:
        return "短视频脚本到成片的 AI 工作流"
    if "image" in lower or "canva" in lower:
        return "小红书封面/商品图生成工作流"
    if "automation" in lower or "workflow" in lower:
        return "重复办公任务自动化工作流"
    return f"{keyword} 上手到实际产出的工作流"
