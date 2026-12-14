from __future__ import annotations

import re

from infogap.models import RiskReview


RISK_TERMS = {
    "account_resale": [
        "credential",
        "shared account",
        "account credentials",
        "account password",
        "bulk account",
        "resell account",
        "成品号",
        "共享号",
        "车位",
        "账号密码",
        "教育邮箱",
        "批量号",
    ],
    "payment_bypass": [
        "bypass",
        "crack",
        "free trial",
        "unlimited",
        "低价会员",
        "代开",
        "代领",
        "白嫖",
        "薅羊毛",
        "无限额度",
        "破解",
        "绕过",
        "解锁",
    ],
    "credential_collection": ["password", "api key", "cookie", "session token", "请提供账号密码", "收密码", "接码"],
    "official_impersonation": ["official authorized", "官方授权", "官方内部", "官方渠道"],
    "fake_guarantee": ["guaranteed", "保证推荐", "保证收录", "永久有效", "稳定收益", "稳赚"],
}

HARD_BLOCK_TAGS = {"account_resale", "payment_bypass", "credential_collection", "official_impersonation"}


def review_risk(text: str, product: str = "") -> RiskReview:
    combined = f"{text} {product}".lower()
    tags: list[str] = []
    blocked_terms: list[str] = []
    for tag, terms in RISK_TERMS.items():
        matched = [term for term in terms if term_matches(combined, term.lower()) and not is_negated_safe_boundary(combined, term.lower())]
        if matched:
            tags.append(tag)
            blocked_terms.extend(matched)
    if any(tag in HARD_BLOCK_TAGS for tag in tags):
        return RiskReview(
            level="block",
            tags=tags,
            blocked_terms=blocked_terms,
            notes=[
                "命中账号转卖、绕过付费、凭证收集或冒充官方授权红线，禁止生成上架文案。",
                "可重新设计为官方公开方案对比、自助教程、模板或配置咨询。",
            ],
        )
    if tags:
        return RiskReview(
            level="review",
            tags=tags,
            blocked_terms=blocked_terms,
            notes=[
                "命中风险表达，需要人工复核后再发布。",
                "避免结果保证、官方暗示、收益承诺和不可验证承诺。",
            ],
        )
    return RiskReview(
        level="allow",
        tags=[],
        blocked_terms=[],
        notes=["优先卖模板、教程、诊断报告或配置服务；不承诺官方权益、排名结果或稳定收益。"],
    )


def compliance_boundary(product: str) -> str:
    lowered = product.lower()
    if "订阅" in product or "subscription" in lowered:
        return "只推荐官方免费层、公开定价、合法替代工具和官方学生/团队计划；不提供共享账号、代开、绕区或规避付款方案。"
    if "隐私" in product or "历史记录" in product:
        return "只提供自助教程和屏幕共享指导；不收密码、不接收完整聊天导出、不处理客户机密/医疗/财务/法律数据。"
    if "品牌可见度" in product or "搜索品牌" in product:
        return "AI 输出会波动，本服务只做采样诊断和内容改进建议，不保证排名、收录或推荐。"
    return "交付以公开资料、模板和配置指导为边界；不收集账号密码、API key、cookie 或 session token。"


def is_negated_safe_boundary(text: str, term: str) -> bool:
    safe_phrases = [
        f"不{term}",
        f"不提供{term}",
        f"不收{term}",
        f"不收集{term}",
        f"不接收{term}",
        f"不需要{term}",
        "不收密码",
        "不提供账号密码",
        "不收集账号密码",
        "不接触数据",
        "no account",
        "no accounts",
        "no subscription",
        "no credentials",
        "without account",
        "without credentials",
    ]
    return any(phrase in text for phrase in safe_phrases)


def term_matches(text: str, term: str) -> bool:
    if term.isascii() and re.fullmatch(r"[a-z0-9 _-]+", term):
        pattern = r"(?<![a-z0-9])" + re.escape(term).replace(r"\ ", r"\s+") + r"(?![a-z0-9])"
        return re.search(pattern, text) is not None
    return term in text
