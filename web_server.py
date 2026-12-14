from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import threading
import time
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

from infogap.config import load_config
from infogap.agents.llm import LLMRuntimeError, post_json
from infogap.pipeline import run_scan
from infogap.validation import append_validation_record, load_validation_log, summarize_records


ROOT = Path(__file__).resolve().parent
OPPORTUNITIES_PATH = ROOT / "reports" / "opportunities.json"
METADATA_PATH = ROOT / "reports" / "run_metadata.json"
SCANNER = None
WEB_MODEL_API_KEY_ENV = "INFOGAP_WEB_MODEL_API_KEY"
DEFAULT_MODEL_CONFIG = {
    "enabled": False,
    "provider": "openai_compatible",
    "name": "gpt-4.1-mini",
    "base_url": "https://api.openai.com/v1",
    "api_key_env": WEB_MODEL_API_KEY_ENV,
    "temperature": 0.2,
    "timeout_seconds": 60,
    "fallback_to_deterministic": True,
    "max_signals": 3,
}
KNOWN_MODELS = [
    "gpt-4.1-mini",
    "mimo-v2.5-pro",
    "mimo-v2.5",
    "mimo-v2-pro",
    "mimo-v2-omni",
    "mimo-v2.5-tts-voiceclone",
    "mimo-v2.5-tts-voicedesign",
    "mimo-v2.5-tts",
    "mimo-v2-tts",
]


def read_json(path: Path):
    with path.open("r", encoding="utf-8") as file:
        return json.load(file)


def write_json_atomic(path: Path, data) -> None:
    temp_path = path.with_suffix(f"{path.suffix}.tmp")
    with temp_path.open("w", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=False, indent=2)
        file.write("\n")
    os.replace(temp_path, path)


def is_blocked_or_review(opportunity: dict) -> bool:
    status = str(opportunity.get("status", "")).lower()
    risk_level = str((opportunity.get("risk_review") or {}).get("level", "")).lower()
    return any(term in status for term in ("block", "review")) or any(term in risk_level for term in ("block", "review"))


