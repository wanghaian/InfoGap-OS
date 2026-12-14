const state = {
  opportunities: [],
  metadata: null,
  query: "",
  status: "all",
  view: "overview",
  scanStatus: null,
  scanApiAvailable: false,
  modelConfig: null,
};

const views = new Set(["overview", "pipeline", "opportunities", "delivery", "settings"]);

const agentOrder = [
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
];

const agentLabels = {
  scout: "Scout 侦察员",
  demand_analyst: "Demand Analyst 需求分析师",
  marketplace_researcher: "Marketplace Researcher 市场研究员",
  packager: "Packager 产品包装师",
  risk_guard: "Risk Guard 风控守门员",
  ops_builder: "Ops Builder 交付工程师",
  strategy_council: "Strategy Council 策略主持人",
  pricing_strategist: "Pricing Strategist 定价师",
  finance_checker: "Finance Checker 财务校验员",
  fulfillment_engineer: "Fulfillment Engineer 履约工程师",
  copywriter: "Copywriter 文案写手",
  artifact_builder: "Artifact Builder 资料装订师",
};

const agentDescriptions = {
  scout: "先判断信号是否新鲜、是否值得继续看，过滤掉过旧或噪声太重的内容。",
  demand_analyst: "从标题和摘要里拆出目标用户、真实痛点和需求强度。",
  marketplace_researcher: "给出应该去闲鱼、小红书等平台搜索什么，以及怎么验证有人愿意买。",
  packager: "把松散需求包装成一个能卖的服务包、模板包或交付方案。",
  risk_guard: "检查是否碰到账号转售、绕过付费、隐私凭证等高风险边界。",
  ops_builder: "设计最小交付流程，说明今天能怎么验证、首单后怎么自动化。",
  strategy_council: "综合市场、痛点、风险和执行难度，给出 Go / Revise / Kill 判断。",
  pricing_strategist: "设计入门版、核心版和高级版价格，估算退款风险和利润空间。",
  finance_checker: "估算首版制作时间、单次交付成本、退款负担和是否值得继续测试。",
  fulfillment_engineer: "把履约沉淀成固定链接、自动回复、FAQ、检查清单和版本更新节奏。",
  copywriter: "生成平台标题、商品描述、开场私信和常见异议回复。",
  artifact_builder: "把最终方案落成项目文件包，方便直接发布、交付和复用。",
};

const sourceDescriptions = {
  hacker_news_frontpage: "Hacker News 首页热门内容，用来捕捉技术圈正在讨论的新工具、产品发布和高热议问题。",
  hacker_news_newest: "Hacker News 最新提交内容，用来提前发现刚出现、还没变热的技术信号和小众项目。",
  product_hunt: "Product Hunt 新产品动态，用来观察海外工具、SaaS、AI 应用和创作者产品的发布方向。",
  reddit_ai_sideproject: "Reddit r/SideProject 里的 AI / 自动化相关帖子，用来发现独立开发者正在做什么、卡在哪里。",
  reddit_productivity: "Reddit r/productivity 里的效率工作流讨论，用来发现普通用户对 AI、PDF、自动化和学习办公的真实需求。",
  google_trends_ai: "Google Trends 美国热搜 RSS，用来补充大众搜索热度，判断某些关键词是否正在破圈。",
};

const $ = (selector) => document.querySelector(selector);

