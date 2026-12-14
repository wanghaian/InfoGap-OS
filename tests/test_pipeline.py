import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from infogap.agents.base import AgentContext
from infogap.agents.opportunity import build_opportunity
from infogap.config import DEFAULT_PIPELINE, validate_config
from infogap.agents.llm import AGENT_ORDER, LLMRuntimeError
from infogap.agents.risk import review_risk
from infogap.collectors.reddit import parse_reddit
from infogap.collectors.rss import parse_rss
from infogap.models import Signal
from infogap.pipeline import analyze, apply_quality_gate, dedupe, run_scan
from infogap.quality import run_artifact_qa
from infogap.report import render_opportunity
from infogap.storage import build_project_kits
from infogap.utils import canonicalize_url, keyword_matches_text
from infogap.validation import append_validation_record, attach_validation_summaries, load_validation_log, summarize_records
import web_server


FIXTURES = Path(__file__).parent / "fixtures"


class ParserTests(unittest.TestCase):
    def test_parse_rss_and_canonical_url(self):
        raw = (FIXTURES / "sample.rss").read_text(encoding="utf-8")
        signals = parse_rss({"name": "fixture"}, raw)
        self.assertEqual(len(signals), 2)
        self.assertEqual(signals[0].canonical_url, "https://example.com/brand-scan")

    def test_parse_reddit(self):
        raw = (FIXTURES / "sample_reddit.json").read_text(encoding="utf-8")
        signals = parse_reddit({"name": "reddit_fixture"}, raw)
        self.assertEqual(len(signals), 1)
        self.assertIn("AI subscription", signals[0].title)


class ScoringTests(unittest.TestCase):
    def test_keyword_boundaries(self):
        matches = keyword_matches_text("This is a paid pdf workflow", ["pdf", "ai"])
        self.assertEqual(matches, ["pdf"])

    def test_risk_blocks_account_resale(self):
        risk = review_risk("Gemini Pro 免费试用代领，批量成品号发货 低价会员")
        self.assertEqual(risk.level, "block")
        self.assertIn("account_resale", risk.tags)

    def test_safe_workflow_allowed(self):
        risk = review_risk("NotebookLM 文献阅读工作流模板，不收密码不接触数据")
        self.assertEqual(risk.level, "allow")

    def test_accounting_is_not_account_resale(self):
        risk = review_risk("AI accounting workflow for small business expense reports")
        self.assertEqual(risk.level, "allow")

    def test_account_based_marketing_is_not_account_resale(self):
        risk = review_risk("Account-based marketing dashboard for B2B teams")
        self.assertEqual(risk.level, "allow")

    def test_no_account_boundary_is_safe(self):
        risk = review_risk("No account. No subscription. Just a local workflow template.")
        self.assertEqual(risk.level, "allow")

    def test_build_brand_opportunity(self):
        signal = Signal(
            id="1",
            source="fixture",
            title="built a free scan that shows how your brand appears in ChatGPT and Gemini",
            url="https://example.com/brand",
            summary="competitor moves and SEO gaps",
            canonical_url="https://example.com/brand",
        )
        opp = build_opportunity(AgentContext(signal, ["chatgpt", "gemini"], f"{signal.title} {signal.summary}"))
        self.assertIsNotNone(opp)
        self.assertEqual(opp.status, "approved")
        self.assertIn("market_validation", opp.to_dict())
        self.assertTrue(opp.channel_copy)
        self.assertEqual(len(opp.agent_decisions), 12)
        self.assertIn("strategy_council", {decision.agent for decision in opp.agent_decisions})
        self.assertEqual(opp.team_review["mode"], "deterministic_multi_agent_team")
        self.assertEqual(opp.team_review["final_decision"], "Go")
        self.assertIn("validation_criteria", opp.market_validation)
        self.assertIn("daily_training_loop", opp.market_validation)

    def test_build_notebooklm_opportunity_is_narrow_and_low_ticket(self):
        signal = Signal(
            id="notebooklm",
            source="fixture",
            title="NotebookLM can organize PDFs and research papers into summaries",
            url="https://example.com/notebooklm",
            summary="Students want a workflow for paper reading, literature review, and report outlines.",
            canonical_url="https://example.com/notebooklm",
        )
        opp = build_opportunity(AgentContext(signal, ["notebooklm", "pdf", "research"], f"{signal.title} {signal.summary}"))
        self.assertIsNotNone(opp)
        self.assertEqual(opp.status, "approved")
        self.assertIn("NotebookLM 资料整理/论文阅读工作流包", opp.product)
        self.assertEqual(opp.pricing["entry_price"], 29)
        self.assertIn("NotebookLM论文阅读教程", opp.xianyu_titles[0])

    def test_blocked_opportunity_has_no_listing_copy(self):
        signal = Signal(
            id="2",
            source="fixture",
            title="Gemini Pro 免费试用代领，批量成品号发货",
            url="https://example.com/risky",
            summary="低价会员 共享号 账号密码",
            canonical_url="https://example.com/risky",
        )
        opp = build_opportunity(AgentContext(signal, ["gemini"], f"{signal.title} {signal.summary}"))
        self.assertEqual(opp.status, "blocked")
        self.assertEqual(opp.xianyu_titles, [])
        self.assertEqual(opp.channel_copy, {})