class ScanManager:
    def __init__(self, config_path: Path, interval_minutes: int, scan_on_start: bool = False):
        self.config_path = config_path
        self.interval_seconds = max(0, interval_minutes * 60)
        self.scan_on_start = scan_on_start
        self.lock = threading.RLock()
        self.running = False
        self.last_run = None
        self.last_status = "idle"
        self.last_error = ""
        self.last_run_dir = ""
        self.next_run = self.next_run_time()
        self.model_config = DEFAULT_MODEL_CONFIG.copy()
        self.progress_percent = 0
        self.progress_phase = "idle"
        self.progress_message = "等待扫描"
        self.progress_events: list[dict] = []

    def start_auto_loop(self) -> None:
        thread = threading.Thread(target=self.auto_loop, name="infogap-auto-scan", daemon=True)
        thread.start()

    def auto_loop(self) -> None:
        if self.scan_on_start:
            self.start_scan("startup")
        while self.interval_seconds > 0:
            time.sleep(min(self.interval_seconds, 60))
            if self.next_run and dt.datetime.now() >= self.next_run:
                self.start_scan("auto")

    def next_run_time(self):
        if self.interval_seconds <= 0:
            return None
        return dt.datetime.now() + dt.timedelta(seconds=self.interval_seconds)

    def start_scan(self, trigger: str) -> dict:
        with self.lock:
            if self.running:
                return self.status(extra={"accepted": False, "message": "scan already running"})
            self.running = True
            self.last_status = "running"
            self.last_error = ""
            self.progress_percent = 0
            self.progress_phase = "queued"
            self.progress_message = "扫描任务已加入后台队列"
            self.progress_events = []
            self.emit_progress("queued", {"percent": 0, "message": "扫描任务已启动"})
        thread = threading.Thread(target=self.run_once, args=(trigger,), name=f"infogap-scan-{trigger}", daemon=True)
        thread.start()
        return self.status(extra={"accepted": True, "message": "scan started"})

    def run_once(self, trigger: str) -> None:
        try:
            config = load_config(self.config_path)
            self.apply_model_config(config)
            _, _, run_dir = run_scan(ROOT, config, self.config_path, self.emit_progress)
            with self.lock:
                self.last_status = "pass"
                self.last_run_dir = str(run_dir)
                self.last_run = dt.datetime.now()
                self.progress_percent = 100
                self.progress_phase = "done"
                self.progress_message = "扫描完成"
        except Exception as exc:  # Keep the dashboard server alive if a source or config fails.
            with self.lock:
                self.last_status = "fail"
                self.last_error = str(exc)
                self.last_run = dt.datetime.now()
                self.progress_phase = "failed"
                self.progress_message = str(exc)
        finally:
            with self.lock:
                self.running = False
                self.next_run = self.next_run_time()

    def emit_progress(self, phase: str, payload: dict) -> None:
        event = {
            "time": dt.datetime.now().isoformat(timespec="seconds"),
            "phase": payload.get("phase", phase),
            "percent": int(payload.get("percent", self.progress_percent)),
            "message": str(payload.get("message", phase)),
        }
        for key in ["agent", "model", "score", "verdict", "index", "total", "status"]:
            if key in payload:
                event[key] = payload[key]
        with self.lock:
            self.progress_phase = event["phase"]
            self.progress_percent = max(0, min(100, event["percent"]))
            self.progress_message = event["message"]
            event["percent"] = self.progress_percent
            self.progress_events.append(event)
            self.progress_events = self.progress_events[-120:]

    def apply_model_config(self, config: dict) -> None:
        with self.lock:
            model_config = self.model_config.copy()
        config.setdefault("ai_agents", {})
        config.setdefault("model", {})
        config["ai_agents"]["enabled"] = bool(model_config["enabled"])
        config["ai_agents"]["fallback_to_deterministic"] = bool(model_config["fallback_to_deterministic"])
        config["ai_agents"]["max_signals"] = int(model_config.get("max_signals", 3))
        config["model"]["provider"] = model_config["provider"]
        config["model"]["name"] = model_config["name"]
        config["model"]["base_url"] = model_config["base_url"]
        config["model"]["api_key_env"] = WEB_MODEL_API_KEY_ENV
        config["model"]["temperature"] = model_config["temperature"]
        config["model"]["timeout_seconds"] = model_config["timeout_seconds"]

    def public_model_config(self) -> dict:
        with self.lock:
            config = self.model_config.copy()
        return {
            **config,
            "api_key_set": bool(os.environ.get(WEB_MODEL_API_KEY_ENV)),
            "api_key_env": WEB_MODEL_API_KEY_ENV,
            "known_models": KNOWN_MODELS,
        }

    def update_model_config(self, payload: dict) -> dict:
        next_config = DEFAULT_MODEL_CONFIG.copy()
        with self.lock:
            next_config.update(self.model_config)
        next_config["enabled"] = bool(payload.get("enabled", next_config["enabled"]))
        next_config["provider"] = "openai_compatible"
        next_config["name"] = clean_string(payload.get("name", next_config["name"]), 120)
        next_config["base_url"] = clean_string(payload.get("base_url", next_config["base_url"]), 240).rstrip("/")
        next_config["temperature"] = clamp_float(payload.get("temperature", next_config["temperature"]), 0, 2, 0.2)
        next_config["timeout_seconds"] = int(clamp_float(payload.get("timeout_seconds", next_config["timeout_seconds"]), 5, 300, 60))
        next_config["fallback_to_deterministic"] = bool(payload.get("fallback_to_deterministic", next_config["fallback_to_deterministic"]))
        next_config["max_signals"] = int(clamp_float(payload.get("max_signals", next_config["max_signals"]), 0, 500, 3))
        api_key = str(payload.get("api_key", "")).strip()
        dest=urlparse(next_config['base_url'])
        if dest.scheme!='https' and not (dest.scheme=='http' and dest.hostname in {'localhost','127.0.0.1'}):
            raise ValueError("使用 HTTPS 或本机地址")
        if next_config["base_url"]!=self.model_config["base_url"]:
            os.environ.pop(WEB_MODEL_API_KEY_ENV,None)
        if api_key:
            os.environ[WEB_MODEL_API_KEY_ENV] = api_key
        elif payload.get("clear_api_key"):
            os.environ.pop(WEB_MODEL_API_KEY_ENV, None)
        with self.lock:
            self.model_config = next_config
        return self.public_model_config()

    def test_model_config(self) -> dict:
        with self.lock:
            model_config = self.model_config.copy()
        api_key = os.environ.get(WEB_MODEL_API_KEY_ENV, "")
        if not api_key:
            raise LLMRuntimeError("API key is not set")
        response = post_json(
            f"{model_config['base_url'].rstrip('/')}/chat/completions",
            {
                "model": model_config["name"],
                "messages": [
                    {"role": "system", "content": "Return only JSON."},
                    {"role": "user", "content": "{\"ok\": true, \"message\": \"pong\"}"},
                ],
                "temperature": 0,
                "response_format": {"type": "json_object"},
            },
            {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            int(model_config["timeout_seconds"]),
        )
        message = response.get("choices", [{}])[0].get("message", {}).get("content", "")
        return {
            "ok": True,
            "model": model_config["name"],
            "base_url": model_config["base_url"],
            "sample": str(message)[:500],
        }

    def status(self, extra: dict | None = None) -> dict:
        with self.lock:
            payload = {
                "running": self.running,
                "last_status": self.last_status,
                "last_error": self.last_error,
                "last_run": self.last_run.isoformat(timespec="seconds") if self.last_run else "",
                "last_run_dir": self.last_run_dir,
                "next_run": self.next_run.isoformat(timespec="seconds") if self.next_run else "",
                "interval_minutes": self.interval_seconds // 60 if self.interval_seconds else 0,
                "config_path": str(self.config_path),
                "progress": {
                    "percent": self.progress_percent,
                    "phase": self.progress_phase,
                    "message": self.progress_message,
                    "events": list(self.progress_events[-40:]),
                },
            }
        if extra:
            payload.update(extra)
        return payload


class InfoGapHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def parse_request(self):
        if not super().parse_request():
            return False
        host=self.headers.get("Host","").lower()
        if host.split(":")[0] not in ("127.0.0.1","localhost") or self.headers.get("Sec-Fetch-Site","none") not in ("same-origin","none") or self.headers.get("Origin","http://"+host)!="http://"+host:
            self.send_error(403)
            return False
        return True

    def do_HEAD(self):
        self.send_error(405)

    def end_headers(self) -> None:
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def do_DELETE(self) -> None:
        parsed = urlparse(self.path)
        prefix = "/api/opportunities/"
        if not parsed.path.startswith(prefix):
            self.send_error(HTTPStatus.NOT_FOUND, "Unknown API route")
            return

        opportunity_id = unquote(parsed.path[len(prefix) :]).strip()
        if not opportunity_id:
            self.send_error(HTTPStatus.BAD_REQUEST, "Missing opportunity id")
            return

        try:
            lock = SCANNER.lock if SCANNER else threading.RLock()
            with lock:
                if SCANNER and SCANNER.running:
                    self.send_error(HTTPStatus.CONFLICT, "Scan is running; try again after it finishes")
                    return
                opportunities = read_json(OPPORTUNITIES_PATH)
                before_count = len(opportunities)
                remaining = [opp for opp in opportunities if str(opp.get("id")) != opportunity_id]
                if len(remaining) == before_count:
                    self.send_error(HTTPStatus.NOT_FOUND, f"Opportunity {opportunity_id} not found")
                    return
                write_json_atomic(OPPORTUNITIES_PATH, remaining)
                self.update_metadata(remaining)
        except FileNotFoundError:
            self.send_error(HTTPStatus.NOT_FOUND, "reports/opportunities.json not found")
            return
        except json.JSONDecodeError:
            self.send_error(HTTPStatus.INTERNAL_SERVER_ERROR, "reports/opportunities.json is invalid JSON")
            return
        self.send_json(
            {
                "deleted_id": opportunity_id,
                "deleted_count": before_count - len(remaining),
                "opportunity_count": len(remaining),
            }
        )

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/api/scan/status":
            self.send_json(SCANNER.status() if SCANNER else {"running": False, "last_status": "disabled"})
            return
        if parsed.path == "/api/model-config":
            self.send_json(SCANNER.public_model_config() if SCANNER else {"enabled": False, "api_key_set": False})
            return
        if parsed.path == "/api/validation-log":
            self.send_json({"records": load_validation_log(ROOT)})
            return
        if parsed.path in ('/','/web'):
            self.send_response(302)
            self.send_header("Location","/web/")
            self.end_headers()
            return
        public={'/web/','/web/index.html','/web/app.js','/web/styles.css','/reports/opportunities.json','/reports/run_metadata.json'}
        if parsed.path not in public:
            self.send_error(404)
            return
        path = ROOT / (parsed.path.lstrip("/") if parsed.path!="/web/" else "web/index.html")
        if path.is_symlink() or path.parent.is_symlink():
            self.send_error(404)
            return
        if parsed.path.startswith("/reports/") and not path.is_file():
            self.send_json([] if path.name=="opportunities.json" else {})
            return
        if not path.is_file():
            self.send_error(404)
            return
        if parsed.path=="/web/":
            self.path="/web/index.html"
        super().do_GET()

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        if SCANNER is None:
            self.send_error(HTTPStatus.SERVICE_UNAVAILABLE, "Scanner is not configured")
            return
        if parsed.path == "/api/scan":
            payload = SCANNER.start_scan("manual")
            self.send_json(payload, HTTPStatus.ACCEPTED)
            return
        if parsed.path == "/api/model-config":
            try:
                payload = self.read_json_body()
                self.send_json(SCANNER.update_model_config(payload))
            except ValueError as exc:
                self.send_error(HTTPStatus.BAD_REQUEST, str(exc))
            return
        if parsed.path == "/api/model-test":
            try:
                self.send_json(SCANNER.test_model_config())
            except LLMRuntimeError as exc:
                self.send_json({"ok": False, "error": str(exc)}, HTTPStatus.BAD_GATEWAY)
            return
        if parsed.path == "/api/validation-record":
            try:
                payload = self.read_json_body()
                self.send_json(self.record_validation(payload), HTTPStatus.CREATED)
            except ValueError as exc:
                self.send_error(HTTPStatus.BAD_REQUEST, str(exc))
            except FileNotFoundError as exc:
                self.send_error(HTTPStatus.NOT_FOUND, str(exc))
            except RuntimeError as exc:
                self.send_error(HTTPStatus.CONFLICT, str(exc))
            return
        self.send_error(HTTPStatus.NOT_FOUND, "Unknown API route")

    def update_metadata(self, opportunities: list[dict]) -> None:
        if not METADATA_PATH.exists():
            return

        try:
            metadata = read_json(METADATA_PATH)
        except json.JSONDecodeError:
            return

        metadata["opportunity_count"] = len(opportunities)
        metadata["blocked_count"] = sum(1 for opp in opportunities if is_blocked_or_review(opp))
        write_json_atomic(METADATA_PATH, metadata)

    def record_validation(self, payload: dict) -> dict:
        opportunity_id = str(payload.get("opportunity_id") or "").strip()
        if not opportunity_id:
            raise ValueError("Missing opportunity_id")
        with SCANNER.lock:
            if SCANNER.running:
                raise RuntimeError("Scan is running; try again after it finishes")
            opportunities = read_json(OPPORTUNITIES_PATH)
            if not any(str(opp.get("id")) == opportunity_id for opp in opportunities):
                raise FileNotFoundError(f"Opportunity {opportunity_id} not found")
            record = append_validation_record(ROOT, payload)
            records = load_validation_log(ROOT)
            summaries = summaries_by_opportunity(records)
            for opp in opportunities:
                opp["validation_summary"] = summaries.get(str(opp.get("id")), summarize_records([]))
                refresh_team_review_validation(opp)
            write_json_atomic(OPPORTUNITIES_PATH, opportunities)
            write_latest_markdown(opportunities)
            return {
                "record": record.to_dict(),
                "validation_summary": summaries.get(opportunity_id, summarize_records([])),
            }

    def send_json(self, payload: dict, status: HTTPStatus = HTTPStatus.OK) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def read_json_body(self) -> dict:
        length = int(self.headers.get("Content-Length", "0") or 0)
        if length > 1024 * 1024:
            raise ValueError("Request body too large")
        if length <= 0:
            return {}
        try:
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
        except json.JSONDecodeError as exc:
            raise ValueError("Invalid JSON body") from exc
        if not isinstance(payload, dict):
            raise ValueError("JSON body must be an object")
        return payload


def clean_string(value, limit: int) -> str:
    text = str(value or "").strip()
    return text[:limit]


def clamp_float(value, minimum: float, maximum: float, default: float) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    return min(max(number, minimum), maximum)


def summaries_by_opportunity(records: list[dict]) -> dict[str, dict]:
    grouped: dict[str, list[dict]] = {}
    for record in records:
        opportunity_id = str(record.get("opportunity_id") or "")
        if opportunity_id:
            grouped.setdefault(opportunity_id, []).append(record)
    return {opportunity_id: summarize_records(items) for opportunity_id, items in grouped.items()}


def refresh_team_review_validation(opportunity: dict) -> None:
    summary = opportunity.get("validation_summary") or summarize_records([])
    review = opportunity.setdefault("team_review", {})
    review["validation_summary"] = summary
    review["validation_decision"] = summary.get("decision", "untested")
    dialogue = review.get("dialogue")
    if isinstance(dialogue, list):
        for item in dialogue:
            if item.get("role") == "CEO":
                item["stance"] = "double_down" if summary.get("decision") == "double_down" else "revise" if summary.get("decision") == "revise_or_kill" else item.get("stance", "hold")
                item["message"] = f"验证状态：{summary.get('decision', 'untested')}；曝光 {summary.get('impressions', 0)}、咨询 {summary.get('inquiries', 0)}、订单 {summary.get('orders', 0)}。"
            if item.get("role") == "Market" and summary.get("records", 0):
                item["message"] = f"已记录 {summary.get('records', 0)} 次验证：曝光 {summary.get('impressions', 0)}、收藏 {summary.get('saves', 0)}、咨询 {summary.get('inquiries', 0)}、订单 {summary.get('orders', 0)}。"


def write_latest_markdown(opportunities: list[dict]) -> None:
    reports = ROOT / "reports"
    metadata = {}
    if METADATA_PATH.exists():
        try:
            metadata = read_json(METADATA_PATH)
        except json.JSONDecodeError:
            metadata = {}
    lines = [
        "# InfoGap OS Report",
        "",
        f"Run: `{metadata.get('run_id', 'latest')}`",
        f"Generated: {metadata.get('generated_at', '')}",
        "",
        "## Top Opportunities",
        "",
    ]
    for index, opp in enumerate(opportunities, 1):
        summary = opp.get("validation_summary") or {}
        lines.extend(
            [
                f"### {index}. {opp.get('product', opp.get('title', 'Untitled'))}",
                "",
                f"- Score: {opp.get('score', 0)}/10",
                f"- Status: `{opp.get('status', '')}`",
                f"- Validation: {summary.get('decision', 'untested')} ({summary.get('records', 0)} records)",
                f"- Impressions/Saves/Inquiries/Orders: {summary.get('impressions', 0)} / {summary.get('saves', 0)} / {summary.get('inquiries', 0)} / {summary.get('orders', 0)}",
                f"- Revenue: {summary.get('revenue', 0)}",
                "",
            ]
        )
    (reports / "latest.md").write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    global SCANNER
    parser = argparse.ArgumentParser(description="Serve InfoGap OS dashboard with local write APIs.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", default=5173, type=int)
    parser.add_argument("--config", default="demo.json")
    parser.add_argument("--scan-interval-min", default=0, type=int, help="Background scan interval. Use 0 to disable.")
    parser.add_argument("--scan-on-start", action="store_true", help="Run one background scan immediately after the server starts.")
    args = parser.parse_args()
    if not is_loopback_host(args.host):
        parser.error("Refusing to bind write-enabled dashboard to a non-loopback host. Use 127.0.0.1.")

    config_path = Path(args.config)
    if not config_path.is_absolute():
        config_path = ROOT / config_path
    SCANNER = ScanManager(config_path, args.scan_interval_min, args.scan_on_start)
    SCANNER.start_auto_loop()
    server = ThreadingHTTPServer((args.host, args.port), InfoGapHandler)
    print(f"InfoGap OS dashboard: http://{args.host}:{args.port}/web/")
    if args.scan_interval_min > 0:
        print(f"Background scan: every {args.scan_interval_min} minutes; next at {SCANNER.next_run.isoformat(timespec='seconds')}")
    else:
        print("Background scan: disabled; use the dashboard button or POST /api/scan")
    server.serve_forever()


def is_loopback_host(host: str) -> bool:
    return host in {"127.0.0.1", "localhost", "::1"}


if __name__ == "__main__":
    main()
