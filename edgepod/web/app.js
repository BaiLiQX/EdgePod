(function () {
  "use strict";

  const state = {
    data: null,
    filter: "all",
    search: "",
    viewMode: localStorage.getItem("edgepod_view") || "cards",
    refreshTimer: null,
    refreshInFlight: false,
    editingProfile: null,
    dirManuallyEdited: false,
    dirUnlocked: true,
    deleteTarget: null,
    deleteSafety: null,
    codexSessionId: "",
    codexProfileId: "",
    codexMethod: "browser",
    codexPollTimer: null,
    codexRestartBusy: false,
    codexQuotaBusy: false,
    usageImportProfileId: "",
    countdownTimer: null,
  };

  const els = {
    versionPill: document.getElementById("versionPill"),
    rootPathText: document.getElementById("rootPathText"),
    edgeStatusText: document.getElementById("edgeStatusText"),
    bannerWarning: document.getElementById("bannerWarning"),
    searchInput: document.getElementById("searchInput"),
    clearSearchBtn: document.getElementById("clearSearchBtn"),
    refreshBtn: document.getElementById("refreshBtn"),
    themeBtn: document.getElementById("themeBtn"),
    settingsBtn: document.getElementById("settingsBtn"),
    addBtn: document.getElementById("addBtn"),
    emptyAddBtn: document.getElementById("emptyAddBtn"),
    filterPills: document.getElementById("filterPills"),
    countAll: document.getElementById("countAll"),
    countRunning: document.getElementById("countRunning"),
    countApp: document.getElementById("countApp"),
    countProxy: document.getElementById("countProxy"),
    viewCardsBtn: document.getElementById("viewCardsBtn"),
    viewListBtn: document.getElementById("viewListBtn"),
    profilesContainer: document.getElementById("profilesContainer"),
    emptyState: document.getElementById("emptyState"),
    emptyTitle: document.getElementById("emptyTitle"),
    emptyDesc: document.getElementById("emptyDesc"),
    statusText: document.getElementById("statusText"),
    toastStack: document.getElementById("toastStack"),
    floatingTooltip: document.getElementById("floatingTooltip"),

    // 新建/编辑弹窗
    profileModal: document.getElementById("profileModal"),
    profileModalTitle: document.getElementById("profileModalTitle"),
    profileForm: document.getElementById("profileForm"),
    fieldId: document.getElementById("fieldId"),
    fieldName: document.getElementById("fieldName"),
    fieldUrl: document.getElementById("fieldUrl"),
    fieldAppMode: document.getElementById("fieldAppMode"),
    fieldDataDir: document.getElementById("fieldDataDir"),
    fieldProxy: document.getElementById("fieldProxy"),
    fieldNotes: document.getElementById("fieldNotes"),
    unlockDirBtn: document.getElementById("unlockDirBtn"),
    browseDirBtn: document.getElementById("browseDirBtn"),
    dirHint: document.getElementById("dirHint"),
    presetChips: document.getElementById("presetChips"),
    commandPreviewBox: document.getElementById("commandPreviewBox"),
    copyPreviewBtn: document.getElementById("copyPreviewBtn"),
    profileFormErrors: document.getElementById("profileFormErrors"),

    // 删除弹窗
    deleteModal: document.getElementById("deleteModal"),
    deleteProfileName: document.getElementById("deleteProfileName"),
    deleteTargetPath: document.getElementById("deleteTargetPath"),
    deleteDirCheckboxRow: document.getElementById("deleteDirCheckboxRow"),
    deleteDirCheckbox: document.getElementById("deleteDirCheckbox"),
    deleteSafetyMsg: document.getElementById("deleteSafetyMsg"),
    deleteConfirmBox: document.getElementById("deleteConfirmBox"),
    deleteConfirmExpected: document.getElementById("deleteConfirmExpected"),
    deleteConfirmInput: document.getElementById("deleteConfirmInput"),
    confirmDeleteBtn: document.getElementById("confirmDeleteBtn"),

    // 设置弹窗
    settingsModal: document.getElementById("settingsModal"),
    settingsForm: document.getElementById("settingsForm"),
    setRootDir: document.getElementById("setRootDir"),
    setEdgeExe: document.getElementById("setEdgeExe"),
    setCodexExe: document.getElementById("setCodexExe"),
    setRefreshSec: document.getElementById("setRefreshSec"),
    setTheme: document.getElementById("setTheme"),
    setConfigPath: document.getElementById("setConfigPath"),
    detectedEdgeHint: document.getElementById("detectedEdgeHint"),
    detectedCodexHint: document.getElementById("detectedCodexHint"),
    browseRootBtn: document.getElementById("browseRootBtn"),
    browseEdgeBtn: document.getElementById("browseEdgeBtn"),
    browseCodexBtn: document.getElementById("browseCodexBtn"),
    openConfigDirBtn: document.getElementById("openConfigDirBtn"),
    settingsErrors: document.getElementById("settingsErrors"),

    // Codex 工具栏与设备码弹窗
    codexDesktopBar: document.getElementById("codexDesktopBar"),
    codexDesktopDot: document.getElementById("codexDesktopDot"),
    codexDesktopLabel: document.getElementById("codexDesktopLabel"),
    codexDesktopActionBtn: document.getElementById("codexDesktopActionBtn"),
    codexModal: document.getElementById("codexModal"),
    codexModalSubtitle: document.getElementById("codexModalSubtitle"),
    codexModeTabs: document.getElementById("codexModeTabs"),
    codexCloseIconBtn: document.getElementById("codexCloseIconBtn"),
    codexStatusCard: document.getElementById("codexStatusCard"),
    codexStatusSpinner: document.getElementById("codexStatusSpinner"),
    codexStatusTitle: document.getElementById("codexStatusTitle"),
    codexStatusMessage: document.getElementById("codexStatusMessage"),
    codexCodeSection: document.getElementById("codexCodeSection"),
    codexCodeBlock: document.getElementById("codexCodeBlock"),
    codexCopiedPill: document.getElementById("codexCopiedPill"),
    codexCodeText: document.getElementById("codexCodeText"),
    codexCopyCodeBtn: document.getElementById("codexCopyCodeBtn"),
    codexUrlText: document.getElementById("codexUrlText"),
    codexCopyUrlBtn: document.getElementById("codexCopyUrlBtn"),
    codexReopenEdgeBtn: document.getElementById("codexReopenEdgeBtn"),
    codexDesktopCard: document.getElementById("codexDesktopCard"),
    codexDesktopCardTitle: document.getElementById("codexDesktopCardTitle"),
    codexDesktopCardDesc: document.getElementById("codexDesktopCardDesc"),
    codexModalRestartBtn: document.getElementById("codexModalRestartBtn"),
    codexLogBox: document.getElementById("codexLogBox"),
    codexRetryBtn: document.getElementById("codexRetryBtn"),
    codexCancelBtn: document.getElementById("codexCancelBtn"),

    // Codex 额度状态条与剪贴板导入弹窗
    codexQuotaStrip: document.getElementById("codexQuotaStrip"),
    codexStripLoginBadge: document.getElementById("codexStripLoginBadge"),
    codexStripPlanBadge: document.getElementById("codexStripPlanBadge"),
    codexStripActiveProfile: document.getElementById("codexStripActiveProfile"),
    codexStripMetrics: document.getElementById("codexStripMetrics"),
    refreshCodexQuotaBtn: document.getElementById("refreshCodexQuotaBtn"),
    usageImportModal: document.getElementById("usageImportModal"),
    usageImportSubtitle: document.getElementById("usageImportSubtitle"),
    usageModalOpenPageBtn: document.getElementById("usageModalOpenPageBtn"),
    usageReadClipboardBtn: document.getElementById("usageReadClipboardBtn"),
    usageImportTextarea: document.getElementById("usageImportTextarea"),
    usageImportError: document.getElementById("usageImportError"),
    usageImportSubmitBtn: document.getElementById("usageImportSubmitBtn"),
  };

  function api() {
    return window.pywebview && window.pywebview.api;
  }

  function escapeHtml(text) {
    return String(text || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function showToast(message, type = "info", duration = 3200) {
    const node = document.createElement("div");
    node.className = `toast ${type}`;
    node.textContent = message;
    els.toastStack.appendChild(node);
    setTimeout(() => {
      node.style.opacity = "0";
      node.style.transition = "opacity 0.2s";
      setTimeout(() => node.remove(), 220);
    }, duration);
  }

  function setStatus(message) {
    els.statusText.textContent = message;
  }

  // ---- 主题管理 ----
  const systemDarkMedia = window.matchMedia("(prefers-color-scheme: dark)");

  function applyTheme(themePref) {
    const pref = themePref || "system";
    const resolved = pref === "system" ? (systemDarkMedia.matches ? "dark" : "light") : pref;
    document.documentElement.setAttribute("data-theme", resolved);

    const labels = { system: "跟随系统", light: "浅色", dark: "深色" };
    els.themeBtn.setAttribute("data-tip", `当前主题：${labels[pref] || "跟随系统"}（点击切换）`);
  }

  systemDarkMedia.addEventListener("change", () => {
    const pref = state.data?.settings?.theme || "system";
    if (pref === "system") applyTheme("system");
  });

  async function cycleTheme() {
    const current = state.data?.settings?.theme || "system";
    const order = ["system", "light", "dark"];
    const next = order[(order.indexOf(current) + 1) % order.length];
    if (state.data?.settings) state.data.settings.theme = next;
    applyTheme(next);
    const names = { system: "跟随系统", light: "浅色模式", dark: "深色模式" };
    showToast(`已切换为${names[next]}`, "info", 1800);
    await api().set_theme(next);
  }

  // ---- 数据加载与渲染 ----
  async function loadFullState() {
    const res = await api().get_state();
    state.data = res;
    applyTheme(res.settings.theme);
    renderAll();
    restartAutoRefresh();
    startCountdownTicker();
    if (res.codex_exe) {
      refreshCodexQuota(false);
    }
  }

  function startCountdownTicker() {
    if (state.countdownTimer) clearInterval(state.countdownTimer);
    state.countdownTimer = setInterval(() => {
      if (state.data) {
        renderCodexQuotaStrip();
        renderCountsAndList();
      }
    }, 30000);
  }

  async function refreshCodexQuota(manual = false, preferProfileId = "") {
    if (!api() || state.codexQuotaBusy) return;
    state.codexQuotaBusy = true;
    els.refreshCodexQuotaBtn.disabled = true;
    els.refreshCodexQuotaBtn.classList.add("spinning");
    try {
      const res = await api().refresh_codex_quota(preferProfileId);
      if (res && res.state) {
        state.data = res.state;
        renderAll();
      }
      if (manual) {
        const q = res?.codex_quota;
        if (q?.degraded_reason) {
          showToast(`${q.status_text}（${q.degraded_reason}）`, "warn", 4200);
        } else if (res?.ok) {
          showToast(`Codex 额度已刷新：${q?.status_text || "完成"}`, "success", 2600);
        } else {
          showToast(res?.message || "刷新 Codex 额度失败", "error", 3600);
        }
      }
    } finally {
      state.codexQuotaBusy = false;
      els.refreshCodexQuotaBtn.disabled = false;
      els.refreshCodexQuotaBtn.classList.remove("spinning");
    }
  }

  function formatResetDisplay(win) {
    if (!win) return { text: "", expired: false };
    const ts = win.resets_at;
    if (typeof ts === "number" && Number.isFinite(ts) && ts > 0) {
      const nowSec = Math.floor(Date.now() / 1000);
      const dt = new Date(ts * 1000);
      const pad = (n) => String(n).padStart(2, "0");
      const nowDt = new Date();
      const sameDay = dt.toDateString() === nowDt.toDateString();
      const tomorrowDt = new Date(nowDt.getFullYear(), nowDt.getMonth(), nowDt.getDate() + 1);
      const isTomorrow = dt.toDateString() === tomorrowDt.toDateString();
      const hm = `${pad(dt.getHours())}:${pad(dt.getMinutes())}`;
      const exact = sameDay ? `今天 ${hm}` : isTomorrow ? `明天 ${hm}` : `${pad(dt.getMonth() + 1)}-${pad(dt.getDate())} ${hm}`;

      const diff = ts - nowSec;
      if (diff <= 0) {
        return { text: `已过重置时间（原定 ${exact}）`, expired: true };
      }
      const totalMins = Math.ceil(diff / 60);
      const days = Math.floor(totalMins / (24 * 60));
      const hours = Math.floor((totalMins % (24 * 60)) / 60);
      const mins = totalMins % 60;
      let rel = "";
      if (days > 0) rel = `${days}天${hours > 0 ? `${hours}小时` : ""}`;
      else if (hours > 0) rel = `${hours}小时${mins > 0 ? `${mins}分` : ""}`;
      else rel = `${Math.max(1, mins)}分钟`;
      return { text: `约 ${rel}后重置 · ${exact}`, expired: false };
    }
    if (win.reset_text) {
      return { text: win.reset_text, expired: false };
    }
    return { text: "", expired: false };
  }

  function formatRelativeAgo(isoText) {
    if (!isoText) return "";
    const ms = Date.parse(isoText);
    if (!Number.isFinite(ms)) return "";
    const diffSec = Math.max(0, Math.floor((Date.now() - ms) / 1000));
    if (diffSec < 60) return "刚刚";
    if (diffSec < 3600) return `${Math.floor(diffSec / 60)} 分钟前`;
    if (diffSec < 86400) return `${Math.floor(diffSec / 3600)} 小时前`;
    return `${Math.floor(diffSec / 86400)} 天前`;
  }

  function remainingLevelClass(rem) {
    if (rem <= 10) return "low";
    if (rem <= 30) return "mid";
    return "";
  }

  function renderCodexQuotaStrip() {
    const d = state.data;
    if (!d || (!d.codex_exe && !d.codex_quota)) {
      els.codexQuotaStrip.classList.add("hidden");
      return;
    }
    els.codexQuotaStrip.classList.remove("hidden");

    const q = d.codex_quota;
    if (!q) {
      els.codexStripLoginBadge.className = "quota-strip-badge";
      els.codexStripLoginBadge.textContent = state.codexQuotaBusy ? "正在查询 Codex 额度…" : "Codex CLI 已就绪";
      els.codexStripPlanBadge.classList.add("hidden");
      els.codexStripActiveProfile.textContent = "";
      els.codexStripMetrics.textContent = "点击右侧「刷新额度」获取当前账号限额与重置时间";
      return;
    }

    if (q.logged_in) {
      els.codexStripLoginBadge.className = `quota-strip-badge ${q.mode === "status_only" ? "warn" : "ok"}`;
      els.codexStripLoginBadge.textContent = q.status_text || "Codex 已登录";
    } else {
      els.codexStripLoginBadge.className = "quota-strip-badge warn";
      els.codexStripLoginBadge.textContent = q.status_text || "Codex 未登录";
    }

    if (q.plan_type) {
      els.codexStripPlanBadge.textContent = q.plan_type.toUpperCase();
      els.codexStripPlanBadge.classList.remove("hidden");
    } else {
      els.codexStripPlanBadge.classList.add("hidden");
    }

    const matchedProf = (d.profiles || []).find((p) => p.is_active_codex);
    if (q.logged_in) {
      if (matchedProf) {
        els.codexStripActiveProfile.textContent = `生效配置：${matchedProf.name}`;
      } else {
        els.codexStripActiveProfile.textContent = "未关联到配置卡片（可点对应卡片的绑定按钮）";
      }
    } else {
      els.codexStripActiveProfile.textContent = "";
    }

    const snap = q.snapshot;
    const parts = [];
    if (snap?.primary && snap.primary.used_percent !== null && snap.primary.used_percent !== undefined) {
      const rem = Math.max(0, Math.round(100 - snap.primary.used_percent));
      const rst = formatResetDisplay(snap.primary);
      parts.push(`5h 剩余 ${rem}%${rst.text ? ` (${rst.text})` : ""}`);
    }
    if (snap?.secondary && snap.secondary.used_percent !== null && snap.secondary.used_percent !== undefined) {
      const rem = Math.max(0, Math.round(100 - snap.secondary.used_percent));
      const rst = formatResetDisplay(snap.secondary);
      parts.push(`周剩余 ${rem}%${rst.text ? ` (${rst.text})` : ""}`);
    }
    if (!parts.length && q.degraded_reason) {
      parts.push(q.degraded_reason);
    }
    els.codexStripMetrics.textContent = parts.join("  ·  ");
  }

  function restartAutoRefresh() {
    if (state.refreshTimer) {
      clearInterval(state.refreshTimer);
      state.refreshTimer = null;
    }
    const sec = Number(state.data?.settings?.auto_refresh_seconds ?? 3);
    if (sec > 0) {
      state.refreshTimer = setInterval(() => refreshStatuses(false), sec * 1000);
    }
  }

  async function refreshStatuses(manual = false) {
    if (!api() || state.refreshInFlight || !state.data) return;
    state.refreshInFlight = true;
    if (manual) els.refreshBtn.classList.add("spinning");
    try {
      const res = await api().refresh_statuses();
      if (res && res.ok && res.statuses && state.data) {
        for (const prof of state.data.profiles) {
          if (res.statuses[prof.id]) {
            prof.runtime = res.statuses[prof.id];
          }
        }
        if (res.codex_desktop) {
          state.data.codex_desktop = res.codex_desktop;
          renderCodexDesktopBar();
        }
        renderCountsAndList();
        if (manual) {
          const running = state.data.profiles.filter((p) => p.runtime?.running).length;
          setStatus(`状态已刷新：当前 ${running} 个配置运行中`);
          showToast(`状态已刷新（${running} 个运行中）`, "info", 1800);
        }
      }
    } finally {
      state.refreshInFlight = false;
      els.refreshBtn.classList.remove("spinning");
    }
  }

  function renderAll() {
    if (!state.data) return;
    const d = state.data;
    els.versionPill.textContent = `v${d.version}`;
    els.rootPathText.textContent = d.settings.profiles_root;

    if (d.edge_exe) {
      els.edgeStatusText.textContent = "Edge 已就绪";
      els.edgeStatusText.style.color = "";
    } else {
      els.edgeStatusText.textContent = "未检测到 Edge（请前往设置指定）";
      els.edgeStatusText.style.color = "var(--danger)";
    }

    const warnings = [];
    if (d.load_warning) warnings.push(d.load_warning);
    if (!d.edge_exe) warnings.push("未自动检测到 Microsoft Edge 可执行文件，请点击右上角「设置」手动指定 msedge.exe 路径。");
    if (warnings.length) {
      els.bannerWarning.textContent = warnings.join("  |  ");
      els.bannerWarning.classList.remove("hidden");
    } else {
      els.bannerWarning.classList.add("hidden");
    }

    updateViewButtons();
    renderCodexDesktopBar();
    renderCodexQuotaStrip();
    renderCountsAndList();
  }

  function renderCodexDesktopBar() {
    const dt = state.data?.codex_desktop;
    if (!dt || !dt.installed) {
      els.codexDesktopBar.classList.add("hidden");
      return;
    }
    els.codexDesktopBar.classList.remove("hidden");
    els.codexDesktopDot.classList.toggle("running", Boolean(dt.running));
    if (dt.running) {
      els.codexDesktopLabel.textContent = "Codex 桌面端运行中";
      els.codexDesktopActionBtn.textContent = state.codexRestartBusy ? "重启中…" : "正常重启";
    } else {
      els.codexDesktopLabel.textContent = "Codex 桌面端未运行";
      els.codexDesktopActionBtn.textContent = state.codexRestartBusy ? "启动中…" : "打开";
    }
    els.codexDesktopActionBtn.disabled = state.codexRestartBusy;
  }

  function updateViewButtons() {
    const isList = state.viewMode === "list";
    els.viewCardsBtn.classList.toggle("active", !isList);
    els.viewListBtn.classList.toggle("active", isList);
    els.profilesContainer.classList.toggle("list-view", isList);
  }

  function getFilteredProfiles() {
    const profiles = state.data?.profiles || [];
    const kw = state.search.trim().toLowerCase();
    return profiles.filter((p) => {
      if (state.filter === "running" && !p.runtime?.running) return false;
      if (state.filter === "app" && !p.app_mode) return false;
      if (state.filter === "proxy" && !p.proxy) return false;
      if (kw) {
        const blob = `${p.name}\n${p.notes}\n${p.startup_url}\n${p.proxy}\n${p.data_dir}`.toLowerCase();
        if (!blob.includes(kw)) return false;
      }
      return true;
    });
  }

  function statusBadgeHtml(rt) {
    if (rt?.running && rt.window_count > 0) {
      return `<span class="status-badge running"><span class="status-dot"></span>${escapeHtml(rt.label)}</span>`;
    }
    if (rt?.running) {
      return `<span class="status-badge background"><span class="status-dot"></span>${escapeHtml(rt.label)}</span>`;
    }
    return `<span class="status-badge stopped"><span class="status-dot"></span>未运行</span>`;
  }

  function renderQuotaRow(label, win) {
    if (!win) return "";
    const hasPct = win.used_percent !== null && win.used_percent !== undefined;
    const rem = hasPct ? Math.max(0, Math.min(100, Math.round(100 - win.used_percent))) : null;
    const rst = formatResetDisplay(win);
    const barCls = rem !== null ? remainingLevelClass(rem) : "";
    const pctText = rem !== null ? `剩余 ${rem}%` : "未记录百分比";
    return `
      <div class="quota-row">
        <div class="quota-row-top">
          <span class="quota-row-label">${label} · ${pctText}</span>
          <span class="quota-row-reset ${rst.expired ? "expired" : ""}" title="${escapeHtml(rst.text)}">${escapeHtml(rst.text || "")}</span>
        </div>
        ${rem !== null ? `<div class="quota-bar-track"><div class="quota-bar-fill ${barCls}" style="width:${rem}%"></div></div>` : ""}
      </div>
    `;
  }

  function renderQuotaPanel(p) {
    const snap = p.quota_snapshot;
    if (!snap || (!snap.primary && !snap.secondary && !snap.plan_type)) return "";
    const srcMap = { "app-server": "CLI 查询", clipboard: "剪贴板导入", "login-status": "仅状态" };
    const srcLabel = srcMap[snap.source] || "本地快照";
    const ago = formatRelativeAgo(snap.updated_at);
    const planTag = snap.plan_type
      ? `<span class="quota-plan-tag">${escapeHtml(snap.plan_type)}</span>`
      : "";
    return `
      <div class="quota-panel">
        <div class="quota-panel-head">
          <div class="quota-panel-head-left">
            ${planTag}
            <span>${escapeHtml(srcLabel)}</span>
          </div>
          <span>${escapeHtml(ago ? `更新于 ${ago}` : "")}</span>
        </div>
        ${renderQuotaRow("5h 额度", snap.primary)}
        ${renderQuotaRow("周额度", snap.secondary)}
      </div>
    `;
  }

  function renderListQuotaPills(p) {
    const snap = p.quota_snapshot;
    if (!snap) return "";
    const pills = [];
    if (snap.primary && snap.primary.used_percent !== null && snap.primary.used_percent !== undefined) {
      const rem = Math.max(0, Math.round(100 - snap.primary.used_percent));
      const rst = formatResetDisplay(snap.primary);
      pills.push(`<span class="quota-inline-pill ${remainingLevelClass(rem)}" title="5h ${escapeHtml(rst.text)}">5h ${rem}%${rst.expired ? " · 已过重置" : ""}</span>`);
    }
    if (snap.secondary && snap.secondary.used_percent !== null && snap.secondary.used_percent !== undefined) {
      const rem = Math.max(0, Math.round(100 - snap.secondary.used_percent));
      const rst = formatResetDisplay(snap.secondary);
      pills.push(`<span class="quota-inline-pill ${remainingLevelClass(rem)}" title="周 ${escapeHtml(rst.text)}">周 ${rem}%${rst.expired ? " · 已过重置" : ""}</span>`);
    }
    return pills.join("");
  }

  function renderProfileCard(p) {
    const rt = p.runtime || {};
    const running = Boolean(rt.running);
    const activeCodex = Boolean(p.is_active_codex);
    const activePill = activeCodex ? `<span class="active-codex-pill">⚡ 当前 Codex 生效</span>` : "";
    const modeTag = p.app_mode
      ? `<span class="tag tag-accent">--app 应用模式</span>`
      : `<span class="tag">常规窗口</span>`;
    const proxyTag = p.proxy
      ? `<span class="tag tag-proxy" title="${escapeHtml(p.proxy)}">代理: ${escapeHtml(p.proxy)}</span>`
      : "";
    const dirBadge = rt.dir_exists ? "" : `<span class="tag">待创建目录</span>`;

    const closeBtn = running
      ? `<button class="btn btn-warn-soft btn-sm" data-action="close" data-id="${p.id}" title="发送 WM_CLOSE 正常关闭窗口，不强杀">正常关闭</button>`
      : "";

    if (state.viewMode === "list") {
      return `
        <article class="profile-card ${running ? "is-running" : ""} ${activeCodex ? "is-active-codex" : ""}" data-card-id="${p.id}">
          <div class="list-main">
            ${statusBadgeHtml(rt)}
            <div class="list-info">
              <div class="list-top">
                <span class="card-title">${escapeHtml(p.name)}</span>
                ${activePill}
                ${modeTag}
                ${renderListQuotaPills(p)}
                ${proxyTag}
                ${dirBadge}
              </div>
              <div class="list-sub">
                ${escapeHtml(p.startup_url || "Edge 默认页")}
                ${p.notes ? ` · ${escapeHtml(p.notes)}` : ""}
                · <span class="mono">${escapeHtml(p.data_dir)}</span>
              </div>
            </div>
          </div>
          <div class="card-actions-right">
            <button class="btn btn-primary btn-sm" data-action="launch" data-id="${p.id}">启动</button>
            <button class="btn btn-codex btn-sm" data-action="codex-login" data-id="${p.id}" data-tip="用此隔离 Edge 登录 Codex（默认浏览器 OAuth，支持切换设备码）">登录 Codex</button>
            <button class="btn btn-subtle btn-sm" data-action="usage-page" data-id="${p.id}" title="在此隔离 Edge 打开 chatgpt.com/codex/settings/usage 查看额度">查额度</button>
            ${closeBtn}
            <div class="card-tools-group">${renderUtilityIcons(p)}${renderManageIcons(p.id)}</div>
          </div>
        </article>
      `;
    }

    return `
      <article class="profile-card ${running ? "is-running" : ""} ${activeCodex ? "is-active-codex" : ""}" data-card-id="${p.id}">
        <div class="card-head">
          <div class="card-title-wrap">
            <h3 class="card-title" title="${escapeHtml(p.name)}">${escapeHtml(p.name)}</h3>
            <div class="card-notes" title="${escapeHtml(p.notes || "")}">${escapeHtml(p.notes || "暂无备注")}</div>
          </div>
          ${statusBadgeHtml(rt)}
        </div>

        <div class="card-tags">
          ${activePill}
          ${modeTag}
          ${proxyTag}
          ${dirBadge}
        </div>

        ${renderQuotaPanel(p)}

        <div class="card-meta">
          <div class="meta-row">
            <span class="meta-label">网址</span>
            <span class="meta-value" title="${escapeHtml(p.startup_url || "Edge 默认页")}">${escapeHtml(p.startup_url || "Edge 默认页")}</span>
          </div>
          <div class="meta-row">
            <span class="meta-label">目录</span>
            <span class="meta-value mono" title="${escapeHtml(p.data_dir)}">${escapeHtml(p.data_dir)}</span>
          </div>
        </div>

        <div class="card-actions">
          <div class="card-actions-primary">
            <button class="btn btn-primary btn-sm" data-action="launch" data-id="${p.id}">
              <svg class="icon-xs" viewBox="0 0 20 20" fill="currentColor"><path d="M6.5 4.2a1 1 0 0 1 1.52-.85l8.4 5.8a1 1 0 0 1 0 1.7l-8.4 5.8A1 1 0 0 1 6.5 15.8V4.2Z"/></svg>
              <span>${running ? "打开" : "启动"}</span>
            </button>
            <button class="btn btn-codex btn-sm" data-action="codex-login" data-id="${p.id}" data-tip="用此隔离 Edge 登录 Codex（默认浏览器 OAuth，支持切换设备码）">登录 Codex</button>
            <button class="btn btn-subtle btn-sm" data-action="usage-page" data-id="${p.id}" title="用此隔离 Edge 打开 Codex Usage 页面查额度">查额度</button>
            ${closeBtn}
          </div>
          <div class="card-actions-tools">
            <div class="card-tools-group">${renderUtilityIcons(p)}</div>
            <div class="card-tools-group">${renderManageIcons(p.id)}</div>
          </div>
        </div>
      </article>
    `;
  }

  function renderUtilityIcons(p) {
    const id = p.id;
    const bindBtn = !p.is_active_codex && state.data?.codex_quota?.logged_in
      ? `<button class="btn btn-ghost btn-icon-sm" data-action="bind-codex" data-id="${id}" data-tip="关联为当前生效 Codex 账号">
           <svg class="icon-sm" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.7">
             <path d="M10.8 3.2 5.2 10.6h4.4l-.4 6.2 5.6-7.4h-4.4l.4-6.2Z" stroke-linejoin="round" />
           </svg>
         </button>`
      : "";
    return `
      <button class="btn btn-ghost btn-icon-sm" data-action="import-usage" data-id="${id}" data-tip="从剪贴板导入 Usage 额度快照">
        <svg class="icon-sm" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.7">
          <path d="M7.5 3.5h5a1 1 0 0 1 1 1v1h-7v-1a1 1 0 0 1 1-1Z" />
          <path d="M6.5 4.8H5.3A1.8 1.8 0 0 0 3.5 6.6v8.6A1.8 1.8 0 0 0 5.3 17h9.4a1.8 1.8 0 0 0 1.8-1.8V6.6a1.8 1.8 0 0 0-1.8-1.8h-1.2" />
          <path d="M7 11.2 9.1 13.3 13.4 9" stroke-linecap="round" stroke-linejoin="round" />
        </svg>
      </button>
      ${bindBtn}
      <button class="btn btn-ghost btn-icon-sm" data-action="open-dir" data-id="${id}" data-tip="打开数据目录">
        <svg class="icon-sm" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.7">
          <path d="M2.8 6.2A1.8 1.8 0 0 1 4.6 4.4h3.5l1.7 1.8h5.6a1.8 1.8 0 0 1 1.8 1.8v6.2a1.8 1.8 0 0 1-1.8 1.8H4.6a1.8 1.8 0 0 1-1.8-1.8V6.2Z" />
        </svg>
      </button>
      <button class="btn btn-ghost btn-icon-sm" data-action="shortcut" data-id="${id}" data-tip="生成桌面快捷方式">
        <svg class="icon-sm" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.7">
          <path d="M11 4h5v5M16 4l-7.5 7.5" stroke-linecap="round" stroke-linejoin="round" />
          <path d="M15 11.5v3.2a1.8 1.8 0 0 1-1.8 1.8H5.3a1.8 1.8 0 0 1-1.8-1.8V6.8A1.8 1.8 0 0 1 5.3 5h3.2" stroke-linecap="round" />
        </svg>
      </button>
      <button class="btn btn-ghost btn-icon-sm" data-action="copy-cmd" data-id="${id}" data-tip="复制启动命令">
        <svg class="icon-sm" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.7">
          <rect x="7" y="7" width="9.5" height="9.5" rx="2" />
          <path d="M13 7V5.3A1.8 1.8 0 0 0 11.2 3.5H5.3A1.8 1.8 0 0 0 3.5 5.3v5.9A1.8 1.8 0 0 0 5.3 13H7" />
        </svg>
      </button>
    `;
  }

  function renderManageIcons(id) {
    return `
      <button class="btn btn-ghost btn-icon-sm" data-action="edit" data-id="${id}" data-tip="编辑配置">
        <svg class="icon-sm" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.7">
          <path d="M13.6 3.7a1.8 1.8 0 0 1 2.55 2.55l-8.4 8.4-3.45.9.9-3.45 8.4-8.4Z" stroke-linejoin="round" />
        </svg>
      </button>
      <button class="btn btn-ghost btn-icon-sm" data-action="duplicate" data-id="${id}" data-tip="复制一份配置（分配新目录）">
        <svg class="icon-sm" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.7">
          <rect x="4" y="4" width="8.5" height="8.5" rx="1.8" />
          <path d="M10.5 16h3.7a1.8 1.8 0 0 0 1.8-1.8v-3.7M13.5 13.5v-3M12 12h3" stroke-linecap="round" />
        </svg>
      </button>
      <button class="btn btn-ghost btn-icon-sm" data-action="delete" data-id="${id}" data-tip="删除配置">
        <svg class="icon-sm" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.7">
          <path d="M4.5 6h11M8 6V4.5A1 1 0 0 1 9 3.5h2a1 1 0 0 1 1 1V6m-6.2 0 .6 9.2a1.5 1.5 0 0 0 1.5 1.3h4.2a1.5 1.5 0 0 0 1.5-1.3L14.2 6" stroke-linecap="round" stroke-linejoin="round" />
        </svg>
      </button>
    `;
  }

  function renderCountsAndList() {
    const profiles = state.data?.profiles || [];
    els.countAll.textContent = String(profiles.length);
    els.countRunning.textContent = String(profiles.filter((p) => p.runtime?.running).length);
    els.countApp.textContent = String(profiles.filter((p) => p.app_mode).length);
    els.countProxy.textContent = String(profiles.filter((p) => Boolean(p.proxy)).length);

    const filtered = getFilteredProfiles();
    if (filtered.length === 0) {
      els.profilesContainer.innerHTML = "";
      els.emptyState.classList.remove("hidden");
      if (profiles.length === 0) {
        els.emptyTitle.textContent = "还没有 Edge 隔离配置";
        els.emptyDesc.textContent = "为不同的 AI 订阅账号（如 ChatGPT Plus 主号、Claude Pro、Gemini）建立相互隔离的浏览器环境，一键启动、互不串号。";
        els.emptyAddBtn.classList.remove("hidden");
      } else {
        els.emptyTitle.textContent = "没有匹配的配置";
        els.emptyDesc.textContent = "尝试清空搜索关键字或切换上方筛选条件。";
        els.emptyAddBtn.classList.add("hidden");
      }
      return;
    }

    els.emptyState.classList.add("hidden");
    els.profilesContainer.innerHTML = filtered.map(renderProfileCard).join("");
  }

  // ---- 卡片操作 ----
  function findProfile(id) {
    return (state.data?.profiles || []).find((p) => p.id === id) || null;
  }

  async function handleCardAction(action, id) {
    const prof = findProfile(id);
    if (!prof) return;

    if (action === "launch") {
      const res = await api().launch_profile(id);
      if (res.ok) {
        showToast(res.message, "success");
        setStatus(res.message);
        setTimeout(() => refreshStatuses(false), 900);
      } else {
        showToast(res.message, "error", 4500);
      }
      return;
    }

    if (action === "close") {
      const res = await api().close_profile(id);
      setStatus(res.message);
      if (res.status === "no_window") {
        showToast(res.message, "warn", 5200);
        await refreshStatuses(false);
        return;
      }
      if (res.status === "not_running") {
        showToast(res.message, "info");
        await refreshStatuses(false);
        return;
      }
      showToast(res.message, "info", 2600);
      pollGracefulExit(id, prof.name, 10);
      return;
    }

    if (action === "open-dir") {
      const res = await api().open_profile_dir(id);
      showToast(res.message, res.ok ? "success" : "error");
      if (res.ok) setTimeout(() => refreshStatuses(false), 300);
      return;
    }

    if (action === "shortcut") {
      const res = await api().create_shortcut(id);
      showToast(res.message, res.ok ? "success" : "error", 4000);
      if (res.ok) setStatus(res.message);
      return;
    }

    if (action === "copy-cmd") {
      const res = await api().copy_to_clipboard(prof.command_preview || "");
      showToast(res.ok ? `已复制「${prof.name}」启动命令` : res.message, res.ok ? "success" : "error");
      return;
    }

    if (action === "edit") {
      openProfileModal(prof);
      return;
    }

    if (action === "duplicate") {
      const res = await api().duplicate_profile(id);
      if (res.ok) {
        state.data = res.state;
        renderAll();
        showToast(res.message, "success");
      } else {
        showToast(res.message, "error");
      }
      return;
    }

    if (action === "delete") {
      await openDeleteModal(prof);
      return;
    }

    if (action === "codex-login") {
      await startCodexDeviceLogin(prof);
      return;
    }

    if (action === "usage-page") {
      const res = await api().open_usage_page(id);
      showToast(res.message, res.ok ? "info" : "error", 4800);
      if (res.ok) setStatus(res.message);
      return;
    }

    if (action === "import-usage") {
      await handleQuickImportUsage(prof);
      return;
    }

    if (action === "bind-codex") {
      const res = await api().bind_active_codex_profile(id);
      if (res.ok && res.state) {
        state.data = res.state;
        renderAll();
        showToast(res.message, "success", 3200);
      } else {
        showToast(res.message || "关联失败", "error");
      }
    }
  }

  async function handleQuickImportUsage(prof) {
    const res = await api().import_usage_from_clipboard(prof.id, "");
    if (res && res.ok) {
      if (res.state) {
        state.data = res.state;
        renderAll();
      }
      showToast(res.message, "success", 3800);
      setStatus(res.message);
      return;
    }
    // 剪贴板为空或无法直接识别时，打开可视化粘贴弹窗引导
    await openUsageImportModal(prof, res?.message || "");
  }

  async function openUsageImportModal(prof, initialError = "") {
    state.usageImportProfileId = prof.id;
    els.usageImportSubtitle.textContent = `目标配置：「${prof.name}」 · 仅解析你手动复制的文本，不读取 Edge 内部数据`;
    els.usageImportTextarea.value = "";
    const clip = await api().read_clipboard_text();
    if (clip?.ok && clip.text) {
      els.usageImportTextarea.value = clip.text;
    }
    if (initialError) {
      els.usageImportError.textContent = initialError;
      els.usageImportError.classList.remove("hidden");
    } else {
      els.usageImportError.classList.add("hidden");
      els.usageImportError.textContent = "";
    }
    els.usageImportModal.classList.remove("hidden");
    els.usageImportTextarea.focus();
  }

  // ---- Codex 设备码登录与桌面端重启 ----
  function stopCodexPoll() {
    if (state.codexPollTimer) {
      clearInterval(state.codexPollTimer);
      state.codexPollTimer = null;
    }
  }

  function syncCodexModeTabs(method) {
    state.codexMethod = method === "device" ? "device" : "browser";
    for (const tab of els.codexModeTabs.querySelectorAll(".mode-tab")) {
      tab.classList.toggle("active", tab.dataset.codexMode === state.codexMethod);
    }
  }

  async function startCodexDeviceLogin(prof, method = "browser") {
    stopCodexPoll();
    state.codexProfileId = prof.id;
    state.codexSessionId = "";
    syncCodexModeTabs(method);

    const isDevice = state.codexMethod === "device";
    els.codexModalSubtitle.textContent = `使用「${prof.name}」隔离 Edge 完成授权 · 原有 .codex 工作环境与配置保持不变`;
    els.codexCodeSection.classList.add("hidden");
    els.codexDesktopCard.classList.add("hidden");
    els.codexLogBox.classList.add("hidden");
    els.codexRetryBtn.classList.add("hidden");
    els.codexStatusCard.className = "codex-status-card starting";
    els.codexStatusSpinner.classList.remove("hidden");
    els.codexStatusTitle.textContent = isDevice ? "正在获取一次性设备码…" : "正在创建官方 OAuth 授权链接…";
    els.codexStatusMessage.textContent = isDevice
      ? "正在调用本机 codex login --device-auth…"
      : "正在通过官方 codex app-server 创建浏览器 OAuth 授权…";
    els.codexCancelBtn.textContent = "取消登录";
    els.codexModal.classList.remove("hidden");

    const res = await api().start_codex_device_login(prof.id, state.codexMethod);
    if (!res || !res.ok) {
      els.codexStatusCard.className = "codex-status-card failed";
      els.codexStatusSpinner.classList.add("hidden");
      els.codexStatusTitle.textContent = "无法启动 Codex 登录";
      els.codexStatusMessage.textContent = res?.message || res?.session?.message || "未知错误";
      els.codexCancelBtn.textContent = "关闭";
      els.codexRetryBtn.classList.remove("hidden");
      return;
    }

    state.codexSessionId = res.session.session_id;
    renderCodexSession(res.session);
    state.codexPollTimer = setInterval(pollCodexLogin, 600);
  }

  async function pollCodexLogin() {
    if (!state.codexSessionId) {
      stopCodexPoll();
      return;
    }
    const res = await api().get_codex_login_status(state.codexSessionId);
    if (!res || !res.ok || !res.session) {
      stopCodexPoll();
      return;
    }
    renderCodexSession(res.session);
    if (["succeeded", "failed", "cancelled"].includes(res.session.status)) {
      stopCodexPoll();
      if (res.session.status === "succeeded") {
        showToast(`Codex 已切换登录至「${res.session.profile_name}」`, "success", 4200);
        setStatus(res.session.message);
        refreshCodexQuota(false, res.session.profile_id);
      }
      refreshStatuses(false);
    }
  }

  function renderCodexSession(sess) {
    const st = sess.status;
    const isDevice = sess.method === "device";
    els.codexStatusCard.className = `codex-status-card ${st}`;
    els.codexStatusMessage.textContent = sess.message || "";

    const active = st === "starting" || st === "awaiting_auth";
    els.codexStatusSpinner.classList.toggle("hidden", !active);

    const titles = {
      starting: isDevice ? "正在获取一次性设备码…" : "正在创建官方 OAuth 授权链接…",
      awaiting_auth: isDevice ? "等待在隔离 Edge 中粘贴设备码…" : "等待在隔离 Edge 中点击授权…",
      succeeded: "Codex 登录授权成功",
      failed: "Codex 登录未完成",
      cancelled: "已取消登录",
    };
    els.codexStatusTitle.textContent = titles[st] || st;
    els.codexCancelBtn.textContent = active ? "取消登录" : "关闭";
    els.codexRetryBtn.classList.toggle("hidden", active);

    if (sess.user_code || sess.verification_url) {
      els.codexCodeSection.classList.remove("hidden");
      els.codexCodeBlock.classList.toggle("hidden", !isDevice || !sess.user_code);
      els.codexCodeText.textContent = sess.user_code || "----";
      els.codexCopiedPill.classList.toggle("hidden", !sess.code_copied);
      els.codexUrlText.textContent = sess.verification_url || "";
      els.codexUrlText.title = sess.verification_url || "";
    }

    if (st === "succeeded") {
      const dt = sess.desktop || state.data?.codex_desktop;
      if (dt && dt.installed) {
        els.codexDesktopCard.classList.remove("hidden");
        if (dt.running) {
          els.codexDesktopCardTitle.textContent = "Codex 桌面端正在运行";
          els.codexDesktopCardDesc.textContent = "建议立即正常重启 Codex 桌面端以加载新账号登录态（通过 WM_CLOSE 正常关闭再启动，绝不强杀进程）。";
          els.codexModalRestartBtn.textContent = state.codexRestartBusy ? "正在重启 Codex…" : "正常重启 Codex 桌面端";
        } else {
          els.codexDesktopCardTitle.textContent = "Codex 桌面端当前未运行";
          els.codexDesktopCardDesc.textContent = "可直接启动 Codex 桌面端以使用刚刚授权的新账号。";
          els.codexModalRestartBtn.textContent = state.codexRestartBusy ? "正在启动 Codex…" : "打开 Codex 桌面端";
        }
        els.codexModalRestartBtn.disabled = state.codexRestartBusy;
      } else {
        els.codexDesktopCard.classList.add("hidden");
      }
    } else {
      els.codexDesktopCard.classList.add("hidden");
    }

    if (st === "failed" && sess.output_excerpt) {
      els.codexLogBox.textContent = sess.output_excerpt;
      els.codexLogBox.classList.remove("hidden");
    } else {
      els.codexLogBox.classList.add("hidden");
    }
  }

  async function closeCodexModal() {
    const active = Boolean(state.codexPollTimer);
    stopCodexPoll();
    if (active) {
      await api().cancel_codex_device_login();
    }
    state.codexSessionId = "";
    els.codexModal.classList.add("hidden");
  }

  async function triggerCodexDesktopRestart() {
    if (state.codexRestartBusy) return;
    state.codexRestartBusy = true;
    renderCodexDesktopBar();
    els.codexModalRestartBtn.disabled = true;
    els.codexModalRestartBtn.textContent = "正在正常重启 Codex…";
    try {
      const res = await api().restart_codex_desktop_app();
      if (res.desktop && state.data) {
        state.data.codex_desktop = res.desktop;
      }
      showToast(res.message, res.ok ? "success" : "warn", 4800);
      setStatus(res.message);
      setTimeout(() => refreshStatuses(false), 1200);
    } finally {
      state.codexRestartBusy = false;
      renderCodexDesktopBar();
      if (!els.codexDesktopCard.classList.contains("hidden") && state.data?.codex_desktop) {
        els.codexModalRestartBtn.disabled = false;
        els.codexModalRestartBtn.textContent = state.data.codex_desktop.running
          ? "正常重启 Codex 桌面端"
          : "打开 Codex 桌面端";
      }
    }
  }

  function pollGracefulExit(id, name, left) {
    setTimeout(async () => {
      await refreshStatuses(false);
      const prof = findProfile(id);
      if (!prof || !prof.runtime?.running) {
        showToast(`配置「${name}」已正常关闭`, "success");
        setStatus(`配置「${name}」已正常关闭`);
        return;
      }
      if (left > 1) {
        pollGracefulExit(id, name, left - 1);
      } else {
        const msg = `已向「${name}」发送正常关闭请求，但 Edge 仍在运行（可能有未保存提示或后台扩展运行，未执行强杀）`;
        showToast(msg, "warn", 5500);
        setStatus(msg);
      }
    }, 500);
  }

  // ---- 新建 / 编辑配置弹窗 ----
  async function openProfileModal(editing = null) {
    state.editingProfile = editing;
    state.dirManuallyEdited = Boolean(editing);
    state.dirUnlocked = !editing;

    els.profileFormErrors.classList.add("hidden");
    els.profileFormErrors.textContent = "";

    if (editing) {
      els.profileModalTitle.textContent = "编辑配置";
      els.fieldId.value = editing.id;
      els.fieldName.value = editing.name;
      els.fieldUrl.value = editing.startup_url || "";
      els.fieldAppMode.checked = Boolean(editing.app_mode);
      els.fieldDataDir.value = editing.data_dir;
      els.fieldDataDir.readOnly = true;
      els.browseDirBtn.disabled = true;
      els.unlockDirBtn.classList.remove("hidden");
      els.dirHint.textContent = "已锁定路径以防误改导致找不到原登录态；如需更改请点右上角「解锁修改路径」（不会自动迁移原文件）。";
      els.fieldProxy.value = editing.proxy || "";
      els.fieldNotes.value = editing.notes || "";
    } else {
      els.profileModalTitle.textContent = "新建 Edge 配置";
      els.fieldId.value = "";
      els.fieldName.value = "";
      els.fieldUrl.value = "";
      els.fieldAppMode.checked = false;
      els.fieldDataDir.readOnly = false;
      els.browseDirBtn.disabled = false;
      els.unlockDirBtn.classList.add("hidden");
      els.dirHint.textContent = `默认创建在 ${state.data?.settings?.profiles_root || "D:\\Edge-Profiles"} 下，随配置名称自动生成独立子目录。`;
      els.fieldProxy.value = "";
      els.fieldNotes.value = "";
      const suggested = await api().suggest_dir("", "");
      els.fieldDataDir.value = suggested.data_dir || "";
    }

    els.profileModal.classList.remove("hidden");
    await updateCommandPreview();
    els.fieldName.focus();
  }

  let previewDebounce = null;
  function schedulePreviewUpdate() {
    clearTimeout(previewDebounce);
    previewDebounce = setTimeout(updateCommandPreview, 80);
  }

  async function updateCommandPreview() {
    if (!api()) return;
    const res = await api().preview_command({
      name: els.fieldName.value,
      data_dir: els.fieldDataDir.value,
      startup_url: els.fieldUrl.value,
      app_mode: els.fieldAppMode.checked,
      proxy: els.fieldProxy.value,
      notes: els.fieldNotes.value,
    });
    if (res && res.ok) {
      els.commandPreviewBox.textContent = res.command;
    }
  }

  let suggestDebounce = null;
  function onProfileNameInput() {
    if (!state.editingProfile && !state.dirManuallyEdited) {
      clearTimeout(suggestDebounce);
      suggestDebounce = setTimeout(async () => {
        const res = await api().suggest_dir(els.fieldName.value, "");
        if (!state.dirManuallyEdited && res?.ok) {
          els.fieldDataDir.value = res.data_dir;
          await updateCommandPreview();
        }
      }, 90);
    }
    schedulePreviewUpdate();
  }

  async function onSubmitProfileForm(event) {
    event.preventDefault();
    const payload = {
      id: els.fieldId.value.trim(),
      name: els.fieldName.value.trim(),
      data_dir: els.fieldDataDir.value.trim(),
      startup_url: els.fieldUrl.value.trim(),
      app_mode: els.fieldAppMode.checked,
      proxy: els.fieldProxy.value.trim(),
      notes: els.fieldNotes.value.trim(),
    };
    const res = await api().save_profile(payload);
    if (!res.ok) {
      els.profileFormErrors.textContent = (res.errors || [res.message || "保存失败"]).join("\n");
      els.profileFormErrors.classList.remove("hidden");
      return;
    }
    state.data = res.state;
    closeModal("profileModal");
    renderAll();
    showToast(res.message, "success");
    setStatus(res.message);
  }

  // ---- 安全删除弹窗 ----
  async function openDeleteModal(prof) {
    state.deleteTarget = prof;
    const safety = await api().check_delete_safety(prof.id);
    if (!safety || !safety.ok) {
      showToast(safety?.message || "无法校验删除目录", "error");
      return;
    }
    state.deleteSafety = safety;

    els.deleteProfileName.textContent = `「${prof.name}」`;
    els.deleteTargetPath.textContent = safety.normalized_target || prof.data_dir;
    els.deleteDirCheckbox.checked = false;
    els.deleteConfirmInput.value = "";
    els.deleteConfirmExpected.textContent = `「${prof.name}」`;
    els.deleteConfirmBox.classList.add("hidden");

    if (safety.allowed) {
      els.deleteDirCheckbox.disabled = false;
      els.deleteDirCheckboxRow.classList.remove("disabled");
      const countText = safety.truncated_scan
        ? `超过 ${safety.file_count} 个文件`
        : `约 ${safety.file_count} 个文件`;
      els.deleteSafetyMsg.textContent = `安全校验通过（${countText}，大小 ${safety.size_text}）。勾选后将移入 Windows 回收站，可手动恢复。`;
      els.deleteSafetyMsg.className = "safety-msg ok";
    } else {
      els.deleteDirCheckbox.disabled = true;
      els.deleteDirCheckboxRow.classList.add("disabled");
      els.deleteSafetyMsg.textContent = `安全提示：${safety.reason}`;
      els.deleteSafetyMsg.className = safety.exists ? "safety-msg warn" : "safety-msg";
    }

    syncDeleteConfirmButton();
    els.deleteModal.classList.remove("hidden");
  }

  function syncDeleteConfirmButton() {
    const wantDir = els.deleteDirCheckbox.checked;
    if (!wantDir) {
      els.deleteConfirmBox.classList.add("hidden");
      els.confirmDeleteBtn.textContent = "仅删除配置记录";
      els.confirmDeleteBtn.disabled = false;
      return;
    }
    els.deleteConfirmBox.classList.remove("hidden");
    els.confirmDeleteBtn.textContent = "删除配置并移入回收站";
    const expected = state.deleteTarget?.name || "";
    els.confirmDeleteBtn.disabled = els.deleteConfirmInput.value.trim() !== expected;
  }

  async function onConfirmDelete() {
    if (!state.deleteTarget) return;
    const wantDir = els.deleteDirCheckbox.checked;
    const confirmName = els.deleteConfirmInput.value.trim();

    els.confirmDeleteBtn.disabled = true;
    try {
      const res = await api().delete_profile(state.deleteTarget.id, wantDir, confirmName);
      if (!res.ok) {
        showToast(res.message, "error", 5000);
        syncDeleteConfirmButton();
        return;
      }
      state.data = res.state;
      closeModal("deleteModal");
      renderAll();
      showToast(res.message, "success", 4000);
      setStatus(res.message);
    } finally {
      syncDeleteConfirmButton();
    }
  }

  // ---- 设置弹窗 ----
  function openSettingsModal() {
    if (!state.data) return;
    const s = state.data.settings;
    els.setRootDir.value = s.profiles_root;
    els.setEdgeExe.value = s.edge_exe || "";
    els.setCodexExe.value = s.codex_exe || "";
    els.setRefreshSec.value = String(s.auto_refresh_seconds ?? 3);
    els.setTheme.value = s.theme || "system";
    els.setConfigPath.value = state.data.config_path || "";
    els.detectedEdgeHint.textContent = state.data.detected_edge
      ? `自动探测结果：${state.data.detected_edge}`
      : "当前未自动探测到 msedge.exe，请点击右侧「浏览…」手动指定。";
    els.detectedCodexHint.textContent = state.data.detected_codex
      ? `自动探测结果：${state.data.detected_codex}`
      : "当前未自动探测到 codex CLI（若不使用 Codex 设备码登录可留空）。";
    els.settingsErrors.classList.add("hidden");
    els.settingsErrors.textContent = "";
    els.settingsModal.classList.remove("hidden");
  }

  async function onSubmitSettingsForm(event) {
    event.preventDefault();
    const res = await api().save_settings({
      profiles_root: els.setRootDir.value.trim(),
      edge_exe: els.setEdgeExe.value.trim(),
      codex_exe: els.setCodexExe.value.trim(),
      auto_refresh_seconds: Number(els.setRefreshSec.value),
      theme: els.setTheme.value,
    });
    if (!res.ok) {
      els.settingsErrors.textContent = (res.errors || [res.message || "保存失败"]).join("\n");
      els.settingsErrors.classList.remove("hidden");
      return;
    }
    state.data = res.state;
    applyTheme(state.data.settings.theme);
    closeModal("settingsModal");
    renderAll();
    restartAutoRefresh();
    showToast(res.message, "success");
    setStatus(res.message);
  }

  function closeModal(modalId) {
    document.getElementById(modalId)?.classList.add("hidden");
  }

  function closeAnyOpenModal() {
    if (!els.codexModal.classList.contains("hidden")) {
      closeCodexModal();
      return true;
    }
    for (const id of ["profileModal", "deleteModal", "settingsModal", "usageImportModal"]) {
      const m = document.getElementById(id);
      if (m && !m.classList.contains("hidden")) {
        m.classList.add("hidden");
        return true;
      }
    }
    return false;
  }

  // ---- 事件绑定 ----
  function bindEvents() {
    els.addBtn.addEventListener("click", () => openProfileModal(null));
    els.emptyAddBtn.addEventListener("click", () => openProfileModal(null));
    els.settingsBtn.addEventListener("click", openSettingsModal);
    els.refreshBtn.addEventListener("click", () => refreshStatuses(true));
    els.themeBtn.addEventListener("click", cycleTheme);

    els.searchInput.addEventListener("input", () => {
      state.search = els.searchInput.value;
      els.clearSearchBtn.classList.toggle("hidden", !state.search);
      renderCountsAndList();
    });

    els.clearSearchBtn.addEventListener("click", () => {
      els.searchInput.value = "";
      state.search = "";
      els.clearSearchBtn.classList.add("hidden");
      renderCountsAndList();
      els.searchInput.focus();
    });

    els.filterPills.addEventListener("click", (e) => {
      const btn = e.target.closest(".pill");
      if (!btn) return;
      state.filter = btn.dataset.filter;
      for (const pill of els.filterPills.querySelectorAll(".pill")) {
        pill.classList.toggle("active", pill === btn);
      }
      renderCountsAndList();
    });

    els.viewCardsBtn.addEventListener("click", () => {
      state.viewMode = "cards";
      localStorage.setItem("edgepod_view", "cards");
      updateViewButtons();
      renderCountsAndList();
    });

    els.viewListBtn.addEventListener("click", () => {
      state.viewMode = "list";
      localStorage.setItem("edgepod_view", "list");
      updateViewButtons();
      renderCountsAndList();
    });

    els.profilesContainer.addEventListener("click", (e) => {
      const btn = e.target.closest("[data-action]");
      if (!btn) return;
      handleCardAction(btn.dataset.action, btn.dataset.id);
    });

    els.profilesContainer.addEventListener("dblclick", (e) => {
      if (e.target.closest("button")) return;
      const card = e.target.closest("[data-card-id]");
      if (card) handleCardAction("launch", card.dataset.cardId);
    });

    // 关闭弹窗按钮与遮罩点击
    document.querySelectorAll("[data-close-modal]").forEach((btn) => {
      btn.addEventListener("click", () => closeModal(btn.dataset.closeModal));
    });
    for (const modalEl of [els.profileModal, els.deleteModal, els.settingsModal, els.usageImportModal]) {
      modalEl.addEventListener("click", (e) => {
        if (e.target === modalEl) modalEl.classList.add("hidden");
      });
    }

    // 新建/编辑表单联动
    els.fieldName.addEventListener("input", onProfileNameInput);
    els.fieldUrl.addEventListener("input", schedulePreviewUpdate);
    els.fieldAppMode.addEventListener("change", schedulePreviewUpdate);
    els.fieldProxy.addEventListener("input", schedulePreviewUpdate);
    els.fieldDataDir.addEventListener("input", () => {
      if (state.dirUnlocked) state.dirManuallyEdited = true;
      schedulePreviewUpdate();
    });

    els.presetChips.addEventListener("click", (e) => {
      const chip = e.target.closest(".chip");
      if (!chip) return;
      els.fieldUrl.value = chip.dataset.url;
      if (!els.fieldName.value.trim() && !state.editingProfile) {
        els.fieldName.value = chip.dataset.name;
        onProfileNameInput();
      } else {
        schedulePreviewUpdate();
      }
    });

    els.unlockDirBtn.addEventListener("click", () => {
      state.dirUnlocked = true;
      state.dirManuallyEdited = true;
      els.fieldDataDir.readOnly = false;
      els.browseDirBtn.disabled = false;
      els.unlockDirBtn.classList.add("hidden");
      els.fieldDataDir.focus();
    });

    els.browseDirBtn.addEventListener("click", async () => {
      const res = await api().pick_directory(els.fieldDataDir.value);
      if (res?.ok && res.path) {
        state.dirManuallyEdited = true;
        els.fieldDataDir.value = res.path;
        schedulePreviewUpdate();
      }
    });

    els.copyPreviewBtn.addEventListener("click", async () => {
      const res = await api().copy_to_clipboard(els.commandPreviewBox.textContent || "");
      showToast(res.ok ? "启动命令已复制到剪贴板" : res.message, res.ok ? "success" : "error");
    });

    els.profileForm.addEventListener("submit", onSubmitProfileForm);

    // 删除确认联动
    els.deleteDirCheckbox.addEventListener("change", () => {
      syncDeleteConfirmButton();
      if (els.deleteDirCheckbox.checked) {
        els.deleteConfirmInput.focus();
      }
    });
    els.deleteConfirmInput.addEventListener("input", syncDeleteConfirmButton);
    els.confirmDeleteBtn.addEventListener("click", onConfirmDelete);

    // 设置表单
    els.browseRootBtn.addEventListener("click", async () => {
      const res = await api().pick_directory(els.setRootDir.value);
      if (res?.ok && res.path) els.setRootDir.value = res.path;
    });
    els.browseEdgeBtn.addEventListener("click", async () => {
      const res = await api().pick_edge_exe();
      if (res?.ok && res.path) els.setEdgeExe.value = res.path;
    });
    els.browseCodexBtn.addEventListener("click", async () => {
      const res = await api().pick_codex_exe();
      if (res?.ok && res.path) els.setCodexExe.value = res.path;
    });
    els.openConfigDirBtn.addEventListener("click", async () => {
      const res = await api().open_config_dir();
      if (!res.ok) showToast(res.message, "error");
    });
    els.settingsForm.addEventListener("submit", onSubmitSettingsForm);

    // Codex 桌面端工具栏与设备码弹窗事件
    els.codexDesktopActionBtn.addEventListener("click", triggerCodexDesktopRestart);
    els.codexModalRestartBtn.addEventListener("click", triggerCodexDesktopRestart);
    els.codexCloseIconBtn.addEventListener("click", closeCodexModal);
    els.codexCancelBtn.addEventListener("click", closeCodexModal);
    els.codexModal.addEventListener("click", (e) => {
      if (e.target === els.codexModal) closeCodexModal();
    });
    els.codexCopyCodeBtn.addEventListener("click", async () => {
      const code = els.codexCodeText.textContent || "";
      const res = await api().copy_to_clipboard(code);
      showToast(res.ok ? `设备码 ${code} 已复制` : res.message, res.ok ? "success" : "error");
    });
    els.codexCopyUrlBtn.addEventListener("click", async () => {
      const url = els.codexUrlText.textContent || "";
      const res = await api().copy_to_clipboard(url);
      showToast(res.ok ? "授权链接已复制到剪贴板" : res.message, res.ok ? "success" : "error");
    });
    els.codexReopenEdgeBtn.addEventListener("click", async () => {
      const res = await api().reopen_codex_auth_page();
      showToast(res.message, res.ok ? "success" : "error");
    });
    els.codexModeTabs.addEventListener("click", (e) => {
      const tab = e.target.closest(".mode-tab");
      if (!tab) return;
      const mode = tab.dataset.codexMode;
      if (mode === state.codexMethod && state.codexPollTimer) return;
      const prof = findProfile(state.codexProfileId);
      if (prof) startCodexDeviceLogin(prof, mode);
    });
    els.codexRetryBtn.addEventListener("click", () => {
      const prof = findProfile(state.codexProfileId);
      if (prof) startCodexDeviceLogin(prof, state.codexMethod);
    });

    // Codex 额度刷新与剪贴板导入弹窗事件
    els.refreshCodexQuotaBtn.addEventListener("click", () => refreshCodexQuota(true));
    els.usageModalOpenPageBtn.addEventListener("click", async () => {
      if (!state.usageImportProfileId) return;
      const res = await api().open_usage_page(state.usageImportProfileId);
      showToast(res.message, res.ok ? "info" : "error", 4200);
    });
    els.usageReadClipboardBtn.addEventListener("click", async () => {
      const clip = await api().read_clipboard_text();
      if (clip?.ok) {
        els.usageImportTextarea.value = clip.text || "";
        els.usageImportError.classList.add("hidden");
        showToast("已读取剪贴板文本", "info", 1800);
      } else {
        showToast(clip?.message || "读取剪贴板失败", "error");
      }
    });
    els.usageImportSubmitBtn.addEventListener("click", async () => {
      if (!state.usageImportProfileId) return;
      const text = els.usageImportTextarea.value.trim();
      const res = await api().import_usage_from_clipboard(state.usageImportProfileId, text);
      if (!res || !res.ok) {
        els.usageImportError.textContent = res?.message || "无法解析该文本";
        els.usageImportError.classList.remove("hidden");
        return;
      }
      if (res.state) {
        state.data = res.state;
        renderAll();
      }
      closeModal("usageImportModal");
      showToast(res.message, "success", 3800);
      setStatus(res.message);
    });

    // 全局即时悬浮提示（支持所有带 data-tip 的图标按钮与操作按钮）
    let tipTimer = null;
    let tipAnchor = null;

    function hideTooltip() {
      clearTimeout(tipTimer);
      tipAnchor = null;
      els.floatingTooltip.classList.remove("visible");
      els.floatingTooltip.classList.add("hidden");
    }

    function showTooltipFor(target) {
      const text = target.getAttribute("data-tip");
      if (!text) return;
      els.floatingTooltip.textContent = text;
      els.floatingTooltip.classList.remove("hidden");
      const rect = target.getBoundingClientRect();
      const tipRect = els.floatingTooltip.getBoundingClientRect();
      let left = rect.left + rect.width / 2 - tipRect.width / 2;
      left = Math.max(8, Math.min(window.innerWidth - tipRect.width - 8, left));
      let top = rect.top - tipRect.height - 8;
      if (top < 8) top = rect.bottom + 8;
      els.floatingTooltip.style.left = `${Math.round(left)}px`;
      els.floatingTooltip.style.top = `${Math.round(top)}px`;
      els.floatingTooltip.classList.add("visible");
    }

    document.addEventListener("mouseover", (e) => {
      const target = e.target.closest("[data-tip]");
      if (!target) {
        if (tipAnchor) hideTooltip();
        return;
      }
      if (target === tipAnchor) return;
      hideTooltip();
      tipAnchor = target;
      tipTimer = setTimeout(() => showTooltipFor(target), 120);
    });

    document.addEventListener("mouseout", (e) => {
      if (!tipAnchor) return;
      const related = e.relatedTarget;
      if (!related || !tipAnchor.contains(related)) {
        hideTooltip();
      }
    });

    document.addEventListener("mousedown", hideTooltip);
    document.addEventListener("scroll", hideTooltip, true);

    // 全局快捷键
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") {
        closeAnyOpenModal();
        return;
      }
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "n") {
        e.preventDefault();
        openProfileModal(null);
      } else if ((e.ctrlKey || e.metaKey) && (e.key.toLowerCase() === "k" || e.key.toLowerCase() === "f")) {
        e.preventDefault();
        els.searchInput.focus();
        els.searchInput.select();
      } else if (e.key === "F5") {
        e.preventDefault();
        refreshStatuses(true);
      }
    });
  }

  function boot() {
    applyTheme("system");
    bindEvents();
    if (api()) {
      loadFullState();
    } else {
      window.addEventListener("pywebviewready", () => loadFullState(), { once: true });
    }
  }

  boot();
})();
