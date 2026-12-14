from __future__ import annotations

from dataclasses import dataclass

from infogap.models import AgentDecision, Signal


@dataclass
class AgentContext:
    signal: Signal
    matches: list[str]
    text: str


def decision(agent: str, score: int, verdict: str, reasoning: str, evidence: list[str] | None = None) -> AgentDecision:
    return AgentDecision(agent=agent, score=max(1, min(10, score)), verdict=verdict, reasoning=reasoning, evidence=evidence or [])


def has_any(text: str, words: list[str]) -> bool:
    return any(word in text for word in words)