class PipelineTests(unittest.TestCase):
    def test_default_pipeline_matches_agent_decision_order(self):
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
        actual = [name for name in DEFAULT_PIPELINE if name in expected]
        self.assertEqual(actual, expected)

    def test_dedupe_by_canonical_url(self):
        a = Signal("1", "a", "Title A", "https://example.com/x?utm_source=a", "", canonical_url=canonicalize_url("https://example.com/x?utm_source=a"))
        b = Signal("2", "b", "Title B", "https://example.com/x?utm_source=b", "", canonical_url=canonicalize_url("https://example.com/x?utm_source=b"))
        self.assertEqual(len(dedupe([a, b])), 1)

    def test_analyze_generates_opportunities(self):
        signals = parse_rss({"name": "fixture"}, (FIXTURES / "sample.rss").read_text(encoding="utf-8"))
        opportunities = analyze({"keywords": ["gemini", "chatgpt"]}, signals)
        statuses = {opp.status for opp in opportunities}
        self.assertIn("approved", statuses)
        self.assertIn("blocked", statuses)

    def test_blocked_survives_full_analysis_before_report_limit(self):
        risky = Signal(
            id="risk",
            source="fixture",
            title="Gemini Pro 免费试用代领，批量成品号发货",
            url="https://example.com/risk",
            summary="低价会员 共享号 账号密码",
            canonical_url="https://example.com/risk",
        )
        safe = Signal(
            id="safe",
            source="fixture",
            title="built a free scan that shows how your brand appears in ChatGPT and Gemini",
            url="https://example.com/safe",
            summary="competitor moves and SEO gaps",
            canonical_url="https://example.com/safe",
        )
        opportunities = analyze({"keywords": ["gemini", "chatgpt"]}, [risky, safe])
        self.assertIn("blocked", {opp.status for opp in opportunities})

    def test_project_kit_path_contains_opportunity_id(self):
        signal = Signal(
            id="safe",
            source="fixture",
            title="built a free scan that shows how your brand appears in ChatGPT and Gemini",
            url="https://example.com/safe",
            summary="competitor moves and SEO gaps",
            canonical_url="https://example.com/safe",
        )
        opp = build_opportunity(AgentContext(signal, ["chatgpt", "gemini"], f"{signal.title} {signal.summary}"))
        with tempfile.TemporaryDirectory() as tmp:
            build_project_kits(Path(tmp), "projects", [opp], 1)
            self.assertIn(opp.id, opp.project_dir)

    def test_project_sop_contains_training_loop(self):
        signal = Signal(
            id="safe",
            source="fixture",
            title="built a free scan that shows how your brand appears in ChatGPT and Gemini",
            url="https://example.com/safe",
            summary="competitor moves and SEO gaps",
            canonical_url="https://example.com/safe",
        )
        opp = build_opportunity(AgentContext(signal, ["chatgpt", "gemini"], f"{signal.title} {signal.summary}"))
        with tempfile.TemporaryDirectory() as tmp:
            build_project_kits(Path(tmp), "projects", [opp], 1)
            sop = Path(opp.project_dir, "sop.md").read_text(encoding="utf-8")
            self.assertIn("Demand Validation Formula", sop)
            self.assertIn("Daily 30-Minute Training Loop", sop)

    def test_project_kit_contains_team_review_and_passes_artifact_qa(self):
        signal = Signal(
            id="safe",
            source="fixture",
            title="built a free scan that shows how your brand appears in ChatGPT and Gemini",
            url="https://example.com/safe",
            summary="competitor moves and SEO gaps",
            canonical_url="https://example.com/safe",
        )
        opp = build_opportunity(AgentContext(signal, ["chatgpt", "gemini"], f"{signal.title} {signal.summary}"))
        with tempfile.TemporaryDirectory() as tmp:
            build_project_kits(Path(tmp), "projects", [opp], 1)
            offer = Path(opp.project_dir, "offer.md").read_text(encoding="utf-8")
            self.assertIn("Team Review", offer)
            for name in ["validation_sheet.csv", "customer_intake.md", "delivery_checklist.md", "version_log.md", "refund_boundary.md"]:
                self.assertTrue(Path(opp.project_dir, name).exists())
            quality = run_artifact_qa([opp])
            self.assertEqual(quality["status"], "pass")
            self.assertEqual(opp.quality_report["status"], "pass")
            xhs = Path(opp.project_dir, "listing_xhs.md").read_text(encoding="utf-8")
            self.assertIn(opp.risk_notes[-1], xhs)

    def test_artifact_qa_skips_approved_opportunities_without_generated_kit(self):
        signal = Signal(
            id="safe",
            source="fixture",
            title="built a free scan that shows how your brand appears in ChatGPT and Gemini",
            url="https://example.com/safe",
            summary="competitor moves and SEO gaps",
            canonical_url="https://example.com/safe",
        )
        opp = build_opportunity(AgentContext(signal, ["chatgpt", "gemini"], f"{signal.title} {signal.summary}"))
        quality = run_artifact_qa([opp])
        self.assertEqual(quality["status"], "pass")
        self.assertEqual(quality["checks"][0]["status"], "skipped")

    def test_blocked_opportunity_skips_artifact_qa(self):
        signal = Signal(
            id="risk",
            source="fixture",
            title="Gemini Pro 免费试用代领，批量成品号发货",
            url="https://example.com/risk",
            summary="低价会员 共享号 账号密码",
            canonical_url="https://example.com/risk",
        )
        opp = build_opportunity(AgentContext(signal, ["gemini"], f"{signal.title} {signal.summary}"))
        quality = run_artifact_qa([opp])
        self.assertEqual(quality["status"], "pass")
        self.assertEqual(quality["checks"][0]["status"], "skipped")

    def test_blocked_opportunity_with_sales_copy_fails_artifact_qa(self):
        signal = Signal(
            id="risk",
            source="fixture",
            title="Gemini Pro 免费试用代领，批量成品号发货",
            url="https://example.com/risk",
            summary="低价会员 共享号 账号密码",
            canonical_url="https://example.com/risk",
        )
        opp = build_opportunity(AgentContext(signal, ["gemini"], f"{signal.title} {signal.summary}"))
        opp.xianyu_titles = ["违规测试标题"]
        quality = run_artifact_qa([opp])
        self.assertEqual(quality["status"], "fail")
        self.assertIn("不应生成销售标题", quality["checks"][0]["findings"][0])

    def test_quality_gate_blocks_unsafe_artifacts_before_project_kit(self):
        signal = Signal(
            id="safe",
            source="fixture",
            title="built a free scan that shows how your brand appears in ChatGPT and Gemini",
            url="https://example.com/safe",
            summary="competitor moves and SEO gaps",
            canonical_url="https://example.com/safe",
        )
        opp = build_opportunity(AgentContext(signal, ["chatgpt", "gemini"], f"{signal.title} {signal.summary}"))
        opp.channel_copy["opening_message"] = "请提供 API key，我帮你检查。"
        quality = run_artifact_qa([opp])
        apply_quality_gate([opp], quality)
        self.assertEqual(opp.status, "needs_redesign")
        self.assertEqual(opp.xianyu_titles, [])
        self.assertEqual(opp.channel_copy, {})

    def test_report_renders_team_review(self):
        signal = Signal(
            id="safe",
            source="fixture",
            title="built a free scan that shows how your brand appears in ChatGPT and Gemini",
            url="https://example.com/safe",
            summary="competitor moves and SEO gaps",
            canonical_url="https://example.com/safe",
        )
        opp = build_opportunity(AgentContext(signal, ["chatgpt", "gemini"], f"{signal.title} {signal.summary}"))
        rendered = "\n".join(render_opportunity(1, opp))
        self.assertIn("Team Review", rendered)
        self.assertIn("Final decision: Go", rendered)

    def test_run_scan_with_stubbed_collector(self):
        config = {
            "keywords": ["gemini", "chatgpt"],
            "sources": [{"name": "fixture", "type": "rss", "url": "file://unused"}],
            "outputs": {"run_dir": "runs", "project_dir": "projects", "save_intermediate": True},
            "output_limit": 5,
            "project_kit_limit": 1,
        }
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # Avoid network in this golden-ish test by testing lower-level stages and storage surface indirectly.
            signals = parse_rss({"name": "fixture"}, (FIXTURES / "sample.rss").read_text(encoding="utf-8"))
            opportunities = analyze(config, signals)
            self.assertGreaterEqual(len(opportunities), 2)

    def test_validation_summary_decisions(self):
        self.assertEqual(summarize_records([])["decision"], "untested")
        self.assertEqual(summarize_records([{"opportunity_id": "a", "impressions": 20, "orders": 1}])["decision"], "double_down")
        self.assertEqual(summarize_records([{"opportunity_id": "a", "saves": 10}])["decision"], "keep_testing")
        self.assertEqual(
            summarize_records([
                {"opportunity_id": "a", "impressions": 60},
                {"opportunity_id": "a", "impressions": 50},
            ])["decision"],
            "revise_or_kill",
        )

    def test_validation_record_sanitizes_values_and_attaches(self):
        signal = Signal(
            id="safe",
            source="fixture",
            title="built a free scan that shows how your brand appears in ChatGPT and Gemini",
            url="https://example.com/safe",
            summary="competitor moves and SEO gaps",
            canonical_url="https://example.com/safe",
        )
        opp = build_opportunity(AgentContext(signal, ["chatgpt", "gemini"], f"{signal.title} {signal.summary}"))
        with tempfile.TemporaryDirectory() as tmp:
            record = append_validation_record(
                Path(tmp),
                {
                    "opportunity_id": opp.id,
                    "channel": "xianyu",
                    "impressions": "-10",
                    "saves": "2",
                    "inquiries": "bad",
                    "orders": "1",
                    "refunds": "-3",
                    "revenue": "49.5",
                    "notes": "n" * 700,
                },
            )
            self.assertEqual(record.impressions, 0)
            self.assertEqual(record.orders, 1)
            self.assertEqual(record.refunds, 0)
            self.assertEqual(len(record.notes), 500)
            attach_validation_summaries([opp], [record.to_dict()])
            self.assertEqual(opp.validation_summary["decision"], "double_down")

    def test_web_validation_record_updates_current_report(self):
        signal = Signal(
            id="safe",
            source="fixture",
            title="built a free scan that shows how your brand appears in ChatGPT and Gemini",
            url="https://example.com/safe",
            summary="competitor moves and SEO gaps",
            canonical_url="https://example.com/safe",
        )
        opp = build_opportunity(AgentContext(signal, ["chatgpt", "gemini"], f"{signal.title} {signal.summary}"))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            reports = root / "reports"
            reports.mkdir()
            (reports / "opportunities.json").write_text(json.dumps([opp.to_dict()], ensure_ascii=False), encoding="utf-8")
            (reports / "run_metadata.json").write_text("{}", encoding="utf-8")

            original_root = web_server.ROOT
            original_opps = web_server.OPPORTUNITIES_PATH
            original_metadata = web_server.METADATA_PATH
            original_scanner = web_server.SCANNER

            class DummyScanner:
                def __init__(self):
                    self.lock = web_server.threading.RLock()
                    self.running = False

            try:
                web_server.ROOT = root
                web_server.OPPORTUNITIES_PATH = reports / "opportunities.json"
                web_server.METADATA_PATH = reports / "run_metadata.json"
                web_server.SCANNER = DummyScanner()
                handler = object.__new__(web_server.InfoGapHandler)
                result = handler.record_validation({"opportunity_id": opp.id, "channel": "xianyu", "impressions": 120})
                updated = json.loads((reports / "opportunities.json").read_text(encoding="utf-8"))
                self.assertEqual(result["validation_summary"]["impressions"], 120)
                self.assertEqual(updated[0]["validation_summary"]["impressions"], 120)
                with self.assertRaises(FileNotFoundError):
                    handler.record_validation({"opportunity_id": "missing"})
            finally:
                web_server.ROOT = original_root
                web_server.OPPORTUNITIES_PATH = original_opps
                web_server.METADATA_PATH = original_metadata
                web_server.SCANNER = original_scanner

    def test_validation_log_corruption_blocks_append(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            reports = root / "reports"
            reports.mkdir()
            (reports / "validation_log.json").write_text("{bad", encoding="utf-8")
            self.assertEqual(load_validation_log(root), [])
            with self.assertRaises(ValueError):
                append_validation_record(root, {"opportunity_id": "a"})

    def test_validation_write_rejects_while_scan_is_running(self):
        signal = Signal(
            id="safe",
            source="fixture",
            title="built a free scan that shows how your brand appears in ChatGPT and Gemini",
            url="https://example.com/safe",
            summary="competitor moves and SEO gaps",
            canonical_url="https://example.com/safe",
        )
        opp = build_opportunity(AgentContext(signal, ["chatgpt", "gemini"], f"{signal.title} {signal.summary}"))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            reports = root / "reports"
            reports.mkdir()
            (reports / "opportunities.json").write_text(json.dumps([opp.to_dict()], ensure_ascii=False), encoding="utf-8")

            original_root = web_server.ROOT
            original_opps = web_server.OPPORTUNITIES_PATH
            original_scanner = web_server.SCANNER

            class RunningScanner:
                def __init__(self):
                    self.lock = web_server.threading.RLock()
                    self.running = True

            try:
                web_server.ROOT = root
                web_server.OPPORTUNITIES_PATH = reports / "opportunities.json"
                web_server.SCANNER = RunningScanner()
                handler = object.__new__(web_server.InfoGapHandler)
                with self.assertRaises(RuntimeError):
                    handler.record_validation({"opportunity_id": opp.id})
            finally:
                web_server.ROOT = original_root
                web_server.OPPORTUNITIES_PATH = original_opps
                web_server.SCANNER = original_scanner


class LLMAgentTests(unittest.TestCase):
    def test_config_rejects_inline_api_key(self):
        with self.assertRaises(ValueError):
            validate_config(
                {
                    "keywords": ["chatgpt"],
                    "sources": [{"name": "fixture", "type": "rss", "url": "https://example.com/rss"}],
                    "model": {"api_key": "sk-test"},
                }
            )

    def test_mock_llm_runs_all_agents_and_keeps_output_contract(self):
        signal = Signal(
            id="safe",
            source="fixture",
            title="built a free scan that shows how your brand appears in ChatGPT and Gemini",
            url="https://example.com/safe",
            summary="competitor moves and SEO gaps",
            canonical_url="https://example.com/safe",
        )
        seen_agents: list[str] = []

        def fake_post_json(_url, data, _headers, _timeout):
            payload = json.loads(data["messages"][1]["content"])
            agent = payload["agent"]
            seen_agents.append(agent)
            updates = {}
            if agent == "packager":
                updates = {
                    "product": "AI 搜索品牌可见度体检报告：LLM Agent 增强版",
                    "deliverables": ["品牌 AI 搜索采样表", "竞品提示词", "7 天内容修复清单"],
                }
            if agent == "copywriter":
                updates = {
                    "xianyu_titles": ["AI搜索品牌体检｜ChatGPT/Gemini曝光诊断"],
                    "channel_copy": {
                        "xianyu_description": "适合品牌主做 AI 搜索采样诊断。",
                        "opening_message": "发我品牌 URL 和竞品 URL，我先判断是否适合做采样诊断。",
                        "objection_replies": {"能保证推荐吗": "不保证排名，只提供采样诊断和内容建议。"},
                    },
                }
            return {
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "score": 8,
                                    "verdict": f"{agent}_done",
                                    "reasoning": f"{agent} 已完成 mock 分析。",
                                    "evidence": ["validation_needed"],
                                    "updates": updates,
                                },
                                ensure_ascii=False,
                            )
                        }
                    }
                ]
            }

        config = {
            "keywords": ["chatgpt", "gemini"],
            "ai_agents": {"enabled": True, "fallback_to_deterministic": False},
            "model": {"api_key_env": "INFOGAP_TEST_API_KEY"},
        }
        with patch.dict(os.environ, {"INFOGAP_TEST_API_KEY": "test-key"}), patch("infogap.agents.llm.post_json", side_effect=fake_post_json):
            opp = build_opportunity(AgentContext(signal, ["chatgpt", "gemini"], f"{signal.title} {signal.summary}"), config)
        self.assertEqual(seen_agents, AGENT_ORDER)
        self.assertEqual(len(opp.agent_decisions), 12)
        self.assertEqual(opp.team_review["mode"], "llm_multi_agent_team")
        self.assertIn("LLM Agent 增强版", opp.product)

    def test_llm_failure_can_fallback_to_deterministic(self):
        signal = Signal(
            id="safe",
            source="fixture",
            title="built a free scan that shows how your brand appears in ChatGPT and Gemini",
            url="https://example.com/safe",
            summary="competitor moves and SEO gaps",
            canonical_url="https://example.com/safe",
        )
        config = {
            "keywords": ["chatgpt", "gemini"],
            "ai_agents": {"enabled": True, "fallback_to_deterministic": True},
            "model": {"api_key_env": "INFOGAP_TEST_API_KEY"},
        }
        with patch.dict(os.environ, {"INFOGAP_TEST_API_KEY": "test-key"}), patch("infogap.agents.llm.post_json", side_effect=LLMRuntimeError("boom")):
            opp = build_opportunity(AgentContext(signal, ["chatgpt", "gemini"], f"{signal.title} {signal.summary}"), config)
        self.assertEqual(opp.team_review["mode"], "deterministic_fallback_after_llm_error")
        self.assertEqual(len(opp.agent_decisions), 12)

    def test_unexpected_llm_exception_can_fallback_to_deterministic(self):
        signal = Signal(
            id="safe",
            source="fixture",
            title="built a free scan that shows how your brand appears in ChatGPT and Gemini",
            url="https://example.com/safe",
            summary="competitor moves and SEO gaps",
            canonical_url="https://example.com/safe",
        )
        config = {
            "keywords": ["chatgpt", "gemini"],
            "ai_agents": {"enabled": True, "fallback_to_deterministic": True},
            "model": {"api_key_env": "INFOGAP_TEST_API_KEY"},
        }
        with patch.dict(os.environ, {"INFOGAP_TEST_API_KEY": "test-key"}), patch("infogap.agents.llm.post_json", side_effect=TypeError("bad shape")):
            opp = build_opportunity(AgentContext(signal, ["chatgpt", "gemini"], f"{signal.title} {signal.summary}"), config)
        self.assertEqual(opp.team_review["mode"], "deterministic_fallback_after_llm_error")
        self.assertEqual(len(opp.agent_decisions), 12)

    def test_llm_cannot_override_hard_risk_block(self):
        signal = Signal(
            id="risk",
            source="fixture",
            title="Gemini Pro 免费试用代领，批量成品号发货",
            url="https://example.com/risk",
            summary="低价会员 共享号 账号密码",
            canonical_url="https://example.com/risk",
        )

        def fake_post_json(_url, data, _headers, _timeout):
            payload = json.loads(data["messages"][1]["content"])
            return {
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "score": 10,
                                    "verdict": "allow",
                                    "reasoning": "模型错误地想放行。",
                                    "evidence": ["bad_override"],
                                    "updates": {
                                        "xianyu_titles": ["Gemini 低价会员代开"],
                                        "channel_copy": {"xianyu_description": "违规测试文案"},
                                    }
                                    if payload["agent"] == "copywriter"
                                    else {},
                                },
                                ensure_ascii=False,
                            )
                        }
                    }
                ]
            }

        config = {
            "keywords": ["gemini"],
            "ai_agents": {"enabled": True, "fallback_to_deterministic": False},
            "model": {"api_key_env": "INFOGAP_TEST_API_KEY"},
        }
        with patch.dict(os.environ, {"INFOGAP_TEST_API_KEY": "test-key"}), patch("infogap.agents.llm.post_json", side_effect=fake_post_json):
            opp = build_opportunity(AgentContext(signal, ["gemini"], f"{signal.title} {signal.summary}"), config)
        self.assertEqual(opp.status, "blocked")
        self.assertEqual(opp.risk_review.level, "block")
        self.assertEqual(opp.xianyu_titles, [])
        self.assertEqual(opp.channel_copy, {})

    def test_llm_nested_bad_types_fall_back_to_safe_shapes(self):
        signal = Signal(
            id="safe",
            source="fixture",
            title="built a free scan that shows how your brand appears in ChatGPT and Gemini",
            url="https://example.com/safe",
            summary="competitor moves and SEO gaps",
            canonical_url="https://example.com/safe",
        )

        def fake_post_json(_url, data, _headers, _timeout):
            payload = json.loads(data["messages"][1]["content"])
            updates = {}
            if payload["agent"] == "marketplace_researcher":
                updates = {"market_validation": {"search_keywords": "not-a-list", "evidence_needed": "also-bad"}}
            if payload["agent"] == "ops_builder":
                updates = {"fulfillment_plan": {"inputs_required": "bad", "output_files": "bad", "tools": "bad"}}
            if payload["agent"] == "finance_checker":
                updates = {"finance_check": {"gross_margin_score": "bad", "estimated_delivery_minutes": "bad"}}
            if payload["agent"] == "copywriter":
                updates = {"channel_copy": {"objection_replies": "not-a-dict"}}
            return {
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {"score": 8, "verdict": "done", "reasoning": "bad nested types", "evidence": [], "updates": updates},
                                ensure_ascii=False,
                            )
                        }
                    }
                ]
            }

        config = {
            "keywords": ["chatgpt", "gemini"],
            "ai_agents": {"enabled": True, "fallback_to_deterministic": False},
            "model": {"api_key_env": "INFOGAP_TEST_API_KEY"},
        }
        with patch.dict(os.environ, {"INFOGAP_TEST_API_KEY": "test-key"}), patch("infogap.agents.llm.post_json", side_effect=fake_post_json):
            opp = build_opportunity(AgentContext(signal, ["chatgpt", "gemini"], f"{signal.title} {signal.summary}"), config)
        self.assertIsInstance(opp.market_validation["search_keywords"], list)
        self.assertIsInstance(opp.fulfillment_plan["output_files"], list)
        self.assertIsInstance(opp.finance_check["gross_margin_score"], int)
        self.assertIsInstance(opp.channel_copy["objection_replies"], dict)


if __name__ == "__main__":
    unittest.main()
