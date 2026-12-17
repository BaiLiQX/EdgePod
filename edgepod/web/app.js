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
    dashboardCollapsed: localStorage.getItem("edgepod_dash_collapsed") === "1",
    quotaAutoTimer: null,
    quotaCooldownTimer: null,
    quotaCooldownUntil: 0,
    lastQuotaQueryMs: 0,
    quotaAutoPausedByError: false,
    countdownTimer: null,
    totpClearRequested: false,
    totpTab: "bound",
    totpProfileId: "",
    totpTimer: null,
    totpLastCode: "",
    totpLastNextCode: "",
    openMenuProfileId: "",
    updateStatus: null,
    updatePollTimer: null,
    updateCheckBusy: false,
    updateAutoCheckedOnce: false,
  };

  const els = {
    bannerWarning: document.getElementById("bannerWarning"),
    searchInput: document.getElementById("searchInput"),
    clearSearchBtn: document.getElementById("clearSearchBtn"),
    settingsBtn: document.getElementById("settingsBtn"),
    updateBadgeBtn: document.getElementById("updateBadgeBtn"),
    updateBadgeText: document.getElementById("updateBadgeText"),
    addBtn: document.getElementById("addBtn"),
    emptyAddBtn: document.getElementById("emptyAddBtn"),
    filterPills: document.getElementById("filterPills"),
    proxyFilterPill: document.getElementById("proxyFilterPill"),
    countAll: document.getElementById("countAll"),
    countRunning: document.getElementById("countRunning"),
    countProxy: document.getElementById("countProxy"),
    viewCardsBtn: document.getElementById("viewCardsBtn"),
    viewListBtn: document.getElementById("viewListBtn"),
    profilesContainer: document.getElementById("profilesContainer"),
    emptyState: document.getElementById("emptyState"),
    emptyTitle: document.getElementById("emptyTitle"),
    emptyDesc: document.getElementById("emptyDesc"),
    cardActionMenu: document.getElementById("cardActionMenu"),
    toastStack: document.getElementById("toastStack"),
    floatingTooltip: document.getElementById("floatingTooltip"),

    // 新建/编辑弹窗
    profileModal: document.getElementById("profileModal"),
    profileModalTitle: document.getElementById("profileModalTitle"),
    profileForm: document.getElementById("profileForm"),
    fieldId: document.getElementById("fieldId"),
    fieldName: document.getElementById("fieldName"),
    fieldUrl: document.getElementById("fieldUrl"),
    advancedOptionsGroup: document.getElementById("advancedOptionsGroup"),
    advancedSummaryBadge: document.getElementById("advancedSummaryBadge"),
    fieldAppMode: document.getElementById("fieldAppMode"),
    fieldAllowMsSync: document.getElementById("fieldAllowMsSync"),
    fieldDisableExtensions: document.getElementById("fieldDisableExtensions"),
    fieldSubExpires: document.getElementById("fieldSubExpires"),
    clearSubDateBtn: document.getElementById("clearSubDateBtn"),
    resetSubAutoBtn: document.getElementById("resetSubAutoBtn"),
    subExpiresHint: document.getElementById("subExpiresHint"),
    fieldTotpSecret: document.getElementById("fieldTotpSecret"),
    toggleTotpVisBtn: document.getElementById("toggleTotpVisBtn"),
    clearTotpBtn: document.getElementById("clearTotpBtn"),
    fieldTotpStorageMode: document.getElementById("fieldTotpStorageMode"),
    profileTotpPreview: document.getElementById("profileTotpPreview"),
    totpFieldHint: document.getElementById("totpFieldHint"),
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
    settingsVersionSubtitle: document.getElementById("settingsVersionSubtitle"),
    openTotpToolFromSettingsBtn: document.getElementById("openTotpToolFromSettingsBtn"),
    settingsForm: document.getElementById("settingsForm"),
    setRootDir: document.getElementById("setRootDir"),
    setEdgeExe: document.getElementById("setEdgeExe"),
    setCodexExe: document.getElementById("setCodexExe"),
    setRefreshSec: document.getElementById("setRefreshSec"),
    setQuotaRefreshMins: document.getElementById("setQuotaRefreshMins"),
    setQuotaOnFocus: document.getElementById("setQuotaOnFocus"),
    setTotpStorageMode: document.getElementById("setTotpStorageMode"),
    setMigrateTotpRow: document.getElementById("setMigrateTotpRow"),
    setMigrateTotp: document.getElementById("setMigrateTotp"),
    setMigrateTotpText: document.getElementById("setMigrateTotpText"),
    setAutoTotpFloat: document.getElementById("setAutoTotpFloat"),
    setAutoCheckUpdates: document.getElementById("setAutoCheckUpdates"),
    settingsUpdateStatusText: document.getElementById("settingsUpdateStatusText"),
    settingsOpenUpdateBtn: document.getElementById("settingsOpenUpdateBtn"),
    settingsCheckUpdateBtn: document.getElementById("settingsCheckUpdateBtn"),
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

    // Codex 图形化主台（展开态 + 折叠态）
    codexDashboard: document.getElementById("codexDashboard"),
    codexDashboardExpanded: document.getElementById("codexDashboardExpanded"),
    codexDashboardCollapsed: document.getElementById("codexDashboardCollapsed"),
    dashLoginBadge: document.getElementById("dashLoginBadge"),
    dashPlanBadge: document.getElementById("dashPlanBadge"),
    dashSubExpiryBadge: document.getElementById("dashSubExpiryBadge"),
    dashUpdatedText: document.getElementById("dashUpdatedText"),
    dashProfileName: document.getElementById("dashProfileName"),
    dashAccountSub: document.getElementById("dashAccountSub"),
    dashDesktopRow: document.getElementById("dashDesktopRow"),
    dashDesktopDot: document.getElementById("dashDesktopDot"),
    dashDesktopLabel: document.getElementById("dashDesktopLabel"),
    dashDesktopActionBtn: document.getElementById("dashDesktopActionBtn"),
    dashGauges: document.getElementById("dashGauges"),
    gaugePrimaryRing: document.getElementById("gaugePrimaryRing"),
    gaugePrimaryPct: document.getElementById("gaugePrimaryPct"),
    gaugePrimaryReset: document.getElementById("gaugePrimaryReset"),
    gaugePrimaryExact: document.getElementById("gaugePrimaryExact"),
    gaugeSecondaryRing: document.getElementById("gaugeSecondaryRing"),
    gaugeSecondaryPct: document.getElementById("gaugeSecondaryPct"),
    gaugeSecondaryReset: document.getElementById("gaugeSecondaryReset"),
    gaugeSecondaryExact: document.getElementById("gaugeSecondaryExact"),
    refreshCodexQuotaBtn: document.getElementById("refreshCodexQuotaBtn"),
    refreshQuotaBtnText: document.getElementById("refreshQuotaBtnText"),
    collapseDashBtn: document.getElementById("collapseDashBtn"),
    miniLoginBadge: document.getElementById("miniLoginBadge"),
    miniPlanBadge: document.getElementById("miniPlanBadge"),
    miniActiveProfile: document.getElementById("miniActiveProfile"),
    miniMetrics: document.getElementById("miniMetrics"),
    miniRefreshQuotaBtn: document.getElementById("miniRefreshQuotaBtn"),
    expandDashBtn: document.getElementById("expandDashBtn"),

    // 本地 2FA 弹窗
    totpModal: document.getElementById("totpModal"),
    totpCloseIconBtn: document.getElementById("totpCloseIconBtn"),
    totpPopoutFloatBtn: document.getElementById("totpPopoutFloatBtn"),
    totpCloseBtn: document.getElementById("totpCloseBtn"),
    totpModeTabs: document.getElementById("totpModeTabs"),
    totpBoundPanel: document.getElementById("totpBoundPanel"),
    totpBoundSelectWrap: document.getElementById("totpBoundSelectWrap"),
    totpProfileSelect: document.getElementById("totpProfileSelect"),
    totpStorageBadge: document.getElementById("totpStorageBadge"),
    totpEditProfileBtn: document.getElementById("totpEditProfileBtn"),
    totpBoundEmpty: document.getElementById("totpBoundEmpty"),
    totpSwitchAdhocBtn: document.getElementById("totpSwitchAdhocBtn"),
    totpAdhocPanel: document.getElementById("totpAdhocPanel"),
    totpAdhocInput: document.getElementById("totpAdhocInput"),
    totpAdhocToggleVisBtn: document.getElementById("totpAdhocToggleVisBtn"),
    totpAdhocClearBtn: document.getElementById("totpAdhocClearBtn"),
    totpErrorCard: document.getElementById("totpErrorCard"),
    totpDisplayCard: document.getElementById("totpDisplayCard"),
    totpCodeLabel: document.getElementById("totpCodeLabel"),
    totpCountdownText: document.getElementById("totpCountdownText"),
    totpCodeBoxBtn: document.getElementById("totpCodeBoxBtn"),
    totpCopyBtn: document.getElementById("totpCopyBtn"),
    totpProgressFill: document.getElementById("totpProgressFill"),
    totpNextRow: document.getElementById("totpNextRow"),
    totpNextCodeBtn: document.getElementById("totpNextCodeBtn"),

    // 软件更新弹窗
    updateModal: document.getElementById("updateModal"),
    updateModalTitle: document.getElementById("updateModalTitle"),
    updateModalSubtitle: document.getElementById("updateModalSubtitle"),
    updateCloseIconBtn: document.getElementById("updateCloseIconBtn"),
    updateCurrentVerPill: document.getElementById("updateCurrentVerPill"),
    updateVerArrow: document.getElementById("updateVerArrow"),
    updateLatestVerPill: document.getElementById("updateLatestVerPill"),
    updateStateTag: document.getElementById("updateStateTag"),
    updateMetaLine: document.getElementById("updateMetaLine"),
    updateErrorBox: document.getElementById("updateErrorBox"),
    updateCapabilityNotice: document.getElementById("updateCapabilityNotice"),
    updateNotesWrap: document.getElementById("updateNotesWrap"),
    updateNotesBox: document.getElementById("updateNotesBox"),
    updateProgressBox: document.getElementById("updateProgressBox"),
    updateProgressLabel: document.getElementById("updateProgressLabel"),
    updateProgressMeta: document.getElementById("updateProgressMeta"),
    updateProgressFill: document.getElementById("updateProgressFill"),
    updateVerifyBadge: document.getElementById("updateVerifyBadge"),
    updateOpenGithubBtn: document.getElementById("updateOpenGithubBtn"),
    updateIgnoreBtn: document.getElementById("updateIgnoreBtn"),
    updateRecheckBtn: document.getElementById("updateRecheckBtn"),
    updateCancelDownloadBtn: document.getElementById("updateCancelDownloadBtn"),
    updateDownloadBtn: document.getElementById("updateDownloadBtn"),
    updateApplyBtn: document.getElementById("updateApplyBtn"),
    updateCloseBtn: document.getElementById("updateCloseBtn"),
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

  function setStatus(_message) {
    // 底部状态栏已移除，所有即时反馈通过 Toast 呈现
  }

  // ---- 主题管理 ----
  const systemDarkMedia = window.matchMedia("(prefers-color-scheme: dark)");

  function applyTheme(themePref) {
    const pref = themePref || "system";
    const resolved = pref === "system" ? (systemDarkMedia.matches ? "dark" : "light") : pref;
    document.documentElement.setAttribute("data-theme", resolved);
  }

  systemDarkMedia.addEventListener("change", () => {
    const pref = state.data?.settings?.theme || "system";
    if (pref === "system") applyTheme("system");
  });

  // ---- 数据加载与渲染 ----
  async function loadFullState() {
    const res = await api().get_state();
    state.data = res;
    state.updateStatus = res.update || null;
    applyTheme(res.settings.theme);
    renderAll();
    renderUpdateIndicators();
    restartAutoRefresh();
    startCountdownTicker();
    if (res.codex_exe) {
      await refreshCodexQuota({ manual: false, force: true });
    }
    scheduleNextQuotaAutoRefresh();
    if (res.settings?.auto_check_updates && !state.updateAutoCheckedOnce) {
      state.updateAutoCheckedOnce = true;
      setTimeout(() => {
        triggerUpdateCheck({ silent: true, openModalOnUpdate: false });
      }, 1200);
    }
  }

  function startCountdownTicker() {
    if (state.countdownTimer) clearInterval(state.countdownTimer);
    state.countdownTimer = setInterval(() => {
      if (state.data) {
        renderCodexDashboard();
        renderCountsAndList();
      }
    }, 30000);
  }

  function clearQuotaAutoTimer() {
    if (state.quotaAutoTimer) {
      clearTimeout(state.quotaAutoTimer);
      state.quotaAutoTimer = null;
    }
  }

  function scheduleNextQuotaAutoRefresh() {
    clearQuotaAutoTimer();
    const mins = Number(state.data?.settings?.quota_refresh_minutes || 0);
    if (!mins || !state.data?.codex_exe || state.quotaAutoPausedByError) {
      return;
    }
    // ±15% 随机抖动，避免机械等间隔心跳特征
    const jitter = 0.85 + Math.random() * 0.3;
    const delayMs = Math.round(mins * 60 * 1000 * jitter);
    state.quotaAutoTimer = setTimeout(async () => {
      state.quotaAutoTimer = null;
      // 仅在窗口前台可见时才触发自动刷新
      if (!document.hidden && !state.quotaAutoPausedByError) {
        await refreshCodexQuota({ manual: false, force: false });
      }
      scheduleNextQuotaAutoRefresh();
    }, delayMs);
  }

  function startQuotaCooldownUi(seconds) {
    if (seconds <= 0) return;
    state.quotaCooldownUntil = Date.now() + seconds * 1000;
    if (state.quotaCooldownTimer) clearInterval(state.quotaCooldownTimer);
    const updateBtn = () => {
      const left = Math.ceil((state.quotaCooldownUntil - Date.now()) / 1000);
      if (left <= 0 || state.codexQuotaBusy) {
        if (left <= 0) {
          clearInterval(state.quotaCooldownTimer);
          state.quotaCooldownTimer = null;
          state.quotaCooldownUntil = 0;
        }
        if (!state.codexQuotaBusy) {
          els.refreshCodexQuotaBtn.disabled = false;
          els.miniRefreshQuotaBtn.disabled = false;
          els.refreshQuotaBtnText.textContent = "刷新额度";
          els.miniRefreshQuotaBtn.textContent = "刷新额度";
        }
        return;
      }
      els.refreshCodexQuotaBtn.disabled = true;
      els.miniRefreshQuotaBtn.disabled = true;
      els.refreshQuotaBtnText.textContent = `冷却 ${left}s`;
      els.miniRefreshQuotaBtn.textContent = `冷却 ${left}s`;
    };
    updateBtn();
    state.quotaCooldownTimer = setInterval(updateBtn, 1000);
  }

  async function refreshCodexQuota({ manual = false, preferProfileId = "", force = false } = {}) {
    if (!api() || state.codexQuotaBusy) return;
    if (manual) {
      state.quotaAutoPausedByError = false;
    }
    state.codexQuotaBusy = true;
    els.refreshCodexQuotaBtn.disabled = true;
    els.miniRefreshQuotaBtn.disabled = true;
    els.refreshCodexQuotaBtn.classList.add("spinning");
    els.refreshQuotaBtnText.textContent = "查询中…";
    try {
      const res = await api().refresh_codex_quota(preferProfileId, force);
      if (res?.throttled) {
        if (manual) showToast(res.message, "warn", 2600);
        startQuotaCooldownUi(res.cooldown_remaining || 10);
        return;
      }
      state.lastQuotaQueryMs = Date.now();
      if (res && res.state) {
        state.data = res.state;
        renderAll();
      }
      const q = res?.codex_quota;
      if (!res?.ok || q?.mode === "unavailable" || q?.degraded_reason) {
        // 发生异常或降级时自动暂停后台定时轮询，绝不循环重试
        state.quotaAutoPausedByError = true;
        clearQuotaAutoTimer();
        if (manual) {
          showToast(
            q?.degraded_reason ? `${q.status_text}（${q.degraded_reason}）` : (res?.message || "刷新 Codex 额度失败"),
            "warn",
            4500
          );
        }
      } else {
        state.quotaAutoPausedByError = false;
        if (manual) {
          showToast(`Codex 额度已刷新：${q?.status_text || "完成"}`, "success", 2400);
        }
        scheduleNextQuotaAutoRefresh();
      }
      startQuotaCooldownUi(res?.cooldown_remaining || 30);
    } finally {
      state.codexQuotaBusy = false;
      els.refreshCodexQuotaBtn.classList.remove("spinning");
      if (Date.now() >= state.quotaCooldownUntil) {
        els.refreshCodexQuotaBtn.disabled = false;
        els.miniRefreshQuotaBtn.disabled = false;
        els.refreshQuotaBtnText.textContent = "刷新额度";
        els.miniRefreshQuotaBtn.textContent = "刷新额度";
      }
    }
  }

  function formatResetDisplay(win) {
    if (!win) return { text: "", shortRel: "", exact: "", expired: false };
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
        return {
          text: `已过重置时间（原定 ${exact}）`,
          shortRel: "已过重置时间 · 可点刷新确认",
          exact: `原定 ${exact}`,
          expired: true,
        };
      }
      const totalMins = Math.ceil(diff / 60);
      const days = Math.floor(totalMins / (24 * 60));
      const hours = Math.floor((totalMins % (24 * 60)) / 60);
      const mins = totalMins % 60;
      let rel = "";
      if (days > 0) rel = `${days}天${hours > 0 ? `${hours}小时` : ""}`;
      else if (hours > 0) rel = `${hours}小时${mins > 0 ? `${mins}分` : ""}`;
      else rel = `${Math.max(1, mins)}分钟`;
      return {
        text: `约 ${rel}后重置 · ${exact}`,
        shortRel: `约 ${rel}后重置`,
        exact: `重置时间：${exact}`,
        expired: false,
      };
    }
    if (win.reset_text) {
      return { text: win.reset_text, shortRel: win.reset_text, exact: "", expired: false };
    }
    return { text: "", shortRel: "", exact: "", expired: false };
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

  const GAUGE_CIRCUMFERENCE = 2 * Math.PI * 29; // r=29 => 182.212

  function updateDonutGauge(ringEl, pctEl, resetEl, exactEl, win, fallbackMsg) {
    if (!win || win.used_percent === null || win.used_percent === undefined) {
      ringEl.style.strokeDasharray = `${GAUGE_CIRCUMFERENCE.toFixed(2)}`;
      ringEl.style.strokeDashoffset = `${GAUGE_CIRCUMFERENCE.toFixed(2)}`;
      ringEl.setAttribute("class", "gauge-progress empty");
      pctEl.textContent = "--";
      resetEl.textContent = fallbackMsg || "暂无数据";
      resetEl.classList.remove("expired");
      exactEl.textContent = "";
      return;
    }
    const rem = Math.max(0, Math.min(100, Math.round(100 - win.used_percent)));
    const offset = GAUGE_CIRCUMFERENCE * (1 - rem / 100);
    ringEl.style.strokeDasharray = `${GAUGE_CIRCUMFERENCE.toFixed(2)}`;
    ringEl.style.strokeDashoffset = `${offset.toFixed(2)}`;
    const level = remainingLevelClass(rem);
    ringEl.setAttribute("class", `gauge-progress ${level}`.trim());
    pctEl.textContent = `${rem}%`;

    const rst = formatResetDisplay(win);
    resetEl.textContent = rst.shortRel || "无重置时间";
    resetEl.classList.toggle("expired", rst.expired);
    exactEl.textContent = rst.exact || "";
  }

  function formatSubscriptionExpiry(dateStr, source = "") {
    if (!dateStr) return null;
    const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(dateStr.trim());
    if (!m) return null;
    const target = new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3]));
    const now = new Date();
    const today = new Date(now.getFullYear(), now.getMonth(), now.getDate());
    const diffDays = Math.round((target.getTime() - today.getTime()) / (24 * 60 * 60 * 1000));
    const shortDate = `${m[2]}-${m[3]}`;
    const srcText = source === "manual" ? "手动设置" : source === "codex-jwt" ? "自动识别" : "本地记录";

    if (diffDays < 0) {
      return {
        label: `订阅已过期 (${shortDate})`,
        level: "danger",
        tip: `到期日：${dateStr}（已过期 ${Math.abs(diffDays)} 天 · ${srcText}）`,
      };
    }
    if (diffDays === 0) {
      return {
        label: `今天到期 (${shortDate})`,
        level: "danger",
        tip: `到期日：${dateStr}（今天到期 · ${srcText}）`,
      };
    }
    if (diffDays <= 2) {
      return {
        label: `剩 ${diffDays} 天到期 · ${shortDate}`,
        level: "danger",
        tip: `到期日：${dateStr}（剩余 ${diffDays} 天 · ${srcText}）`,
      };
    }
    if (diffDays <= 7) {
      return {
        label: `剩 ${diffDays} 天到期 · ${shortDate}`,
        level: "warn",
        tip: `到期日：${dateStr}（剩余 ${diffDays} 天 · ${srcText}）`,
      };
    }
    return {
      label: `到期 ${shortDate} · 剩 ${diffDays} 天`,
      level: "",
      tip: `到期日：${dateStr}（剩余 ${diffDays} 天 · ${srcText}）`,
    };
  }

  function renderSubExpiryTag(dateStr, source) {
    const info = formatSubscriptionExpiry(dateStr, source);
    if (!info) return "";
    return `<span class="sub-expiry-pill ${info.level}" data-tip="${escapeHtml(info.tip)}">${escapeHtml(info.label)}</span>`;
  }

  function renderCodexDashboard() {
    const d = state.data;
    const hasCodex = Boolean(d && (d.codex_exe || d.codex_quota || d.codex_desktop?.installed));
    if (!hasCodex) {
      els.codexDashboard.classList.add("hidden");
      return;
    }
    els.codexDashboard.classList.remove("hidden");
    els.codexDashboardExpanded.classList.toggle("hidden", state.dashboardCollapsed);
    els.codexDashboardCollapsed.classList.toggle("hidden", !state.dashboardCollapsed);

    const q = d.codex_quota;
    const dt = d.codex_desktop;
    const matchedProf = (d.profiles || []).find((p) => p.is_active_codex);

    // 1. 登录状态 & 套餐标签
    let badgeClass = "quota-strip-badge";
    let badgeText = state.codexQuotaBusy ? "正在查询 Codex…" : (d.codex_exe ? "Codex CLI 已就绪" : "未检测到 Codex CLI");
    if (q) {
      if (q.logged_in) {
        badgeClass = `quota-strip-badge ${q.mode === "status_only" ? "warn" : "ok"}`;
        badgeText = q.status_text || "已登录 ChatGPT";
      } else {
        badgeClass = "quota-strip-badge warn";
        badgeText = q.status_text || "当前未登录 Codex";
      }
    }
    els.dashLoginBadge.className = badgeClass;
    els.dashLoginBadge.textContent = badgeText;
    els.miniLoginBadge.className = badgeClass;
    els.miniLoginBadge.textContent = badgeText;

    const plan = q?.plan_type ? q.plan_type.toUpperCase() : "";
    for (const planEl of [els.dashPlanBadge, els.miniPlanBadge]) {
      if (plan) {
        planEl.textContent = plan;
        planEl.classList.remove("hidden");
      } else {
        planEl.classList.add("hidden");
      }
    }

    const updatedAgo = formatRelativeAgo(q?.snapshot?.updated_at || d.last_quota_query_at);
    els.dashUpdatedText.textContent = updatedAgo ? `更新于 ${updatedAgo}` : "";

    // 订阅到期徽标（优先采用绑定卡片的日期，允许手动覆盖；未绑定时回退到当前登录 JWT 解码日期）
    const activeExpiryDate = matchedProf?.subscription_expires_at || q?.subscription_expires_date || "";
    const activeExpirySrc = matchedProf?.subscription_expires_at
      ? (matchedProf.subscription_expires_source || "")
      : (q?.subscription_expires_date ? "codex-jwt" : "");
    const activeSubInfo = formatSubscriptionExpiry(activeExpiryDate, activeExpirySrc);
    if (activeSubInfo) {
      els.dashSubExpiryBadge.className = `sub-expiry-pill ${activeSubInfo.level}`.trim();
      els.dashSubExpiryBadge.textContent = activeSubInfo.label;
      els.dashSubExpiryBadge.setAttribute("data-tip", activeSubInfo.tip);
      els.dashSubExpiryBadge.classList.remove("hidden");
    } else {
      els.dashSubExpiryBadge.classList.add("hidden");
    }

    // 2. 当前生效配置与邮箱
    if (q?.logged_in) {
      if (matchedProf) {
        els.dashProfileName.textContent = matchedProf.name;
        els.dashAccountSub.textContent = q.account_email
          ? `当前生效配置 · ${q.account_email}`
          : "当前 Codex 生效配置";
        els.miniActiveProfile.textContent = `生效配置：${matchedProf.name}`;
      } else {
        els.dashProfileName.textContent = "未关联到配置卡片";
        els.dashAccountSub.textContent = q.account_email
          ? `${q.account_email} · 可点击对应卡片底部 ⚡ 图标绑定`
          : "可点击对应卡片底部 ⚡ 图标绑定为生效配置";
        els.miniActiveProfile.textContent = "未关联配置卡片";
      }
    } else if (q) {
      els.dashProfileName.textContent = "尚未登录 Codex";
      els.dashAccountSub.textContent = q.degraded_reason || "点击下方任意卡片「登录 Codex」即可授权";
      els.miniActiveProfile.textContent = "";
    } else {
      els.dashProfileName.textContent = matchedProf ? matchedProf.name : "等待查询当前账号";
      els.dashAccountSub.textContent = "点击右侧「刷新额度」获取最新 5h / 周限额";
      els.miniActiveProfile.textContent = matchedProf ? `生效配置：${matchedProf.name}` : "";
    }

    // 3. Codex 桌面端状态与重启按钮整合进主台
    if (dt && dt.installed) {
      els.dashDesktopRow.classList.remove("hidden");
      els.dashDesktopDot.classList.toggle("running", Boolean(dt.running));
      if (dt.running) {
        els.dashDesktopLabel.textContent = "Codex 桌面端运行中";
        els.dashDesktopActionBtn.textContent = state.codexRestartBusy ? "重启中…" : "正常重启";
      } else {
        els.dashDesktopLabel.textContent = "Codex 桌面端未运行";
        els.dashDesktopActionBtn.textContent = state.codexRestartBusy ? "启动中…" : "打开";
      }
      els.dashDesktopActionBtn.disabled = state.codexRestartBusy;
    } else {
      els.dashDesktopRow.classList.add("hidden");
    }

    // 4. 双 SVG 环形仪表盘 + 折叠态摘要
    const snap = q?.snapshot || matchedProf?.quota_snapshot || null;
    const fallbackHint = q?.degraded_reason || (q?.logged_in ? "未返回限额数据" : "登录后显示");
    updateDonutGauge(
      els.gaugePrimaryRing,
      els.gaugePrimaryPct,
      els.gaugePrimaryReset,
      els.gaugePrimaryExact,
      snap?.primary,
      fallbackHint
    );
    updateDonutGauge(
      els.gaugeSecondaryRing,
      els.gaugeSecondaryPct,
      els.gaugeSecondaryReset,
      els.gaugeSecondaryExact,
      snap?.secondary,
      fallbackHint
    );

    const miniParts = [];
    if (snap?.primary && snap.primary.used_percent !== null && snap.primary.used_percent !== undefined) {
      const rem = Math.max(0, Math.round(100 - snap.primary.used_percent));
      const rst = formatResetDisplay(snap.primary);
      miniParts.push(`5h 剩余 ${rem}%${rst.shortRel ? ` (${rst.shortRel})` : ""}`);
    }
    if (snap?.secondary && snap.secondary.used_percent !== null && snap.secondary.used_percent !== undefined) {
      const rem = Math.max(0, Math.round(100 - snap.secondary.used_percent));
      const rst = formatResetDisplay(snap.secondary);
      miniParts.push(`周剩余 ${rem}%${rst.shortRel ? ` (${rst.shortRel})` : ""}`);
    }
    if (!miniParts.length && q?.degraded_reason) miniParts.push(q.degraded_reason);
    els.miniMetrics.textContent = miniParts.join("  ·  ");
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
          renderCodexDashboard();
        }
        renderCountsAndList();
        if (manual) {
          const running = state.data.profiles.filter((p) => p.runtime?.running).length;
          showToast(`状态已刷新（${running} 个运行中）`, "info", 1800);
        }
      }
    } finally {
      state.refreshInFlight = false;
    }
  }

  function renderAll() {
    if (!state.data) return;
    const d = state.data;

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
    renderCodexDashboard();
    renderCodexDesktopBar();
    renderCountsAndList();
  }

  function renderCodexDesktopBar() {
    // 桌面端状态已整合进主台，工具栏仅在主台未显示时兜底展示
    const dt = state.data?.codex_desktop;
    const dashVisible = !els.codexDashboard.classList.contains("hidden");
    if (!dt || !dt.installed || dashVisible) {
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
      const label = rt.window_count > 1 ? `运行中 · ${rt.window_count}` : "运行中";
      return `<span class="status-badge running"><span class="status-dot"></span>${label}</span>`;
    }
    if (rt?.running) {
      return `<span class="status-badge background"><span class="status-dot"></span>后台运行</span>`;
    }
    return `<span class="status-badge stopped"><span class="status-dot"></span>未运行</span>`;
  }

  function renderQuotaRow(label, win) {
    if (!win) return "";
    const hasPct = win.used_percent !== null && win.used_percent !== undefined;
    const rem = hasPct ? Math.max(0, Math.min(100, Math.round(100 - win.used_percent))) : null;
    const rst = formatResetDisplay(win);
    const barCls = rem !== null ? remainingLevelClass(rem) : "";
    const pctHtml = rem !== null
      ? `<span class="quota-row-pct ${barCls}">${rem}%</span>`
      : `<span class="quota-row-pct">--</span>`;
    return `
      <div class="quota-row">
        <div class="quota-row-top">
          <span class="quota-row-label">${label} ${pctHtml}</span>
          <span class="quota-row-reset ${rst.expired ? "expired" : ""}" title="${escapeHtml(rst.text)}">${escapeHtml(rst.text || "")}</span>
        </div>
        ${rem !== null ? `<div class="quota-bar-track"><div class="quota-bar-fill ${barCls}" style="width:${rem}%"></div></div>` : ""}
      </div>
    `;
  }

  function renderQuotaPanel(p) {
    const snap = p.quota_snapshot;
    if (!snap || (!snap.primary && !snap.secondary)) return "";
    const ago = formatRelativeAgo(snap.updated_at);
    return `
      <div class="quota-panel">
        ${ago ? `<div class="quota-panel-head"><span>更新于 ${escapeHtml(ago)}</span></div>` : ""}
        ${renderQuotaRow("5h", snap.primary)}
        ${renderQuotaRow("周", snap.secondary)}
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

  function renderCardRightIcons(p) {
    const id = p.id;
    const totpBtn = p.has_totp
      ? `<button class="btn btn-ghost btn-icon-sm ${p.totp_readable ? "btn-totp-ready" : "btn-totp-warn"}" data-action="totp" data-id="${id}" data-tip="${
          p.totp_readable
            ? `查看 2FA 验证码（${p.totp_storage === "plain" ? "便携明文" : "DPAPI 本机加密"}）`
            : "2FA 密钥无法在本机解密，点击查看或编辑重填"
        }">
           <svg class="icon-sm" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.7">
             <circle cx="7.2" cy="10" r="3.4" />
             <path d="M10.6 10h6.6M14.6 10v2.6M17.2 10v2.2" stroke-linecap="round" stroke-linejoin="round" />
           </svg>
         </button>`
      : "";
    const moreBtn = `
      <button class="btn btn-ghost btn-icon-sm" data-action="card-menu" data-id="${id}" data-tip="更多操作（编辑、目录、快捷方式、删除）">
        <svg class="icon-sm" viewBox="0 0 20 20" fill="currentColor">
          <circle cx="4.5" cy="10" r="1.45" />
          <circle cx="10" cy="10" r="1.45" />
          <circle cx="15.5" cy="10" r="1.45" />
        </svg>
      </button>
    `;
    return `${totpBtn}${moreBtn}`;
  }

  function renderProfileCard(p) {
    const rt = p.runtime || {};
    const running = Boolean(rt.running);
    const activeCodex = Boolean(p.is_active_codex);
    const planBadge = p.quota_snapshot?.plan_type
      ? `<span class="quota-plan-tag">${escapeHtml(p.quota_snapshot.plan_type)}</span>`
      : "";

    const tagParts = [];
    if (activeCodex) tagParts.push(`<span class="active-codex-pill">⚡ 当前 Codex</span>`);
    const subExpiryTag = renderSubExpiryTag(p.subscription_expires_at, p.subscription_expires_source);
    if (subExpiryTag) tagParts.push(subExpiryTag);
    if (p.app_mode) tagParts.push(`<span class="tag tag-accent">--app</span>`);
    if (p.proxy) tagParts.push(`<span class="tag tag-proxy" title="${escapeHtml(p.proxy)}">代理</span>`);
    if (p.allow_ms_sync) tagParts.push(`<span class="tag">微软同步</span>`);
    if (p.disable_extensions) tagParts.push(`<span class="tag">禁扩展</span>`);

    const closeBtn = running
      ? `<button class="btn btn-warn-soft btn-sm" data-action="close" data-id="${p.id}" data-tip="通过 WM_CLOSE 正常关闭窗口（不强杀）">关闭</button>`
      : "";

    if (state.viewMode === "list") {
      return `
        <article class="profile-card ${running ? "is-running" : ""} ${activeCodex ? "is-active-codex" : ""}" data-card-id="${p.id}">
          <div class="list-main">
            ${statusBadgeHtml(rt)}
            <div class="list-info">
              <div class="list-top">
                <span class="card-title">${escapeHtml(p.name)}</span>
                ${planBadge}
                ${tagParts.join("")}
                ${renderListQuotaPills(p)}
              </div>
              ${p.notes ? `<div class="list-sub">${escapeHtml(p.notes)}</div>` : ""}
            </div>
          </div>
          <div class="card-actions-right">
            <button class="btn btn-primary btn-sm" data-action="launch" data-id="${p.id}">${running ? "打开" : "启动"}</button>
            <button class="btn btn-codex btn-sm" data-action="codex-login" data-id="${p.id}" data-tip="用此隔离 Edge 登录 Codex">登录 Codex</button>
            ${closeBtn}
            <div class="card-tools-group">${renderCardRightIcons(p)}</div>
          </div>
        </article>
      `;
    }

    return `
      <article class="profile-card ${running ? "is-running" : ""} ${activeCodex ? "is-active-codex" : ""}" data-card-id="${p.id}">
        <div class="card-head">
          <div class="card-title-wrap">
            <div class="card-title-row">
              <h3 class="card-title" title="${escapeHtml(p.name)}">${escapeHtml(p.name)}</h3>
              ${planBadge}
            </div>
            ${p.notes ? `<div class="card-notes" title="${escapeHtml(p.notes)}">${escapeHtml(p.notes)}</div>` : ""}
          </div>
          ${statusBadgeHtml(rt)}
        </div>

        ${tagParts.length ? `<div class="card-tags">${tagParts.join("")}</div>` : ""}

        ${renderQuotaPanel(p)}

        <div class="card-actions">
          <div class="card-actions-primary">
            <button class="btn btn-primary btn-sm" data-action="launch" data-id="${p.id}">
              <svg class="icon-xs" viewBox="0 0 20 20" fill="currentColor"><path d="M6.5 4.2a1 1 0 0 1 1.52-.85l8.4 5.8a1 1 0 0 1 0 1.7l-8.4 5.8A1 1 0 0 1 6.5 15.8V4.2Z"/></svg>
              <span>${running ? "打开" : "启动"}</span>
            </button>
            <button class="btn btn-codex btn-sm" data-action="codex-login" data-id="${p.id}" data-tip="用此隔离 Edge 登录 Codex（默认浏览器 OAuth，支持切换设备码）">登录 Codex</button>
            ${closeBtn}
          </div>
          <div class="card-tools-group">${renderCardRightIcons(p)}</div>
        </div>
      </article>
    `;
  }

  // ---- 卡片「更多操作」悬浮菜单 ----
  function closeCardActionMenu() {
    state.openMenuProfileId = "";
    els.cardActionMenu.classList.add("hidden");
    els.cardActionMenu.innerHTML = "";
  }

  function openCardActionMenu(profileId, anchorEl) {
    if (state.openMenuProfileId === profileId && !els.cardActionMenu.classList.contains("hidden")) {
      closeCardActionMenu();
      return;
    }
    const p = findProfile(profileId);
    if (!p) return;
    state.openMenuProfileId = profileId;

    const showBind = !p.is_active_codex && Boolean(state.data?.codex_quota?.logged_in);
    const items = [
      { action: "edit", label: "编辑配置", icon: `<path d="M13.6 3.7a1.8 1.8 0 0 1 2.55 2.55l-8.4 8.4-3.45.9.9-3.45 8.4-8.4Z" stroke-linejoin="round" />` },
      ...(showBind
        ? [{ action: "bind-codex", label: "设为当前 Codex 账号", icon: `<path d="M10.8 3.2 5.2 10.6h4.4l-.4 6.2 5.6-7.4h-4.4l.4-6.2Z" stroke-linejoin="round" />` }]
        : []),
      { action: "open-dir", label: "打开数据目录", icon: `<path d="M2.8 6.2A1.8 1.8 0 0 1 4.6 4.4h3.5l1.7 1.8h5.6a1.8 1.8 0 0 1 1.8 1.8v6.2a1.8 1.8 0 0 1-1.8 1.8H4.6a1.8 1.8 0 0 1-1.8-1.8V6.2Z" />` },
      { action: "shortcut", label: "生成桌面快捷方式", icon: `<path d="M11 4h5v5M16 4l-7.5 7.5" stroke-linecap="round" stroke-linejoin="round" /><path d="M15 11.5v3.2a1.8 1.8 0 0 1-1.8 1.8H5.3a1.8 1.8 0 0 1-1.8-1.8V6.8A1.8 1.8 0 0 1 5.3 5h3.2" stroke-linecap="round" />` },
      { action: "duplicate", label: "复制配置（新目录）", icon: `<rect x="4" y="4" width="8.5" height="8.5" rx="1.8" /><path d="M10.5 16h3.7a1.8 1.8 0 0 0 1.8-1.8v-3.7M13.5 13.5v-3M12 12h3" stroke-linecap="round" />` },
      { action: "copy-cmd", label: "复制启动命令", icon: `<rect x="7" y="7" width="9.5" height="9.5" rx="2" /><path d="M13 7V5.3A1.8 1.8 0 0 0 11.2 3.5H5.3A1.8 1.8 0 0 0 3.5 5.3v5.9A1.8 1.8 0 0 0 5.3 13H7" />` },
    ];

    els.cardActionMenu.innerHTML =
      items
        .map(
          (it) => `
          <button type="button" class="popover-item" data-menu-action="${it.action}" data-id="${escapeHtml(p.id)}">
            <svg class="icon-xs" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.7">${it.icon}</svg>
            <span>${it.label}</span>
          </button>`
        )
        .join("") +
      `<div class="popover-divider"></div>
       <button type="button" class="popover-item danger" data-menu-action="delete" data-id="${escapeHtml(p.id)}">
         <svg class="icon-xs" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.7">
           <path d="M4.5 6h11M8 6V4.5A1 1 0 0 1 9 3.5h2a1 1 0 0 1 1 1V6m-6.2 0 .6 9.2a1.5 1.5 0 0 0 1.5 1.3h4.2a1.5 1.5 0 0 0 1.5-1.3L14.2 6" stroke-linecap="round" stroke-linejoin="round" />
         </svg>
         <span>删除配置</span>
       </button>`;

    els.cardActionMenu.classList.remove("hidden");
    const rect = anchorEl.getBoundingClientRect();
    const menuRect = els.cardActionMenu.getBoundingClientRect();
    let left = rect.right - menuRect.width;
    left = Math.max(10, Math.min(window.innerWidth - menuRect.width - 10, left));
    let top = rect.bottom + 6;
    if (top + menuRect.height > window.innerHeight - 10) {
      top = Math.max(10, rect.top - menuRect.height - 6);
    }
    els.cardActionMenu.style.left = `${Math.round(left)}px`;
    els.cardActionMenu.style.top = `${Math.round(top)}px`;
  }

  function renderCountsAndList() {
    const profiles = state.data?.profiles || [];
    const proxyCount = profiles.filter((p) => Boolean(p.proxy)).length;
    els.countAll.textContent = String(profiles.length);
    els.countRunning.textContent = String(profiles.filter((p) => p.runtime?.running).length);
    els.countProxy.textContent = String(proxyCount);
    els.proxyFilterPill.classList.toggle("hidden", proxyCount === 0);
    if (proxyCount === 0 && state.filter === "proxy") {
      state.filter = "all";
      for (const pill of els.filterPills.querySelectorAll(".pill")) {
        pill.classList.toggle("active", pill.dataset.filter === "all");
      }
    }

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

    if (action === "totp") {
      await openTotpModal(id);
      return;
    }

    if (action === "bind-codex") {
      const res = await api().bind_active_codex_profile(id);
      if (res.ok && res.state) {
        state.data = res.state;
        state.lastQuotaQueryMs = Date.now();
        renderAll();
        showToast(res.message, "success", 3200);
      } else {
        showToast(res.message || "关联失败", "error");
      }
    }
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
        refreshCodexQuota({ manual: false, preferProfileId: res.session.profile_id, force: true });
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
    renderCodexDashboard();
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
      renderCodexDashboard();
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

  // ---- 本地离线 2FA (TOTP) 验证码弹窗 ----
  function stopTotpTimer() {
    if (state.totpTimer) {
      clearInterval(state.totpTimer);
      state.totpTimer = null;
    }
  }

  function syncTotpTabs(tab) {
    state.totpTab = tab === "adhoc" ? "adhoc" : "bound";
    for (const btn of els.totpModeTabs.querySelectorAll(".mode-tab")) {
      btn.classList.toggle("active", btn.dataset.totpTab === state.totpTab);
    }
    els.totpBoundPanel.classList.toggle("hidden", state.totpTab !== "bound");
    els.totpAdhocPanel.classList.toggle("hidden", state.totpTab !== "adhoc");
  }

  function renderTotpResult(res, labelText) {
    if (!res || !res.ok) {
      state.totpLastCode = "";
      state.totpLastNextCode = "";
      els.totpDisplayCard.classList.add("hidden");
      if (res?.message) {
        els.totpErrorCard.textContent = res.message;
        els.totpErrorCard.classList.remove("hidden");
      } else {
        els.totpErrorCard.classList.add("hidden");
      }
      return;
    }

    els.totpErrorCard.classList.add("hidden");
    els.totpDisplayCard.classList.remove("hidden");
    state.totpLastCode = res.code || "";
    state.totpLastNextCode = res.next_code || "";

    const extraMeta = [res.issuer, res.label].filter(Boolean).join(" · ");
    els.totpCodeLabel.textContent = extraMeta
      ? `${labelText}（${extraMeta}）`
      : labelText;
    els.totpCodeBoxBtn.textContent = res.formatted_code || res.code || "--- ---";

    const period = Math.max(1, Number(res.period || 30));
    const rem = Math.max(0, Number(res.remaining_seconds || 0));
    const pct = Math.max(0, Math.min(100, (rem / period) * 100));
    const expiring = rem <= 5;

    els.totpCountdownText.textContent = `剩余 ${rem} 秒`;
    els.totpCountdownText.classList.toggle("expiring", expiring);
    els.totpProgressFill.style.width = `${pct.toFixed(1)}%`;
    els.totpProgressFill.classList.toggle("expiring", expiring);

    if (expiring && res.next_formatted_code) {
      els.totpNextCodeBtn.textContent = res.next_formatted_code;
      els.totpNextRow.classList.remove("hidden");
    } else {
      els.totpNextRow.classList.add("hidden");
    }
  }

  function updateBoundTotpMeta(prof) {
    if (!prof) {
      els.totpStorageBadge.classList.add("hidden");
      els.totpEditProfileBtn.classList.add("hidden");
      return;
    }
    els.totpEditProfileBtn.classList.remove("hidden");
    const isPlain = prof.totp_storage === "plain";
    els.totpStorageBadge.textContent = isPlain ? "便携明文" : "DPAPI 本机加密";
    els.totpStorageBadge.className = `totp-storage-pill ${isPlain ? "plain" : ""}`.trim();
    els.totpStorageBadge.classList.remove("hidden");
  }

  async function refreshTotpModalCode() {
    if (!api() || els.totpModal.classList.contains("hidden")) {
      stopTotpTimer();
      return;
    }
    if (state.totpTab === "bound") {
      const pid = els.totpProfileSelect.value || state.totpProfileId;
      const prof = findProfile(pid);
      updateBoundTotpMeta(prof);
      if (!prof) {
        renderTotpResult(null, "");
        return;
      }
      const res = await api().get_profile_totp(prof.id);
      renderTotpResult(res, `${prof.name} · ${res?.digits || 6} 位验证码`);
    } else {
      const raw = els.totpAdhocInput.value.trim();
      els.totpAdhocClearBtn.classList.toggle("hidden", !raw);
      if (!raw) {
        renderTotpResult(null, "");
        return;
      }
      const res = await api().preview_totp(raw);
      renderTotpResult(res, `临时离线算码 · ${res?.digits || 6} 位验证码`);
    }
  }

  async function openTotpModal(preferProfileId = "") {
    stopTotpTimer();
    const boundProfiles = (state.data?.profiles || []).filter((p) => p.has_totp);

    els.totpProfileSelect.innerHTML = boundProfiles
      .map((p) => {
        const tag = p.totp_readable ? "" : "（需重填）";
        return `<option value="${escapeHtml(p.id)}">${escapeHtml(p.name)}${tag}</option>`;
      })
      .join("");

    const hasBound = boundProfiles.length > 0;
    els.totpBoundSelectWrap.classList.toggle("hidden", !hasBound);
    els.totpBoundEmpty.classList.toggle("hidden", hasBound);

    if (preferProfileId && boundProfiles.some((p) => p.id === preferProfileId)) {
      state.totpProfileId = preferProfileId;
      els.totpProfileSelect.value = preferProfileId;
      syncTotpTabs("bound");
    } else if (hasBound) {
      const activeBound = boundProfiles.find((p) => p.is_active_codex) || boundProfiles[0];
      state.totpProfileId = activeBound.id;
      els.totpProfileSelect.value = activeBound.id;
      syncTotpTabs("bound");
    } else {
      state.totpProfileId = "";
      syncTotpTabs("adhoc");
    }

    els.totpErrorCard.classList.add("hidden");
    els.totpDisplayCard.classList.add("hidden");
    els.totpModal.classList.remove("hidden");

    await refreshTotpModalCode();
    state.totpTimer = setInterval(refreshTotpModalCode, 1000);
    if (state.totpTab === "adhoc") {
      els.totpAdhocInput.focus();
    }
  }

  function closeTotpModal() {
    stopTotpTimer();
    state.totpLastCode = "";
    state.totpLastNextCode = "";
    els.totpAdhocInput.value = "";
    els.totpAdhocInput.type = "password";
    els.totpAdhocToggleVisBtn.textContent = "显示";
    els.totpAdhocClearBtn.classList.add("hidden");
    els.totpErrorCard.classList.add("hidden");
    els.totpDisplayCard.classList.add("hidden");
    els.totpModal.classList.add("hidden");
  }

  async function copyTotpCode(code, label = "验证码") {
    if (!code) return;
    const res = await api().copy_to_clipboard(code);
    showToast(res.ok ? `${label} ${code} 已复制到剪贴板` : res.message, res.ok ? "success" : "error", 2400);
  }

  // ---- 新建 / 编辑配置弹窗 ----
  async function openProfileModal(editing = null) {
    state.editingProfile = editing;
    state.dirManuallyEdited = Boolean(editing);
    state.dirUnlocked = !editing;
    state.totpClearRequested = false;

    els.profileFormErrors.classList.add("hidden");
    els.profileFormErrors.textContent = "";
    els.fieldTotpSecret.value = "";
    els.fieldTotpSecret.type = "password";
    els.toggleTotpVisBtn.textContent = "显示";
    els.profileTotpPreview.classList.add("hidden");
    els.profileTotpPreview.textContent = "";

    const defaultTotpMode = state.data?.settings?.totp_storage_mode || "dpapi";

    if (editing) {
      els.profileModalTitle.textContent = "编辑配置";
      els.fieldId.value = editing.id;
      els.fieldName.value = editing.name;
      els.fieldUrl.value = editing.startup_url || "";
      els.fieldAppMode.checked = Boolean(editing.app_mode);
      els.fieldAllowMsSync.checked = Boolean(editing.allow_ms_sync);
      els.fieldDisableExtensions.checked = Boolean(editing.disable_extensions);
      els.fieldSubExpires.value = editing.subscription_expires_at || "";
      const isManualSub = editing.subscription_expires_source === "manual" && Boolean(editing.subscription_expires_at);
      els.resetSubAutoBtn.classList.toggle("hidden", !isManualSub);
      els.subExpiresHint.textContent = editing.subscription_expires_source === "codex-jwt"
        ? "当前日期由本地 Codex JWT 自动只读识别；你也可以直接修改日期进行手动覆盖。"
        : isManualSub
          ? "当前采用你的手动设置日期，后续自动查询不会覆盖它；点右上角可恢复自动识别。"
          : "留空时若关联当前生效 Codex 账号会自动识别到期时间；也可手动选择日期（适用于所有 AI 订阅）。";

      if (editing.has_totp) {
        els.fieldTotpStorageMode.value = editing.totp_storage || defaultTotpMode;
        els.clearTotpBtn.classList.remove("hidden");
        els.fieldTotpSecret.placeholder = "已保存 2FA 密钥（留空保持不变；输入新密钥可覆盖）";
        if (!editing.totp_readable) {
          els.totpFieldHint.textContent = "当前保存的 DPAPI 密钥无法在本机解密（可能拷贝自其他电脑），请重新粘贴 2FA 密钥，或点右上角清除。";
        } else {
          const modeName = editing.totp_storage === "plain" ? "便携明文" : "本机 DPAPI 加密";
          els.totpFieldHint.textContent = `已保存 2FA 密钥（${modeName}）。留空保持不变；只切换下方存储方式并保存，会自动转换已有密钥。`;
        }
      } else {
        els.fieldTotpStorageMode.value = defaultTotpMode;
        els.clearTotpBtn.classList.add("hidden");
        els.fieldTotpSecret.placeholder = "粘贴 Base32 密钥或 otpauth://totp/... 链接（留空则不设置）";
        els.totpFieldHint.textContent = "支持标准 Base32 密钥（自动忽略空格/横杠）与 otpauth://totp/... 链接；纯本地离线计算，0 联网。";
      }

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
      els.fieldAllowMsSync.checked = false;
      els.fieldDisableExtensions.checked = false;
      els.fieldSubExpires.value = "";
      els.resetSubAutoBtn.classList.add("hidden");
      els.subExpiresHint.textContent = "留空时若关联当前生效 Codex 账号会自动识别到期时间；也可手动选择日期（适用于所有 AI 订阅）。";
      els.fieldTotpStorageMode.value = defaultTotpMode;
      els.clearTotpBtn.classList.add("hidden");
      els.fieldTotpSecret.placeholder = "粘贴 Base32 密钥或 otpauth://totp/... 链接（留空则不设置）";
      els.totpFieldHint.textContent = "支持标准 Base32 密钥（自动忽略空格/横杠）与 otpauth://totp/... 链接；纯本地离线计算，0 联网。";
      els.fieldDataDir.readOnly = false;
      els.browseDirBtn.disabled = false;
      els.unlockDirBtn.classList.add("hidden");
      els.dirHint.textContent = `默认创建在 ${state.data?.settings?.profiles_root || "D:\\Edge-Profiles"} 下，随配置名称自动生成独立子目录。`;
      els.fieldProxy.value = "";
      els.fieldNotes.value = "";
      const suggested = await api().suggest_dir("", "");
      els.fieldDataDir.value = suggested.data_dir || "";
    }

    els.advancedOptionsGroup.open = false;
    updateAdvancedSummaryBadge();
    els.profileModal.classList.remove("hidden");
    await updateCommandPreview();
    els.fieldName.focus();
  }

  function updateAdvancedSummaryBadge() {
    const badges = [];
    if (els.fieldProxy.value.trim()) badges.push("代理");
    if (els.fieldAllowMsSync.checked) badges.push("微软同步");
    if (els.fieldDisableExtensions.checked) badges.push("禁扩展");
    if (els.fieldAppMode.checked) badges.push("--app");
    if (badges.length) {
      els.advancedSummaryBadge.textContent = badges.join(" · ");
      els.advancedSummaryBadge.classList.remove("hidden");
    } else {
      els.advancedSummaryBadge.classList.add("hidden");
    }
  }

  let totpPreviewDebounce = null;
  function scheduleProfileTotpPreview() {
    clearTimeout(totpPreviewDebounce);
    const val = els.fieldTotpSecret.value.trim();
    if (val) {
      state.totpClearRequested = false;
    }
    if (!val) {
      els.profileTotpPreview.classList.add("hidden");
      els.profileTotpPreview.textContent = "";
      return;
    }
    totpPreviewDebounce = setTimeout(async () => {
      if (!api()) return;
      const res = await api().preview_totp(val);
      if (els.fieldTotpSecret.value.trim() !== val) return;
      if (res && res.ok) {
        els.profileTotpPreview.className = "totp-inline-preview ok";
        els.profileTotpPreview.textContent = `密钥校验通过 · 当前验证码 ${res.formatted_code}（剩余 ${res.remaining_seconds}s）`;
      } else {
        els.profileTotpPreview.className = "totp-inline-preview err";
        els.profileTotpPreview.textContent = res?.message || "2FA 密钥格式无效";
      }
      els.profileTotpPreview.classList.remove("hidden");
    }, 140);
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
      allow_ms_sync: els.fieldAllowMsSync.checked,
      disable_extensions: els.fieldDisableExtensions.checked,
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
      allow_ms_sync: els.fieldAllowMsSync.checked,
      disable_extensions: els.fieldDisableExtensions.checked,
      subscription_expires_at: els.fieldSubExpires.value.trim(),
      totp_secret_input: els.fieldTotpSecret.value.trim(),
      totp_clear: state.totpClearRequested,
      totp_storage_mode: els.fieldTotpStorageMode.value,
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
    els.settingsVersionSubtitle.textContent = `EdgePod v${state.data.version} · 便携模式，所有配置保存在本地 JSON`;
    els.setRootDir.value = s.profiles_root;
    els.setEdgeExe.value = s.edge_exe || "";
    els.setCodexExe.value = s.codex_exe || "";
    els.setRefreshSec.value = String(s.auto_refresh_seconds ?? 3);
    els.setQuotaRefreshMins.value = String(s.quota_refresh_minutes ?? 0);
    els.setQuotaOnFocus.checked = Boolean(s.quota_refresh_on_focus);
    els.setTotpStorageMode.value = s.totp_storage_mode || "dpapi";
    const totpCount = (state.data.profiles || []).filter((p) => p.has_totp).length;
    els.setMigrateTotp.checked = false;
    els.setMigrateTotp.disabled = totpCount === 0;
    els.setMigrateTotpRow.classList.toggle("disabled", totpCount === 0);
    els.setMigrateTotpText.textContent = totpCount > 0
      ? `保存时将当前 ${totpCount} 个配置的已有 2FA 密钥同步转换为上述模式`
      : "当前尚无配置保存 2FA 密钥";
    els.setAutoTotpFloat.checked = s.auto_totp_float !== false;
    els.setAutoCheckUpdates.checked = Boolean(s.auto_check_updates);
    els.setTheme.value = s.theme || "system";
    els.setConfigPath.value = state.data.config_path || "";
    renderSettingsUpdateSummary();
    els.detectedEdgeHint.textContent = state.data.detected_edge
      ? `自动探测结果：${state.data.detected_edge}`
      : "当前未自动探测到 msedge.exe，请点击右侧「浏览…」手动指定。";
    els.detectedCodexHint.textContent = state.data.detected_codex
      ? `自动探测结果：${state.data.detected_codex}`
      : "当前未自动探测到 codex CLI（若不使用 Codex 登录可留空）。";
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
      quota_refresh_minutes: Number(els.setQuotaRefreshMins.value),
      quota_refresh_on_focus: els.setQuotaOnFocus.checked,
      totp_storage_mode: els.setTotpStorageMode.value,
      migrate_existing_totp: els.setMigrateTotp.checked,
      auto_totp_float: els.setAutoTotpFloat.checked,
      auto_check_updates: els.setAutoCheckUpdates.checked,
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
    state.quotaAutoPausedByError = false;
    scheduleNextQuotaAutoRefresh();
    showToast(res.message, "success");
    setStatus(res.message);
  }

  // ---- 软件更新（GitHub Releases 检测、校验与便携版自更新） ----
  function formatFileSize(bytes) {
    const n = Number(bytes || 0);
    if (!Number.isFinite(n) || n <= 0) return "";
    if (n < 1024) return `${n} B`;
    if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
    return `${(n / (1024 * 1024)).toFixed(1)} MB`;
  }

  function formatPublishDate(isoStr) {
    if (!isoStr) return "";
    const dt = new Date(isoStr);
    if (Number.isNaN(dt.getTime())) return "";
    const y = dt.getFullYear();
    const m = String(dt.getMonth() + 1).padStart(2, "0");
    const d = String(dt.getDate()).padStart(2, "0");
    return `${y}-${m}-${d}`;
  }

  function stopUpdatePolling() {
    if (state.updatePollTimer) {
      clearInterval(state.updatePollTimer);
      state.updatePollTimer = null;
    }
  }

  function startUpdatePolling() {
    stopUpdatePolling();
    state.updatePollTimer = setInterval(async () => {
      if (!api()) return;
      try {
        const st = await api().get_update_status();
        state.updateStatus = st;
        renderUpdateIndicators();
        if (!els.updateModal.classList.contains("hidden")) {
          renderUpdateModal();
        }
        const phase = st?.phase || "idle";
        if (!["downloading", "verifying", "extracting"].includes(phase)) {
          stopUpdatePolling();
          if (phase === "ready") {
            showToast(`v${st.staged_version} 已下载并校验就绪，点击「立即重启并更新」即可完成升级。`, "success", 5000);
          } else if (phase === "error" && st.error) {
            showToast(st.error, "error", 5000);
          }
        }
      } catch (_err) {
        stopUpdatePolling();
      }
    }, 350);
  }

  function renderSettingsUpdateSummary() {
    const curVer = state.data?.version || "--";
    const st = state.updateStatus;
    const rel = st?.release;
    const phase = st?.phase || "idle";

    els.settingsCheckUpdateBtn.disabled = state.updateCheckBusy || ["downloading", "verifying", "extracting", "applying"].includes(phase);
    els.settingsCheckUpdateBtn.textContent = state.updateCheckBusy ? "检查中…" : "检查更新";

    let summary = `当前版本 v${curVer} · 点击右侧手动检查 GitHub Releases`;
    let showOpenBtn = false;

    if (phase === "downloading" || phase === "verifying" || phase === "extracting") {
      summary = st.message || `正在准备更新（${Math.round(st.percent || 0)}%）…`;
      showOpenBtn = true;
    } else if (phase === "ready") {
      summary = `新版本 v${st.staged_version} 已下载就绪，点击「查看更新」立即重启生效`;
      showOpenBtn = true;
    } else if (rel && rel.ok) {
      if (rel.has_update) {
        const ignored = state.data?.settings?.ignored_update_version || "";
        const ignoredHint = ignored && ignored === rel.latest_version ? "（已忽略提醒）" : "";
        summary = `当前 v${curVer} · 发现新版本 v${rel.latest_version}${ignoredHint}`;
        showOpenBtn = true;
      } else {
        summary = `当前 v${curVer} · 已是最新版本`;
      }
    } else if (st?.error) {
      summary = `当前 v${curVer} · 上次检查失败：${st.error}`;
      showOpenBtn = true;
    }

    els.settingsUpdateStatusText.textContent = summary;
    els.settingsOpenUpdateBtn.classList.toggle("hidden", !showOpenBtn);
  }

  function renderUpdateIndicators() {
    const st = state.updateStatus;
    const rel = st?.release;
    const phase = st?.phase || "idle";
    const ignored = state.data?.settings?.ignored_update_version || st?.ignored_version || "";

    let showBadge = false;
    let badgeText = "";

    if (phase === "downloading") {
      showBadge = true;
      badgeText = `更新下载中 ${Math.round(st.percent || 0)}%`;
    } else if (phase === "verifying" || phase === "extracting") {
      showBadge = true;
      badgeText = "校验更新中…";
    } else if (phase === "ready") {
      showBadge = true;
      badgeText = `可重启更新 v${st.staged_version}`;
    } else if (phase === "applying") {
      showBadge = true;
      badgeText = "正在应用更新…";
    } else if (rel && rel.ok && rel.has_update && rel.latest_version !== ignored) {
      showBadge = true;
      badgeText = `新版本 v${rel.latest_version}`;
    }

    els.updateBadgeBtn.classList.toggle("hidden", !showBadge);
    if (showBadge) {
      els.updateBadgeText.textContent = badgeText;
    }
    if (!els.settingsModal.classList.contains("hidden")) {
      renderSettingsUpdateSummary();
    }
  }

  function renderUpdateModal() {
    const curVer = state.data?.version || state.updateStatus?.current_version || "--";
    const st = state.updateStatus || {};
    const rel = st.release || null;
    const cap = st.capability || {};
    const phase = st.phase || "idle";
    const busyDownload = ["downloading", "verifying", "extracting"].includes(phase);
    const isApplying = phase === "applying";
    const hasUpdate = Boolean(rel && rel.ok && rel.has_update);

    els.updateCurrentVerPill.textContent = `当前 v${curVer}`;

    if (hasUpdate) {
      els.updateVerArrow.classList.remove("hidden");
      els.updateLatestVerPill.textContent = `最新 v${rel.latest_version}`;
      els.updateLatestVerPill.classList.remove("hidden");
      els.updateModalTitle.textContent = `发现新版本 v${rel.latest_version}`;
    } else {
      els.updateVerArrow.classList.add("hidden");
      els.updateLatestVerPill.classList.add("hidden");
      els.updateModalTitle.textContent = "软件更新";
    }

    // 状态标签
    els.updateStateTag.className = "update-state-tag";
    if (state.updateCheckBusy || phase === "checking") {
      els.updateStateTag.textContent = "正在检查…";
    } else if (phase === "error" || (rel && !rel.ok)) {
      els.updateStateTag.textContent = "更新异常";
      els.updateStateTag.classList.add("error");
    } else if (phase === "ready") {
      els.updateStateTag.textContent = "已就绪，待重启";
      els.updateStateTag.classList.add("has-update");
    } else if (isApplying) {
      els.updateStateTag.textContent = "正在更新并重启…";
      els.updateStateTag.classList.add("has-update");
    } else if (busyDownload) {
      els.updateStateTag.textContent = phase === "downloading" ? "下载中" : "校验解压中";
      els.updateStateTag.classList.add("has-update");
    } else if (hasUpdate) {
      els.updateStateTag.textContent = "可更新";
      els.updateStateTag.classList.add("has-update");
    } else if (rel && rel.ok) {
      els.updateStateTag.textContent = "已是最新";
      els.updateStateTag.classList.add("up-to-date");
    } else {
      els.updateStateTag.textContent = "待检查";
    }

    // 元信息行
    const metaParts = [];
    if (rel && rel.ok) {
      if (rel.published_at) {
        const d = formatPublishDate(rel.published_at);
        if (d) metaParts.push(`发布日期：${d}`);
      }
      if (rel.asset_name) {
        const sizeTxt = formatFileSize(rel.asset_size);
        metaParts.push(sizeTxt ? `安装包：${rel.asset_name}（${sizeTxt}）` : `安装包：${rel.asset_name}`);
      }
      if (!rel.has_update) {
        metaParts.push("当前已运行最新正式版本。");
      }
    } else if (state.updateCheckBusy) {
      metaParts.push("正在连接 GitHub Releases 查询最新版本…");
    } else {
      metaParts.push("点击「重新检查」查询 GitHub Releases 最新版本。");
    }
    els.updateMetaLine.textContent = metaParts.join(" · ");

    // 错误提示
    const errText = st.error || (rel && !rel.ok ? rel.error : "");
    if (errText) {
      els.updateErrorBox.textContent = errText;
      els.updateErrorBox.classList.remove("hidden");
    } else {
      els.updateErrorBox.textContent = "";
      els.updateErrorBox.classList.add("hidden");
    }

    // 自更新能力降级提示（源码模式 / 只读目录 / 缺资产）
    const canSelf = hasUpdate ? Boolean(rel.can_self_update && cap.can_self_update !== false) : Boolean(cap.can_self_update);
    const selfReason = (rel && rel.self_update_reason) || cap.reason || "";
    if (hasUpdate && !canSelf && selfReason) {
      els.updateCapabilityNotice.textContent = selfReason;
      els.updateCapabilityNotice.classList.remove("hidden");
    } else {
      els.updateCapabilityNotice.textContent = "";
      els.updateCapabilityNotice.classList.add("hidden");
    }

    // 更新日志
    const notes = (rel && rel.ok && rel.release_notes) ? rel.release_notes.trim() : "";
    if (notes) {
      els.updateNotesBox.textContent = notes;
      els.updateNotesWrap.classList.remove("hidden");
    } else {
      els.updateNotesBox.textContent = "";
      els.updateNotesWrap.classList.add("hidden");
    }

    // 下载 / 校验进度区
    const showProgress = busyDownload || phase === "ready" || isApplying;
    els.updateProgressBox.classList.toggle("hidden", !showProgress);
    if (showProgress) {
      els.updateProgressLabel.textContent = st.message || "处理中…";
      const pct = Math.max(0, Math.min(100, Number(st.percent || 0)));
      els.updateProgressFill.style.width = `${pct}%`;
      if (phase === "downloading") {
        const doneTxt = formatFileSize(st.downloaded_bytes) || "0 B";
        const totalTxt = formatFileSize(st.total_bytes);
        els.updateProgressMeta.textContent = totalTxt
          ? `${doneTxt} / ${totalTxt} (${pct.toFixed(0)}%)`
          : doneTxt;
      } else {
        els.updateProgressMeta.textContent = `${pct.toFixed(0)}%`;
      }
      if (phase === "ready") {
        els.updateVerifyBadge.textContent = st.sha256_verified
          ? "✓ 已通过 SHA-256 完整性校验 · 替换时自动保留 data/profiles.json 且不关闭正在运行的隔离 Edge"
          : "✓ 更新包已校验结构并解压就绪 · 替换时自动保留 data/profiles.json";
        els.updateVerifyBadge.classList.remove("hidden");
      } else {
        els.updateVerifyBadge.classList.add("hidden");
      }
    }

    // 底部按钮状态
    const ignored = state.data?.settings?.ignored_update_version || st.ignored_version || "";
    const showIgnore = hasUpdate && !busyDownload && !isApplying && phase !== "ready" && rel.latest_version !== ignored;
    els.updateIgnoreBtn.classList.toggle("hidden", !showIgnore);
    els.updateOpenGithubBtn.disabled = isApplying;

    els.updateRecheckBtn.classList.toggle("hidden", busyDownload || isApplying || phase === "ready");
    els.updateRecheckBtn.disabled = state.updateCheckBusy;
    els.updateRecheckBtn.textContent = state.updateCheckBusy ? "检查中…" : "重新检查";

    els.updateCancelDownloadBtn.classList.toggle("hidden", !busyDownload);
    els.updateDownloadBtn.classList.toggle("hidden", !(hasUpdate && canSelf && !busyDownload && phase !== "ready" && !isApplying));
    els.updateApplyBtn.classList.toggle("hidden", !(phase === "ready" || isApplying));
    els.updateApplyBtn.disabled = isApplying;
    els.updateApplyBtn.textContent = isApplying ? "正在重启并应用更新…" : "立即重启并更新";

    els.updateCloseBtn.disabled = isApplying;
    els.updateCloseBtn.textContent = phase === "ready" ? "稍后重启" : "关闭";
    els.updateCloseIconBtn.disabled = isApplying;
  }

  function openUpdateModal() {
    els.updateModal.classList.remove("hidden");
    renderUpdateModal();
    const phase = state.updateStatus?.phase || "idle";
    if (["downloading", "verifying", "extracting"].includes(phase)) {
      startUpdatePolling();
    }
  }

  function closeUpdateModal() {
    if (state.updateStatus?.phase === "applying") return;
    els.updateModal.classList.add("hidden");
  }

  async function triggerUpdateCheck({ silent = false, openModalOnUpdate = false } = {}) {
    if (state.updateCheckBusy || !api()) return;
    state.updateCheckBusy = true;
    renderSettingsUpdateSummary();
    if (!els.updateModal.classList.contains("hidden")) {
      renderUpdateModal();
    }
    try {
      const res = await api().check_for_updates();
      state.updateStatus = res.status || state.updateStatus;
      renderUpdateIndicators();
      const rel = res.release || state.updateStatus?.release;
      if (res.ok && rel) {
        if (rel.has_update) {
          if (openModalOnUpdate) {
            closeModal("settingsModal");
            openUpdateModal();
          } else if (!silent) {
            renderUpdateModal();
          }
        } else if (!silent) {
          showToast(`当前已是最新版本（v${state.data?.version || rel.current_version}）。`, "success");
        }
      } else if (!silent) {
        showToast(res.error || "检查更新失败，请检查网络或系统代理。", "error", 4800);
      }
    } catch (err) {
      if (!silent) {
        showToast(`检查更新失败：${err}`, "error", 4800);
      }
    } finally {
      state.updateCheckBusy = false;
      renderSettingsUpdateSummary();
      if (!els.updateModal.classList.contains("hidden")) {
        renderUpdateModal();
      }
    }
  }

  async function onStartUpdateDownload() {
    if (!api()) return;
    const res = await api().start_update_download();
    if (res.status) state.updateStatus = res.status;
    renderUpdateIndicators();
    renderUpdateModal();
    if (!res.ok) {
      showToast(res.error || "无法开始下载更新。", "error", 4500);
      return;
    }
    if (res.already_ready) {
      showToast("更新包已就绪，可直接点击重启并更新。", "info");
      return;
    }
    startUpdatePolling();
  }

  async function onCancelUpdateDownload() {
    if (!api()) return;
    stopUpdatePolling();
    const res = await api().cancel_update_download();
    if (res.status) state.updateStatus = res.status;
    renderUpdateIndicators();
    renderUpdateModal();
    showToast("已取消更新下载。", "info");
  }

  async function onApplyDownloadedUpdate() {
    if (!api()) return;
    els.updateApplyBtn.disabled = true;
    const res = await api().apply_downloaded_update();
    if (!res.ok) {
      els.updateApplyBtn.disabled = false;
      showToast(res.error || "启动更新程序失败。", "error", 5000);
      return;
    }
    state.updateStatus = {
      ...(state.updateStatus || {}),
      phase: "applying",
      message: res.message || "正在退出并应用更新，完成后将自动重启…",
      percent: 100,
    };
    renderUpdateIndicators();
    renderUpdateModal();
    showToast(res.message || "正在重启并应用更新…", "info", 5000);
  }

  async function onIgnoreUpdateVersion() {
    const ver = state.updateStatus?.release?.latest_version || "";
    if (!ver || !api()) return;
    const res = await api().ignore_update_version(ver);
    if (!res.ok) {
      showToast(res.message || "操作失败。", "error");
      return;
    }
    if (res.state) {
      state.data = { ...state.data, settings: res.state.settings };
    }
    if (state.updateStatus) {
      state.updateStatus.ignored_version = ver;
    }
    renderUpdateIndicators();
    closeUpdateModal();
    showToast(res.message || `已忽略 v${ver} 更新提醒。`, "info");
  }

  async function onOpenReleasePage() {
    if (!api()) return;
    const url = state.updateStatus?.release?.release_url || "";
    const res = await api().open_release_page(url);
    if (!res.ok) {
      showToast(res.message || "无法打开 GitHub Releases 页面。", "error");
    }
  }

  function closeModal(modalId) {
    document.getElementById(modalId)?.classList.add("hidden");
  }

  function closeAnyOpenModal() {
    if (!els.cardActionMenu.classList.contains("hidden")) {
      closeCardActionMenu();
      return true;
    }
    if (!els.totpModal.classList.contains("hidden")) {
      closeTotpModal();
      return true;
    }
    if (!els.codexModal.classList.contains("hidden")) {
      closeCodexModal();
      return true;
    }
    if (!els.updateModal.classList.contains("hidden")) {
      closeUpdateModal();
      return true;
    }
    for (const id of ["profileModal", "deleteModal", "settingsModal"]) {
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
    els.updateBadgeBtn.addEventListener("click", openUpdateModal);
    els.settingsCheckUpdateBtn.addEventListener("click", () => {
      triggerUpdateCheck({ silent: false, openModalOnUpdate: true });
    });
    els.settingsOpenUpdateBtn.addEventListener("click", () => {
      closeModal("settingsModal");
      openUpdateModal();
    });
    els.updateCloseIconBtn.addEventListener("click", closeUpdateModal);
    els.updateCloseBtn.addEventListener("click", closeUpdateModal);
    els.updateRecheckBtn.addEventListener("click", () => {
      triggerUpdateCheck({ silent: false, openModalOnUpdate: false });
    });
    els.updateDownloadBtn.addEventListener("click", onStartUpdateDownload);
    els.updateCancelDownloadBtn.addEventListener("click", onCancelUpdateDownload);
    els.updateApplyBtn.addEventListener("click", onApplyDownloadedUpdate);
    els.updateIgnoreBtn.addEventListener("click", onIgnoreUpdateVersion);
    els.updateOpenGithubBtn.addEventListener("click", onOpenReleasePage);
    els.updateModal.addEventListener("click", (e) => {
      if (e.target === els.updateModal) closeUpdateModal();
    });
    els.openTotpToolFromSettingsBtn.addEventListener("click", () => {
      closeModal("settingsModal");
      openTotpModal("");
    });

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
      if (btn.dataset.action === "card-menu") {
        e.stopPropagation();
        openCardActionMenu(btn.dataset.id, btn);
        return;
      }
      closeCardActionMenu();
      handleCardAction(btn.dataset.action, btn.dataset.id);
    });

    els.cardActionMenu.addEventListener("click", (e) => {
      const item = e.target.closest("[data-menu-action]");
      if (!item) return;
      const action = item.dataset.menuAction;
      const id = item.dataset.id;
      closeCardActionMenu();
      handleCardAction(action, id);
    });

    document.addEventListener("click", (e) => {
      if (!els.cardActionMenu.classList.contains("hidden")) {
        if (!els.cardActionMenu.contains(e.target) && !e.target.closest('[data-action="card-menu"]')) {
          closeCardActionMenu();
        }
      }
    });
    window.addEventListener("resize", closeCardActionMenu);
    document.addEventListener("scroll", closeCardActionMenu, true);

    els.profilesContainer.addEventListener("dblclick", (e) => {
      if (e.target.closest("button")) return;
      const card = e.target.closest("[data-card-id]");
      if (card) handleCardAction("launch", card.dataset.cardId);
    });

    // 关闭弹窗按钮与遮罩点击
    document.querySelectorAll("[data-close-modal]").forEach((btn) => {
      btn.addEventListener("click", () => closeModal(btn.dataset.closeModal));
    });
    for (const modalEl of [els.profileModal, els.deleteModal, els.settingsModal]) {
      modalEl.addEventListener("click", (e) => {
        if (e.target === modalEl) modalEl.classList.add("hidden");
      });
    }

    // 新建/编辑表单联动
    els.fieldName.addEventListener("input", onProfileNameInput);
    els.fieldUrl.addEventListener("input", schedulePreviewUpdate);
    els.fieldAppMode.addEventListener("change", () => { updateAdvancedSummaryBadge(); schedulePreviewUpdate(); });
    els.fieldAllowMsSync.addEventListener("change", () => { updateAdvancedSummaryBadge(); schedulePreviewUpdate(); });
    els.fieldDisableExtensions.addEventListener("change", () => { updateAdvancedSummaryBadge(); schedulePreviewUpdate(); });
    els.fieldProxy.addEventListener("input", () => { updateAdvancedSummaryBadge(); schedulePreviewUpdate(); });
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
    els.fieldTotpSecret.addEventListener("input", scheduleProfileTotpPreview);
    els.toggleTotpVisBtn.addEventListener("click", () => {
      const hidden = els.fieldTotpSecret.type === "password";
      els.fieldTotpSecret.type = hidden ? "text" : "password";
      els.toggleTotpVisBtn.textContent = hidden ? "隐藏" : "显示";
    });
    els.clearTotpBtn.addEventListener("click", () => {
      state.totpClearRequested = true;
      els.fieldTotpSecret.value = "";
      els.profileTotpPreview.classList.add("hidden");
      els.clearTotpBtn.classList.add("hidden");
      els.totpFieldHint.textContent = "已标记清除 2FA 密钥；点击「保存配置」后将从该配置移除。";
    });

    // 本地 2FA 弹窗事件
    els.totpCloseIconBtn.addEventListener("click", closeTotpModal);
    els.totpCloseBtn.addEventListener("click", closeTotpModal);
    els.totpPopoutFloatBtn.addEventListener("click", async () => {
      const selectedPid = state.totpTab === "bound" ? (els.totpProfileSelect.value || state.totpProfileId || "") : "";
      closeTotpModal();
      const res = await api().open_totp_float_window(selectedPid);
      showToast(res.message || (res.ok ? "已弹出锁定置顶 2FA 浮窗" : "打开浮窗失败"), res.ok ? "success" : "error", 2800);
    });
    els.totpModal.addEventListener("click", (e) => {
      if (e.target === els.totpModal) closeTotpModal();
    });
    els.totpModeTabs.addEventListener("click", (e) => {
      const tab = e.target.closest(".mode-tab");
      if (!tab) return;
      syncTotpTabs(tab.dataset.totpTab);
      refreshTotpModalCode();
      if (state.totpTab === "adhoc") els.totpAdhocInput.focus();
    });
    els.totpSwitchAdhocBtn.addEventListener("click", () => {
      syncTotpTabs("adhoc");
      refreshTotpModalCode();
      els.totpAdhocInput.focus();
    });
    els.totpProfileSelect.addEventListener("change", () => {
      state.totpProfileId = els.totpProfileSelect.value;
      refreshTotpModalCode();
    });
    els.totpEditProfileBtn.addEventListener("click", () => {
      const prof = findProfile(els.totpProfileSelect.value || state.totpProfileId);
      closeTotpModal();
      if (prof) openProfileModal(prof);
    });
    els.totpAdhocInput.addEventListener("input", () => refreshTotpModalCode());
    els.totpAdhocToggleVisBtn.addEventListener("click", () => {
      const hidden = els.totpAdhocInput.type === "password";
      els.totpAdhocInput.type = hidden ? "text" : "password";
      els.totpAdhocToggleVisBtn.textContent = hidden ? "隐藏" : "显示";
    });
    els.totpAdhocClearBtn.addEventListener("click", () => {
      els.totpAdhocInput.value = "";
      refreshTotpModalCode();
      els.totpAdhocInput.focus();
    });
    els.totpCodeBoxBtn.addEventListener("click", () => copyTotpCode(state.totpLastCode, "验证码"));
    els.totpCopyBtn.addEventListener("click", () => copyTotpCode(state.totpLastCode, "验证码"));
    els.totpNextCodeBtn.addEventListener("click", () => copyTotpCode(state.totpLastNextCode, "下一组验证码"));
    els.clearSubDateBtn.addEventListener("click", () => {
      els.fieldSubExpires.value = "";
      els.resetSubAutoBtn.classList.add("hidden");
    });
    els.resetSubAutoBtn.addEventListener("click", () => {
      els.fieldSubExpires.value = "";
      els.resetSubAutoBtn.classList.add("hidden");
      els.subExpiresHint.textContent = "保存后将清空手动覆盖，下次刷新 Codex 额度时自动识别填充。";
    });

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

    // Codex 主台折叠、额度刷新与安全回焦触发事件
    els.dashDesktopActionBtn.addEventListener("click", triggerCodexDesktopRestart);
    els.refreshCodexQuotaBtn.addEventListener("click", () => refreshCodexQuota({ manual: true }));
    els.miniRefreshQuotaBtn.addEventListener("click", () => refreshCodexQuota({ manual: true }));
    els.collapseDashBtn.addEventListener("click", () => {
      state.dashboardCollapsed = true;
      localStorage.setItem("edgepod_dash_collapsed", "1");
      renderCodexDashboard();
    });
    els.expandDashBtn.addEventListener("click", () => {
      state.dashboardCollapsed = false;
      localStorage.setItem("edgepod_dash_collapsed", "0");
      renderCodexDashboard();
    });
    window.addEventListener("focus", () => {
      if (!state.data?.settings?.quota_refresh_on_focus) return;
      if (!state.data?.codex_exe || state.quotaAutoPausedByError) return;
      // 窗口回焦冷却：严格要求距上次查询 >= 15 分钟
      const minFocusGapMs = 15 * 60 * 1000;
      if (state.lastQuotaQueryMs > 0 && Date.now() - state.lastQuotaQueryMs >= minFocusGapMs) {
        refreshCodexQuota({ manual: false, force: false });
      }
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