function escapeHtml(value) {
  return String(value ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function safeExternalUrl(value) {
  if (!value) return "";
  try {
    const url = new URL(value, window.location.href);
    return ["http:", "https:"].includes(url.protocol) ? url.href : "";
  } catch {
    return "";
  }
}

function numericScore(value) {
  const score = Number(value);
  if (!Number.isFinite(score)) return 0;
  return Math.max(0, Math.min(10, score));
}

function formatCurrency(value) {
  if (value === undefined || value === null || value === "") return "--";
  return `¥${escapeHtml(value)}`;
}

function cleanPath(path) {
  if (!path) return "未生成";
  return escapeHtml(path.split("/").filter(Boolean).slice(-1)[0] || path);
}

function validationLabel(decision) {
  const labels = {
    untested: "未验证",
    keep_testing: "继续测试",
    revise_or_kill: "换题/停止",
    double_down: "加倍投入",
  };
  return labels[decision] || decision || "未验证";
}

function normalizeText(value) {
  return String(value || "").toLowerCase();
}

function viewFromHash() {
  const view = window.location.hash.replace("#", "");
  return views.has(view) ? view : "overview";
}

function showView(view, options = {}) {
  const nextView = views.has(view) ? view : "overview";
  state.view = nextView;

  document.querySelectorAll(".dashboard-view").forEach((section) => {
    section.hidden = section.dataset.view !== nextView;
  });

  document.querySelectorAll("[data-view-link]").forEach((link) => {
    const active = link.dataset.viewLink === nextView;
    link.classList.toggle("active", active);
    if (!link.classList.contains("nav-item")) return;
    if (active) {
      link.setAttribute("aria-current", "page");
    } else {
      link.removeAttribute("aria-current");
    }
  });

  const nextHash = `#${nextView}`;
  if (window.location.hash !== nextHash) {
    if (options.replace) {
      window.history.replaceState(null, "", nextHash);
    } else {
      window.history.pushState(null, "", nextHash);
    }
  }

  if (options.scroll !== false) window.scrollTo({ top: 0, left: 0, behavior: "auto" });
}

function formatDateTime(value) {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString("zh-CN", {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function getDecision(opp, agent) {
  return (opp.agent_decisions || []).find((decision) => decision.agent === agent);
}

function getRuntimeAgentStates() {
  const progress = state.scanStatus?.progress;
  const events = progress?.events || [];
  const states = new Map();
  if (!state.scanStatus?.running || !events.length) return states;

  const cycleStart = events.reduce((latest, event, index) => {
    return event.agent === "scout" && event.phase === "llm_agent_start" ? index : latest;
  }, 0);

  events.slice(cycleStart).forEach((event) => {
    if (!agentOrder.includes(event.agent)) return;
    const status = event.phase === "llm_agent_done" ? "completed" : event.phase === "llm_agent_start" ? "running" : "active";
    states.set(event.agent, {
      status,
      verdict: event.verdict || "",
      score: event.score,
      message: event.message || "",
    });
  });

  const runningIndex = agentOrder.findIndex((agent) => states.get(agent)?.status === "running");
  if (runningIndex > -1) {
    agentOrder.slice(0, runningIndex).forEach((agent) => {
      if (!states.has(agent)) states.set(agent, { status: "completed", verdict: "本轮已通过" });
    });
    agentOrder.slice(runningIndex + 1).forEach((agent) => {
      if (!states.has(agent)) states.set(agent, { status: "waiting" });
    });
  }

  return states;
}

function getRiskClass(level) {
  const normalized = normalizeText(level);
  if (normalized.includes("block")) return "risk-block";
  if (normalized.includes("review")) return "source-status error";
  return "risk-allow";
}

function opportunitySearchText(opp) {
  return [
    opp.product,
    opp.title,
    opp.source,
    opp.status,
    opp.target_user,
    opp.pain,
    ...(opp.matched_keywords || []),
    ...((opp.market_validation && opp.market_validation.search_keywords) || []),
  ]
    .join(" ")
    .toLowerCase();
}

async function loadDashboard() {
  try {
    const [opportunities, metadata] = await Promise.all([
      fetch("../reports/opportunities.json").then((res) => {
        if (!res.ok) throw new Error("reports/opportunities.json 读取失败");
        return res.json();
      }),
      fetch("../reports/run_metadata.json").then((res) => {
        if (!res.ok) throw new Error("reports/run_metadata.json 读取失败");
        return res.json();
      }),
    ]);

    state.opportunities = opportunities;
    state.metadata = metadata;
    render();
    setStatus("已连接本地报告", true);
  } catch (error) {
    setStatus("请用 web_server.py 打开", false);
    $("#opportunity-grid").innerHTML = `
      <div class="empty-state">
        <strong>报告读取失败</strong>
        <span>${error.message}</span>
        <span>在项目根目录运行：python3 web_server.py</span>
      </div>
    `;
  }
}

async function loadScanStatus() {
  try {
    const response = await fetch("/api/scan/status");
    if (!response.ok) throw new Error(`扫描状态接口不可用：${response.status}`);
    state.scanStatus = await response.json();
    state.scanApiAvailable = true;
    renderScanStatus();
  } catch (error) {
    state.scanStatus = null;
    state.scanApiAvailable = false;
    renderScanStatus("用 web_server.py 启动后可后台自动扫描和手动触发。");
  }
}

async function loadModelConfig() {
  try {
    const response = await fetch("/api/model-config");
    if (!response.ok) throw new Error(`模型配置接口不可用：${response.status}`);
    state.modelConfig = await response.json();
    renderModelConfig();
  } catch (error) {
    state.modelConfig = null;
    $("#model-config-status").textContent = "不可用";
    $("#model-config-note").textContent = "请用 python3 web_server.py 启动后再配置模型。";
  }
}

async function saveModelConfig(event) {
  event.preventDefault();
  const payload = modelConfigPayload();
  try {
    $("#model-config-note").textContent = "正在保存模型配置...";
    const response = await fetch("/api/model-config", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (!response.ok) {
      const text = await response.text();
      throw new Error(apiErrorMessage(text, `保存失败：${response.status}`));
    }
    state.modelConfig = await response.json();
    $("#model-api-key").value = "";
    renderModelConfig("配置已保存。点击“立即扫描”会使用这组 OpenAI-compatible 接口。");
  } catch (error) {
    $("#model-config-note").textContent = `保存失败：${error.message}`;
  }
}

async function testModelConnection() {
  try {
    $("#model-test-button").disabled = true;
    $("#model-config-note").textContent = "正在测试模型连接...";
    const response = await fetch("/api/model-test", { method: "POST" });
    const payload = await response.json();
    if (!response.ok || !payload.ok) {
      throw new Error(payload.error || `测试失败：${response.status}`);
    }
    $("#model-config-note").textContent = `连接成功：${payload.model}`;
    $("#model-config-status").textContent = "已连通";
  } catch (error) {
    $("#model-config-note").textContent = `连接失败：${error.message}`;
    $("#model-config-status").textContent = "失败";
  } finally {
    $("#model-test-button").disabled = false;
  }
}

function modelConfigPayload() {
  return {
    enabled: $("#model-enabled").checked,
    base_url: $("#model-base-url").value.trim(),
    name: $("#model-name-input").value.trim(),
    api_key: $("#model-api-key").value.trim(),
    temperature: $("#model-temperature").value,
    timeout_seconds: $("#model-timeout").value,
    max_signals: $("#model-max-signals").value,
    fallback_to_deterministic: $("#model-fallback").checked,
  };
}

function renderModelConfig(message) {
  const config = state.modelConfig || {};
  $("#model-enabled").checked = Boolean(config.enabled);
  $("#model-base-url").value = config.base_url || "";
  $("#model-name-input").value = config.name || "";
  $("#model-temperature").value = config.temperature ?? 0.2;
  $("#model-timeout").value = config.timeout_seconds ?? 60;
  $("#model-max-signals").value = config.max_signals ?? 3;
  $("#model-fallback").checked = config.fallback_to_deterministic !== false;
  $("#known-models").innerHTML = (config.known_models || [])
    .map((model) => `<option value="${escapeHtml(model)}"></option>`)
    .join("");
  $("#model-config-status").textContent = config.enabled ? (config.api_key_set ? "LLM 已启用" : "缺少 Key") : "Local";
  $("#model-config-note").textContent =
    message ||
    (config.api_key_set
      ? `API key 已保存在当前 server 进程内，环境变量槽位：${config.api_key_env || "INFOGAP_WEB_MODEL_API_KEY"}。`
      : "尚未设置 API key。保存配置后可以测试连接。");
}

async function triggerScan() {
  const button = $("#scan-now-button");
  try {
    button.disabled = true;
    setScanStatusText("正在启动扫描任务...");
    const response = await fetch("/api/scan", { method: "POST" });
    if (!response.ok) {
      const text = await response.text();
      throw new Error(apiErrorMessage(text, `扫描触发失败：${response.status}`));
    }
    state.scanStatus = await response.json();
    state.scanApiAvailable = true;
    renderScanStatus();
    pollScanUntilDone();
  } catch (error) {
    button.disabled = false;
    setScanStatusText(`扫描触发失败：${error.message}`);
    window.alert(`扫描触发失败：${error.message}\n\n请确认你是用 python3 web_server.py 启动。`);
  }
}

async function pollScanUntilDone() {
  await loadScanStatus();
  if (state.scanStatus && state.scanStatus.running) {
    setTimeout(pollScanUntilDone, 2500);
    return;
  }
  $("#scan-now-button").disabled = !state.scanApiAvailable;
  await loadDashboard();
}

function renderScanStatus(fallback) {
  const scan = state.scanStatus;
  const button = $("#scan-now-button");
  if (!scan) {
    button.disabled = !state.scanApiAvailable;
    setScanStatusText(fallback || "扫描状态不可用。");
    renderScanProgress(null);
    return;
  }
  button.disabled = Boolean(scan.running);
  renderScanProgress(scan.progress || null);
  renderPipeline();
  if (scan.running) {
    setScanStatusText((scan.progress && scan.progress.message) || "扫描运行中：正在抓取公开信号并更新报告。");
    return;
  }
  const last = scan.last_run ? `上次：${formatDateTime(scan.last_run)} (${scan.last_status})` : "尚未在本服务内扫描";
  const next = scan.next_run ? `下次自动：${formatDateTime(scan.next_run)}` : "后台自动已关闭";
  setScanStatusText(`${last} · ${next}`);
}

function setScanStatusText(text) {
  $("#scan-status-line").textContent = text;
}

function renderScanProgress(progress) {
  const panel = $("#scan-progress-panel");
  if (!progress || (!state.scanStatus?.running && !(progress.events || []).length)) {
    panel.hidden = true;
    return;
  }
  const percent = Math.max(0, Math.min(100, Number(progress.percent || 0)));
  panel.hidden = false;
  $("#scan-progress-phase").textContent = progress.phase || "running";
  $("#scan-progress-percent").textContent = `${percent}%`;
  $("#scan-progress-bar").style.width = `${percent}%`;
  const events = (progress.events || []).slice(-10).reverse();
  $("#scan-progress-events").innerHTML = events
    .map((event) => {
      const agent = event.agent ? `<span class="tag">${escapeHtml(event.agent)}</span>` : "";
      const meta = [event.time ? event.time.slice(11, 19) : "", event.verdict || "", event.score !== undefined ? `score ${event.score}` : ""]
        .filter(Boolean)
        .join(" · ");
      return `
        <div class="progress-event">
          <div>${agent}<strong>${escapeHtml(event.message || event.phase || "")}</strong></div>
          <small>${escapeHtml(meta)}</small>
        </div>
      `;
    })
    .join("");
}

function setStatus(text, ok) {
  $("#sidebar-status").textContent = text;
  document.querySelector(".status-dot").classList.toggle("ok", ok);
}

function apiErrorMessage(text, fallback) {
  const withoutTags = String(text || "")
    .replace(/<style[\s\S]*?<\/style>/gi, " ")
    .replace(/<script[\s\S]*?<\/script>/gi, " ")
    .replace(/<[^>]+>/g, " ")
    .replace(/\s+/g, " ")
    .trim();

  if (!withoutTags) return fallback;
  if (withoutTags.includes("Unsupported method") || withoutTags.includes("Error code: 501")) {
    return `${fallback}。当前 5173 端口像是静态服务，请用 python3 web_server.py 启动。`;
  }
  return withoutTags;
}

function render() {
  renderMetadata();
  renderHeroOpportunity();
  renderFilters();
  renderSources();
  renderPipeline();
  renderOpportunities();
  renderActionBoard();
}

function renderMetadata() {
  const metadata = state.metadata || {};
  $("#raw-count").textContent = metadata.raw_signal_count ?? "--";
  $("#deduped-count").textContent = metadata.deduped_signal_count ?? "--";
  $("#opportunity-count").textContent = state.opportunities.length;
  $("#blocked-count").textContent = metadata.blocked_count ?? "--";
  $("#run-id").textContent = metadata.run_id || "latest";
  const agentMode = metadata.agent_mode || "deterministic_multi_agent_team";
  const isLlm = agentMode.includes("llm");
  $("#agent-mode").textContent = isLlm ? "LLM" : "Local";
  $("#model-name").textContent = isLlm ? `${metadata.model_provider || "model"} · ${metadata.model_name || "未配置"}` : "本地规则";
  $("#pipeline-mode-label").textContent = isLlm ? "LLM Agents" : "Deterministic Agents";
  $("#pipeline-note").textContent = isLlm
    ? "当前扫描启用了云模型：12 个角色会按顺序读取上一阶段结论并输出结构化 JSON；本地风控和 QA 仍是最终闸门。"
    : "当前扫描使用本地确定性规则：12 个角色由规则和模板生成分数、文案和交付文件；配置 ai_agents.enabled 后可切换云模型。";
}

function renderHeroOpportunity() {
  const best = [...state.opportunities].sort((a, b) => (b.score || 0) - (a.score || 0))[0];
  if (!best) return;

  const pricing = best.pricing || {};
  const verdict = best.council_verdict || best.status || "needs review";
  $("#hero-product").textContent = best.product || best.title || "等待报告数据";
  $("#hero-target").textContent = best.target_user || "目标用户待确认";
  $("#hero-entry").textContent = formatCurrency(pricing.entry_price);
  $("#hero-core").textContent = formatCurrency(pricing.core_price);
  $("#hero-premium").textContent = formatCurrency(pricing.premium_price);
  $("#hero-validation").textContent = (best.market_validation && best.market_validation.validation_goal) || "等待验证目标";
  $("#hero-score").textContent = best.score || 0;
  document.querySelector(".hero-score").style.setProperty("--score", best.score || 0);
  $("#hero-verdict").textContent = verdict.split(":")[0].slice(0, 18);
}

function renderFilters() {
  const select = $("#status-filter");
  const statuses = [...new Set(state.opportunities.map((opp) => opp.status).filter(Boolean))];
  const currentOptions = [...select.options].map((option) => option.value).join(",");
  const nextOptions = ["all", ...statuses].join(",");

  if (currentOptions === nextOptions) return;

  select.innerHTML = '<option value="all">全部状态</option>';
  statuses.forEach((status) => {
    const option = document.createElement("option");
    option.value = status;
    option.textContent = status;
    select.appendChild(option);
  });
}

function renderSources() {
  const sourceStats = (state.metadata && state.metadata.source_stats) || {};
  const rows = Object.entries(sourceStats)
    .map(([name, stats]) => {
      const notes = [...(stats.trust_notes || []), stats.error].filter(Boolean).join(" / ");
      const description = sourceDescriptions[name] || "自定义信号源，用来补充机会扫描的原始市场信号。";
      const status = stats.status || "unknown";
      return `
        <div class="source-row">
          <div>
            <div class="source-name">${escapeHtml(name)}</div>
            <div class="source-description">${escapeHtml(description)}</div>
            <div class="source-meta">${escapeHtml(stats.count || 0)} signals${notes ? ` · ${escapeHtml(notes)}` : ""}</div>
          </div>
          <span class="source-status ${status === "ok" ? "ok" : "error"}">${escapeHtml(status)}</span>
        </div>
      `;
    })
    .join("");

  $("#source-list").innerHTML = rows || '<div class="empty-state"><strong>暂无信号源数据</strong></div>';
}

function renderPipeline() {
  const bestByAgent = new Map();
  const runtimeByAgent = getRuntimeAgentStates();

  state.opportunities.forEach((opp) => {
    (opp.agent_decisions || []).forEach((decision) => {
      const existing = bestByAgent.get(decision.agent);
      if (!existing || decision.score > existing.score) bestByAgent.set(decision.agent, decision);
    });
  });

  $("#agent-pipeline").innerHTML = agentOrder
    .map((agent) => {
      const decision = bestByAgent.get(agent);
      const runtime = runtimeByAgent.get(agent);
      const score = runtime?.score ?? (decision ? decision.score : 0);
      const rowStatus = runtime?.status || (decision ? "completed" : "waiting");
      const label = agentLabels[agent] || agent;
      const verdict = runtime?.status === "running"
        ? "正在分析本轮信号"
        : runtime?.status === "completed"
          ? runtime.verdict || decision?.verdict || "本轮已完成"
          : decision
            ? decision.verdict
            : state.scanStatus?.running
              ? "排队等待"
              : "等待本轮数据";
      const statusLabel = rowStatus === "running" ? "工作中" : rowStatus === "completed" ? "已完成" : "等待";
      return `
        <div class="agent-row agent-row--${escapeHtml(rowStatus)}">
          <span class="agent-avatar agent-avatar--${escapeHtml(agent)}" aria-label="${escapeHtml(label)} 卡通头像">
            <span class="avatar-face"></span>
            <span class="avatar-hair"></span>
            <span class="avatar-prop"></span>
          </span>
          <div>
            <div class="agent-name">${escapeHtml(label)}<span class="agent-status agent-status--${escapeHtml(rowStatus)}">${escapeHtml(statusLabel)}</span></div>
            <div class="agent-description">${escapeHtml(agentDescriptions[agent] || "负责当前机会扫描中的一个结构化判断步骤。")}</div>
            <div class="source-meta">当前判断：${escapeHtml(verdict)}</div>
          </div>
          <div class="score-bar" aria-label="${escapeHtml(agent)} score ${escapeHtml(score)}">
            <span style="width: ${Math.max(score * 10, 8)}%"></span>
          </div>
        </div>
      `;
    })
    .join("");
}

function getFilteredOpportunities() {
  return state.opportunities.filter((opp) => {
    const matchesQuery = !state.query || opportunitySearchText(opp).includes(state.query);
    const matchesStatus = state.status === "all" || opp.status === state.status;
    return matchesQuery && matchesStatus;
  });
}

function renderOpportunities() {
  const grid = $("#opportunity-grid");
  const filtered = getFilteredOpportunities();
  $("#result-count").textContent = `${filtered.length} 个结果`;

  if (!filtered.length) {
    grid.innerHTML = $("#empty-state-template").innerHTML;
    return;
  }

  grid.innerHTML = filtered
    .map((opp, index) => {
      const pricing = opp.pricing || {};
      const validation = opp.validation_summary || {};
      const riskLevel = (opp.risk_review && opp.risk_review.level) || "allow";
      const execution = opp.execution_score || {};
      const score = numericScore(opp.score);
      const agentChips = (opp.agent_decisions || [])
        .slice(0, 6)
        .map((decision) => `<span class="agent-chip">${escapeHtml(agentLabels[decision.agent] || decision.agent)}<strong>${escapeHtml(decision.score)}</strong></span>`)
        .join("");
      const keywords = (opp.matched_keywords || []).map((keyword) => `<span class="tag">${escapeHtml(keyword)}</span>`).join("");
      const marketKeywords = ((opp.market_validation && opp.market_validation.search_keywords) || [])
        .slice(0, 3)
        .map((keyword) => `<span class="tag">${escapeHtml(keyword)}</span>`)
        .join("");
      const deliverables = (opp.deliverables || [])
        .slice(0, 3)
        .map((item) => `<li>${escapeHtml(item)}</li>`)
        .join("");
      const signalUrl = safeExternalUrl(opp.url);
      const linkButton = signalUrl
        ? `<a class="link-button" href="${escapeHtml(signalUrl)}" target="_blank" rel="noreferrer">查看信号</a>`
        : '<span class="link-button disabled-link" aria-disabled="true">无信号链接</span>';

      return `
        <article class="opportunity-card ${index === 0 ? "featured-card" : ""}">
          <div class="card-top">
            <div>
              <div class="card-meta">${keywords}<span class="tag">${escapeHtml(opp.source)}</span><span class="tag">${escapeHtml(execution.execution_priority || "P1")}</span></div>
              <h4 class="card-title">${escapeHtml(opp.product || "未命名机会")}</h4>
              <p class="signal-title">${escapeHtml(opp.title || "No source title")}</p>
            </div>
            <div class="score-ring" style="--score: ${score}">
              <span>${escapeHtml(score)}</span>
            </div>
          </div>

          <div class="copy-block">
            <strong>目标用户</strong>
            <p>${escapeHtml(opp.target_user || "未识别")}</p>
          </div>

          <div class="copy-block">
            <strong>痛点</strong>
            <p>${escapeHtml(opp.pain || "暂无痛点说明")}</p>
          </div>

          <div class="pricing-strip" aria-label="Pricing">
            <div class="price-box"><span>Entry</span><strong>${formatCurrency(pricing.entry_price)}</strong></div>
            <div class="price-box"><span>Core</span><strong>${formatCurrency(pricing.core_price)}</strong></div>
            <div class="price-box"><span>Premium</span><strong>${formatCurrency(pricing.premium_price)}</strong></div>
          </div>

          <div class="copy-block">
            <strong>市场验证</strong>
            <div class="card-meta">${marketKeywords}</div>
            <p>${escapeHtml((opp.market_validation && opp.market_validation.validation_goal) || "等待验证目标")}</p>
          </div>

          <div class="validation-panel">
            <div class="validation-head">
              <strong>${escapeHtml(validationLabel(validation.decision))}</strong>
              <span>${escapeHtml(validation.records || 0)} 次记录</span>
            </div>
            <div class="validation-metrics">
              <span>曝光 ${escapeHtml(validation.impressions || 0)}</span>
              <span>收藏 ${escapeHtml(validation.saves || 0)}</span>
              <span>咨询 ${escapeHtml(validation.inquiries || 0)}</span>
              <span>订单 ${escapeHtml(validation.orders || 0)}</span>
              <span>退款 ${escapeHtml(validation.refunds || 0)}</span>
              <span>收入 ${formatCurrency(validation.revenue || 0)}</span>
            </div>
            <form class="validation-form" data-validation-form="${escapeHtml(opp.id)}">
              <select name="channel" aria-label="验证渠道">
                <option value="xianyu">闲鱼</option>
                <option value="xiaohongshu">小红书</option>
                <option value="manual">手动</option>
              </select>
              <input name="impressions" type="number" min="0" placeholder="曝光" aria-label="曝光" />
              <input name="saves" type="number" min="0" placeholder="收藏" aria-label="收藏" />
              <input name="inquiries" type="number" min="0" placeholder="咨询" aria-label="咨询" />
              <input name="orders" type="number" min="0" placeholder="订单" aria-label="订单" />
              <input name="refunds" type="number" min="0" placeholder="退款" aria-label="退款" />
              <input name="revenue" type="number" min="0" step="0.01" placeholder="收入" aria-label="收入" />
              <input name="notes" type="text" maxlength="160" placeholder="备注" aria-label="备注" />
              <button type="submit">记录</button>
            </form>
          </div>

          <div class="deliverable-panel">
            <strong>交付物</strong>
            <ul>${deliverables}</ul>
          </div>

          <div class="agent-chips">${agentChips}</div>

          <div class="card-actions">
            <span class="pill ${getRiskClass(riskLevel)}">${escapeHtml(riskLevel)}</span>
            <div class="button-row">
              <button class="delete-button" type="button" data-delete-id="${escapeHtml(opp.id)}" data-delete-title="${escapeHtml(opp.product || "")}" aria-label="删除机会卡片">移除</button>
              ${linkButton}
            </div>
          </div>

          <div class="source-meta">Project Kit: ${cleanPath(opp.project_dir)}</div>
        </article>
      `;
    })
    .join("");
}

function renderActionBoard() {
  const best = [...state.opportunities].sort((a, b) => (b.score || 0) - (a.score || 0))[0];

  if (!best) {
    $("#action-board").innerHTML = '<div class="empty-state"><strong>暂无交付动作</strong></div>';
    return;
  }

  const groups = best.next_tasks || {};
  const groupLabels = {
    today: "今天",
    "48h": "48 小时",
    after_first_order: "首单后",
  };

  $("#action-board").innerHTML = Object.entries(groups)
    .map(([key, tasks]) => {
      const taskItems = (tasks || []).map((task) => `<li>${escapeHtml(task)}</li>`).join("");
      return `
        <div class="action-group">
          <strong>${escapeHtml(groupLabels[key] || key)}</strong>
          <ul>${taskItems}</ul>
        </div>
      `;
    })
    .join("");
}

$("#search-input").addEventListener("input", (event) => {
  state.query = normalizeText(event.target.value).trim();
  renderOpportunities();
});

$("#status-filter").addEventListener("change", (event) => {
  state.status = event.target.value;
  renderOpportunities();
});

$("#opportunity-grid").addEventListener("click", (event) => {
  const button = event.target.closest("[data-delete-id]");
  if (!button) return;

  hardDeleteOpportunity(button.dataset.deleteId, button.dataset.deleteTitle || "");
});

$("#opportunity-grid").addEventListener("submit", (event) => {
  const form = event.target.closest("[data-validation-form]");
  if (!form) return;
  event.preventDefault();
  saveValidationRecord(form);
});

document.addEventListener("click", (event) => {
  const link = event.target.closest("[data-view-link]");
  if (!link) return;

  event.preventDefault();
  showView(link.dataset.viewLink);
});

window.addEventListener("popstate", () => {
  showView(viewFromHash(), { replace: true, scroll: false });
});

$("#scan-now-button").addEventListener("click", triggerScan);
$("#model-config-form").addEventListener("submit", saveModelConfig);
$("#model-test-button").addEventListener("click", testModelConnection);

async function hardDeleteOpportunity(opportunityId, title) {
  const confirmed = window.confirm(`确定要从报告中删除这张机会卡吗？\n\n${title}\n\n这会直接修改 reports/opportunities.json。`);
  if (!confirmed) return;

  try {
    setStatus("正在删除机会", false);
    const response = await fetch(`/api/opportunities/${encodeURIComponent(opportunityId)}`, {
      method: "DELETE",
    });

    if (!response.ok) {
      const text = await response.text();
      throw new Error(apiErrorMessage(text, `删除失败：${response.status}`));
    }

    const result = await response.json();
    state.opportunities = state.opportunities.filter((opp) => opp.id !== result.deleted_id);
    if (state.metadata) {
      state.metadata.opportunity_count = result.opportunity_count;
      state.metadata.blocked_count = state.opportunities.filter((opp) => {
        const status = normalizeText(opp.status);
        const riskLevel = normalizeText(opp.risk_review && opp.risk_review.level);
        return status.includes("block") || status.includes("review") || riskLevel.includes("block") || riskLevel.includes("review");
      }).length;
    }
    render();
    setStatus("已从报告删除", true);
  } catch (error) {
    setStatus("删除失败", false);
    window.alert(`删除失败：${error.message}\n\n请确认你是用 python3 web_server.py 启动，而不是 python3 -m http.server。`);
  }
}

async function saveValidationRecord(form) {
  const opportunityId = form.dataset.validationForm;
  const formData = new FormData(form);
  const payload = {
    opportunity_id: opportunityId,
    channel: formData.get("channel"),
    impressions: formData.get("impressions"),
    saves: formData.get("saves"),
    inquiries: formData.get("inquiries"),
    orders: formData.get("orders"),
    refunds: formData.get("refunds"),
    revenue: formData.get("revenue"),
    notes: formData.get("notes"),
  };

  try {
    const button = form.querySelector("button");
    button.disabled = true;
    setStatus("正在记录验证数据", false);
    const response = await fetch("/api/validation-record", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (!response.ok) {
      const text = await response.text();
      throw new Error(apiErrorMessage(text, `记录失败：${response.status}`));
    }
    const result = await response.json();
    const opportunity = state.opportunities.find((opp) => opp.id === opportunityId);
    if (opportunity) opportunity.validation_summary = result.validation_summary;
    form.reset();
    renderOpportunities();
    renderActionBoard();
    setStatus("验证数据已记录", true);
  } catch (error) {
    setStatus("记录失败", false);
    window.alert(`验证数据记录失败：${error.message}\n\n请确认你是用 python3 web_server.py 启动。`);
  } finally {
    const button = form.querySelector("button");
    if (button) button.disabled = false;
  }
}

showView(viewFromHash(), { replace: true, scroll: false });
loadDashboard();
loadScanStatus();
loadModelConfig();
setInterval(loadScanStatus, 30000);
