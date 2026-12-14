from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class Signal:
    id: str
    source: str
    title: str
    url: str
    summary: str
    published: str = ""
    canonical_url: str = ""
    trust_notes: list[str] = field(default_factory=list)
    resonance_sources: list[str] = field(default_factory=list)


@dataclass
class AgentDecision:
    agent: str
    score: int
    verdict: str
    reasoning: str
    evidence: list[str] = field(default_factory=list)


@dataclass
class RiskReview:
    level: str
    tags: list[str]
    notes: list[str]
    blocked_terms: list[str] = field(default_factory=list)


@dataclass
class Opportunity:
    id: str
    title: str
    source: str
    url: str
    summary: str
    matched_keywords: list[str]
    score: int
    status: str
    council_verdict: str
    agent_decisions: list[AgentDecision]
    target_user: str
    pain: str
    product: str
    deliverables: list[str]
    xianyu_titles: list[str]
    xiaohongshu_titles: list[str]
    price_test: str
    validation_steps: list[str]
    automation_stack: list[str]
    risk_notes: list[str]
    risk_review: RiskReview
    market_validation: dict[str, Any]
    pricing: dict[str, Any]
    finance_check: dict[str, Any]
    channel_copy: dict[str, Any]
    fulfillment_plan: dict[str, Any]
    next_tasks: dict[str, list[str]]
    execution_score: dict[str, Any]
    project_dir: str = ""
    team_review: dict[str, Any] = field(default_factory=dict)
    quality_report: dict[str, Any] = field(default_factory=dict)
    validation_summary: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class RunMetadata:
    run_id: str
    generated_at: str
    config_path: str
    config_hash: str
    raw_signal_count: int
    deduped_signal_count: int
    opportunity_count: int
    blocked_count: int
    source_stats: dict[str, Any]
    errors: list[str]
    agent_mode: str = "deterministic_multi_agent_team"
    model_provider: str = ""
    model_name: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ValidationRecord:
    opportunity_id: str
    recorded_at: str
    channel: str
    impressions: int = 0
    saves: int = 0
    inquiries: int = 0
    orders: int = 0
    refunds: int = 0
    revenue: float = 0
    notes: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
