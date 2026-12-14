from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
import socket
from dataclasses import dataclass
from typing import Any, Callable

from infogap.models import Signal


AGENT_ORDER = [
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

AGENT_OUTPUT_HINTS = {
    "scout": "Judge signal freshness, timing window, novelty, and evidence quality.",
    "demand_analyst": "Identify target user, urgent pain, buying trigger, and demand strength.",
    "marketplace_researcher": "Produce marketplace search keywords, validation goal, evidence needed, and kill criteria.",
    "packager": "Turn the pain into a sellable product, deliverables, and concrete offer titles.",
    "risk_guard": "Assess compliance risk. Block account resale, payment bypass, credential collection, impersonation, and fake guarantees.",
    "ops_builder": "Design the smallest reliable fulfillment flow, inputs, outputs, tools, SLA, and automation level.",
    "strategy_council": "Synthesize prior agent outputs into Go, Revise, Hold, or Kill with dissent.",
    "pricing_strategist": "Create entry/core/premium pricing, upsell, refund risk, and margin notes.",
    "finance_checker": "Estimate production time, gross margin, refund burden, and whether the offer is worth running.",
    "fulfillment_engineer": "Turn fulfillment into a fixed link, FAQ, auto-reply flow, checklist, and version update loop.",
    "copywriter": "Write platform titles, listing description, opening message, and objection replies within risk boundaries.",
    "artifact_builder": "Define project-kit files, next tasks, and final readiness gate.",
}


@dataclass
class LLMRuntimeConfig:
    enabled: bool
    provider: str
    model: str
    base_url: str
    api_key_env: str
    temperature: float = 0.2
    timeout_seconds: int = 60
    fallback_to_deterministic: bool = False

    @property
    def api_key(self) -> str:
        return os.environ.get(self.api_key_env, "")


class LLMRuntimeError(RuntimeError):
    pass


def load_llm_runtime(config: dict[str, Any] | None) -> LLMRuntimeConfig:
    config = config or {}
    ai_agents = config.get("ai_agents", {})
    model_config = config.get("model", {})
    enabled = bool(ai_agents.get("enabled", False))
    provider = str(model_config.get("provider", "openai_compatible"))
    return LLMRuntimeConfig(
        enabled=enabled,
        provider=provider,
        model=str(model_config.get("name", "gpt-4.1-mini")),
        base_url=str(model_config.get("base_url", "https://api.openai.com/v1")),
        api_key_env=str(model_config.get("api_key_env", "OPENAI_API_KEY")),
        temperature=float(model_config.get("temperature", 0.2)),
        timeout_seconds=int(model_config.get("timeout_seconds", 60)),
        fallback_to_deterministic=bool(ai_agents.get("fallback_to_deterministic", False)),
    )


def run_llm_agent_pipeline(
    signal: Signal,
    matches: list[str],
    deterministic_state: dict[str, Any],
    config: LLMRuntimeConfig,
    progress: Callable[[str, dict[str, Any]], None] | None = None,
) -> dict[str, Any]:
    if not config.enabled:
        return deterministic_state
    if config.provider != "openai_compatible":
        raise LLMRuntimeError(f"Unsupported model provider: {config.provider}")
    if not config.api_key:
        raise LLMRuntimeError(f"Missing API key env var: {config.api_key_env}")

    state = json.loads(json.dumps(deterministic_state, ensure_ascii=False))
    state["agent_mode"] = "llm_multi_agent"
    state["model"] = {"provider": config.provider, "name": config.model}
    state["agent_decisions"] = []

    for index, agent in enumerate(AGENT_ORDER, 1):
        start_percent = 25 + int(((index - 1) / len(AGENT_ORDER)) * 42)
        done_percent = 25 + int((index / len(AGENT_ORDER)) * 42)
        if progress:
            progress(
                "llm_agent_start",
                {
                    "agent": agent,
                    "model": config.model,
                    "percent": start_percent,
                    "title": signal.title[:120],
                    "message": f"AI agent `{agent}` 正在分析：{signal.title[:80]}",
                },
            )
        payload = call_agent(agent, signal, matches, state, config)
        state = merge_agent_payload(agent, state, payload)
        if progress:
            progress(
                "llm_agent_done",
                {
                    "agent": agent,
                    "score": state["agent_decisions"][-1]["score"],
                    "verdict": state["agent_decisions"][-1]["verdict"],
                    "percent": done_percent,
                    "message": f"AI agent `{agent}` 完成：{state['agent_decisions'][-1]['verdict']}",
                },
            )
    return state


def call_agent(
    agent: str,
    signal: Signal,
    matches: list[str],
    state: dict[str, Any],
    config: LLMRuntimeConfig,
) -> dict[str, Any]:
    messages = [
        {
            "role": "system",
            "content": (
                "You are one deterministic stage in InfoGap OS, a market-opportunity analysis pipeline. "
                "Return only valid JSON. Do not include markdown. Do not invent platform proof; mark unverified evidence as validation_needed. "
                "Keep sales output inside legal, low-risk boundaries: no account resale, payment bypass, credential collection, official impersonation, or guaranteed outcomes."
            ),
        },
        {
            "role": "user",
            "content": json.dumps(
                {
                    "agent": agent,
                    "agent_goal": AGENT_OUTPUT_HINTS[agent],
                    "required_json_shape": {
                        "score": "integer 1-10",
                        "verdict": "short snake_case label",
                        "reasoning": "concise Chinese explanation",
                        "evidence": ["short evidence strings"],
                        "updates": "object with any opportunity fields this agent can improve",
                    },
                    "signal": {
                        "source": signal.source,
                        "title": signal.title,
                        "summary": signal.summary,
                        "url": signal.url,
                        "published": signal.published,
                    },
                    "matched_keywords": matches,
                    "current_state": state,
                },
                ensure_ascii=False,
            ),
        },
    ]
    data = {
        "model": config.model,
        "messages": messages,
        "temperature": config.temperature,
        "response_format": {"type": "json_object"},
    }
    response = post_json(
        f"{config.base_url.rstrip('/')}/chat/completions",
        data,
        {"Authorization": f"Bearer {config.api_key}", "Content-Type": "application/json"},
        config.timeout_seconds,
    )
    try:
        content = response["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise LLMRuntimeError(f"Malformed model response for {agent}") from exc
    try:
        payload = json.loads(content)
    except json.JSONDecodeError as exc:
        raise LLMRuntimeError(f"Model returned non-JSON for {agent}: {content[:160]}") from exc
    return payload if isinstance(payload, dict) else {}


def post_json(url: str, data: dict[str, Any], headers: dict[str, str], timeout_seconds: int) -> dict[str, Any]:
    request = urllib.request.Request(
        url,
        data=json.dumps(data, ensure_ascii=False).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout_seconds) as response:
            try:
                return json.loads(response.read().decode("utf-8"))
            except json.JSONDecodeError as exc:
                raise LLMRuntimeError("Model API returned invalid JSON") from exc
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise LLMRuntimeError(f"Model API error {exc.code}: {body[:500]}") from exc
    except urllib.error.URLError as exc:
        raise LLMRuntimeError(f"Model API connection failed: {exc}") from exc
    except TimeoutError as exc:
        raise LLMRuntimeError("Model API timed out") from exc
    except socket.timeout as exc:
        raise LLMRuntimeError("Model API timed out") from exc


def merge_agent_payload(agent: str, state: dict[str, Any], payload: dict[str, Any]) -> dict[str, Any]:
    updates = payload.get("updates", {})
    if isinstance(updates, dict):
        deep_merge(state, sanitize_updates(updates))
    evidence = payload.get("evidence", [])
    if isinstance(evidence, str):
        evidence = [evidence]
    if not isinstance(evidence, list):
        evidence = []
    state.setdefault("agent_decisions", []).append(
        {
            "agent": agent,
            "score": coerce_score(payload.get("score", 5)),
            "verdict": str(payload.get("verdict", f"{agent}_done"))[:80],
            "reasoning": str(payload.get("reasoning", ""))[:800],
            "evidence": [str(item)[:240] for item in evidence if item],
        }
    )
    return state


def sanitize_updates(updates: dict[str, Any]) -> dict[str, Any]:
    blocked = {"id", "source", "url", "risk_review", "agent_decisions", "score", "status"}
    return {key: value for key, value in updates.items() if key not in blocked}


def deep_merge(target: dict[str, Any], updates: dict[str, Any]) -> None:
    for key, value in updates.items():
        if isinstance(value, dict) and isinstance(target.get(key), dict):
            deep_merge(target[key], value)
        elif value not in (None, "", [], {}):
            target[key] = value


def coerce_score(value: Any) -> int:
    try:
        score = int(round(float(value)))
    except (TypeError, ValueError):
        score = 5
    return max(1, min(10, score))
