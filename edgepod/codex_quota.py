"""Codex 官方额度查询（codex app-server / codex login status）与 Usage 剪贴板解析。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
import json
import os
import queue
import re
import subprocess
import threading
import time
from typing import Any

from . import __version__
from .codex_integration import CREATE_NO_WINDOW, strip_ansi
from .models import QuotaSnapshot, QuotaWindow, utc_now_iso


CODEX_USAGE_URL = "https://chatgpt.com/codex/settings/usage"

_MONTH_MAP = {
    "jan": 1, "january": 1,
    "feb": 2, "february": 2,
    "mar": 3, "march": 3,
    "apr": 4, "april": 4,
    "may": 5,
    "jun": 6, "june": 6,
    "jul": 7, "july": 7,
    "aug": 8, "august": 8,
    "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10,
    "nov": 11, "november": 11,
    "dec": 12, "december": 12,
}

_PRIMARY_HEADER_RE = re.compile(
    r"(5\s*[-–]?\s*hours?|5\s*h\b|5\s*小时|五小时|session\s+limit|会话限额)",
    re.IGNORECASE,
)
_SECONDARY_HEADER_RE = re.compile(
    r"(weekly|7\s*[-–]?\s*days?|7\s*d\b|7\s*天|每周|周限额|周额度|本周)",
    re.IGNORECASE,
)
_PERCENT_RE = re.compile(r"(\d{1,3}(?:\.\d+)?)\s*%")
_REMAINING_HINT_RE = re.compile(r"(remaining|left|available|剩余|可用)", re.IGNORECASE)
_USED_HINT_RE = re.compile(r"(used|consumed|spent|已用|已使用|使用率)", re.IGNORECASE)
_RESET_LINE_HINT_RE = re.compile(r"(reset|重置|刷新|恢复)", re.IGNORECASE)


@dataclass
class CodexActiveQuotaResult:
    """当前生效 Codex 账号状态与额度查询结果。"""

    ok: bool
    mode: str  # "full" | "partial" | "status_only" | "not_logged_in" | "unavailable"
    logged_in: bool
    status_text: str = ""
    account_type: str = ""
    account_email: str = ""
    plan_type: str = ""
    workspace_name: str = ""
    ordinary_usage_allowed: bool | None = None
    snapshot: QuotaSnapshot | None = None
    degraded_reason: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "mode": self.mode,
            "logged_in": self.logged_in,
            "status_text": self.status_text,
            "account_type": self.account_type,
            "account_email": self.account_email,
            "plan_type": self.plan_type,
            "workspace_name": self.workspace_name,
            "ordinary_usage_allowed": self.ordinary_usage_allowed,
            "snapshot": self.snapshot.to_dict() if self.snapshot else None,
            "degraded_reason": self.degraded_reason,
        }


def query_codex_login_status(codex_exe: str, *, timeout: float = 6.0) -> tuple[bool, str]:
    """调用官方 `codex login status` 获取登录状态文本。"""
    creationflags = CREATE_NO_WINDOW if os.name == "nt" else 0
    proc = subprocess.run(
        [codex_exe, "login", "status"],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        creationflags=creationflags,
    )
    output = strip_ansi(proc.stdout or "").strip()
    first_line = next((ln.strip() for ln in output.splitlines() if ln.strip()), "")
    lower = output.lower()
    if proc.returncode == 0 and "not logged in" not in lower:
        return True, first_line or "已登录 Codex"
    return False, first_line or "当前未登录 Codex"


def _parse_rate_limit_window(raw: Any, default_mins: int) -> QuotaWindow | None:
    if not isinstance(raw, dict):
        return None
    used_raw = raw.get("usedPercent")
    used: float | None = None
    if used_raw is not None:
        try:
            used = max(0.0, min(100.0, float(used_raw)))
        except (TypeError, ValueError):
            used = None

    dur_raw = raw.get("windowDurationMins")
    dur = default_mins
    if dur_raw is not None:
        try:
            dur = int(dur_raw)
        except (TypeError, ValueError):
            dur = default_mins

    resets_raw = raw.get("resetsAt")
    resets_at: int | None = None
    if resets_raw is not None:
        try:
            resets_at = int(resets_raw)
        except (TypeError, ValueError):
            resets_at = None

    if used is None and resets_at is None:
        return None
    return QuotaWindow(
        used_percent=used,
        window_duration_mins=dur,
        resets_at=resets_at,
    )


def query_codex_app_server(codex_exe: str, *, timeout: float = 8.0) -> dict[str, Any]:
    """通过官方 `codex app-server --stdio` JSON-RPC 查询账号与限额信息。"""
    creationflags = CREATE_NO_WINDOW if os.name == "nt" else 0
    proc = subprocess.Popen(
        [codex_exe, "app-server", "--stdio"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
        creationflags=creationflags,
    )

    msg_queue: queue.Queue[dict[str, Any] | None] = queue.Queue()

    def _reader() -> None:
        assert proc.stdout is not None
        try:
            for raw_line in proc.stdout:
                line = raw_line.strip()
                if not line:
                    continue
                try:
                    parsed = json.loads(line)
                    if isinstance(parsed, dict):
                        msg_queue.put(parsed)
                except json.JSONDecodeError:
                    continue
        finally:
            msg_queue.put(None)

    reader_thread = threading.Thread(target=_reader, daemon=True)
    reader_thread.start()

    responses: dict[int, dict[str, Any]] = {}
    try:
        assert proc.stdin is not None
        requests = [
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {"clientInfo": {"name": "EdgePod", "version": __version__}},
            },
            {"jsonrpc": "2.0", "method": "initialized", "params": {}},
            {"jsonrpc": "2.0", "id": 2, "method": "account/read", "params": {"refreshToken": False}},
            {"jsonrpc": "2.0", "id": 3, "method": "account/rateLimits/read", "params": {}},
        ]
        for req in requests:
            proc.stdin.write(json.dumps(req) + "\n")
        proc.stdin.flush()

        deadline = time.monotonic() + max(2.0, timeout)
        while len(responses) < 3:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            try:
                item = msg_queue.get(timeout=min(0.25, remaining))
            except queue.Empty:
                if proc.poll() is not None:
                    break
                continue
            if item is None:
                break
            mid = item.get("id")
            if isinstance(mid, int) and mid in (1, 2, 3):
                responses[mid] = item
    finally:
        for pipe in (proc.stdin, proc.stdout):
            if pipe is not None:
                try:
                    pipe.close()
                except Exception:
                    pass
        if proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=2)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass

    return responses


def query_codex_active_status(codex_exe: str | None) -> CodexActiveQuotaResult:
    """查询当前生效 Codex 账号状态与额度；若 app-server 不可用则自动降级为 codex login status。"""
    if not codex_exe or not os.path.isfile(codex_exe):
        return CodexActiveQuotaResult(
            ok=False,
            mode="unavailable",
            logged_in=False,
            status_text="未检测到本机 codex CLI",
            degraded_reason="未找到 codex.exe，请在设置中指定路径。",
        )

    app_server_error = ""
    try:
        responses = query_codex_app_server(codex_exe, timeout=8.0)
        acc_resp = responses.get(2, {})
        rl_resp = responses.get(3, {})

        acc_result = acc_resp.get("result") if isinstance(acc_resp, dict) else None
        rl_result = rl_resp.get("result") if isinstance(rl_resp, dict) else None

        if isinstance(acc_result, dict):
            account = acc_result.get("account")
            if account is None:
                return CodexActiveQuotaResult(
                    ok=True,
                    mode="not_logged_in",
                    logged_in=False,
                    status_text="当前未登录 Codex",
                )

            acc_type = str(account.get("type") or "").strip()
            email = str(account.get("email") or "").strip()
            plan_type = str(account.get("planType") or "").strip()
            workspace = str(account.get("workspaceName") or "").strip()

            primary: QuotaWindow | None = None
            secondary: QuotaWindow | None = None
            credits_balance = ""
            ordinary_allowed: bool | None = None
            degraded = ""

            if isinstance(rl_result, dict):
                ordinary_allowed = rl_result.get("ordinaryUsageAllowed")
                rate_limits = rl_result.get("rateLimits")
                if not isinstance(rate_limits, dict):
                    by_id = rl_result.get("rateLimitsByLimitId")
                    if isinstance(by_id, dict):
                        rate_limits = by_id.get("codex") or next(
                            (v for v in by_id.values() if isinstance(v, dict)), None
                        )
                if isinstance(rate_limits, dict):
                    primary = _parse_rate_limit_window(rate_limits.get("primary"), 300)
                    secondary = _parse_rate_limit_window(rate_limits.get("secondary"), 10080)
                    if not plan_type:
                        plan_type = str(rate_limits.get("planType") or "").strip()
                    credits = rate_limits.get("credits")
                    if isinstance(credits, dict) and credits.get("hasCredits"):
                        credits_balance = str(credits.get("balance") or "").strip()
            else:
                rl_err = rl_resp.get("error") if isinstance(rl_resp, dict) else None
                degraded = (
                    f"额度接口暂不可用（{rl_err.get('message', '未返回数据') if isinstance(rl_err, dict) else '超时'}）"
                )

            snapshot = QuotaSnapshot(
                plan_type=plan_type,
                account_email=email,
                primary=primary,
                secondary=secondary,
                credits_balance=credits_balance,
                source="app-server",
                updated_at=utc_now_iso(),
                note=degraded,
            )
            plan_label = f" ({plan_type.upper()})" if plan_type else ""
            status_text = (
                f"已登录 ChatGPT{plan_label}"
                if acc_type.lower() == "chatgpt"
                else f"已登录 ({acc_type or 'Codex'})"
            )
            return CodexActiveQuotaResult(
                ok=True,
                mode="full" if (primary or secondary) else "partial",
                logged_in=True,
                status_text=status_text,
                account_type=acc_type,
                account_email=email,
                plan_type=plan_type,
                workspace_name=workspace,
                ordinary_usage_allowed=ordinary_allowed,
                snapshot=snapshot,
                degraded_reason=degraded,
            )

        app_server_error = "app-server 未返回账号字段"
    except Exception as exc:
        app_server_error = str(exc)

    # 优雅降级：回退到官方 `codex login status`
    try:
        logged_in, status_text = query_codex_login_status(codex_exe)
        return CodexActiveQuotaResult(
            ok=True,
            mode="status_only" if logged_in else "not_logged_in",
            logged_in=logged_in,
            status_text=status_text,
            degraded_reason=f"已降级为仅登录状态（{app_server_error}）" if app_server_error else "",
        )
    except Exception as exc:
        return CodexActiveQuotaResult(
            ok=False,
            mode="unavailable",
            logged_in=False,
            status_text="查询 Codex 状态失败",
            degraded_reason=str(exc),
        )


# ---- 剪贴板 Usage 页面文本解析 ----


def _parse_relative_delta(text: str) -> timedelta | None:
    """解析相对重置时长，如 '3h 25m', '2 days 4 hours', '3小时25分钟后重置'。"""
    days = 0
    hours = 0
    mins = 0
    matched = False

    for val in re.findall(r"(\d+)\s*(?:days?|d\b|天)", text, re.IGNORECASE):
        days += int(val)
        matched = True
    for val in re.findall(r"(\d+)\s*(?:hours?|hrs?|h\b|小时|钟头)", text, re.IGNORECASE):
        hours += int(val)
        matched = True
    for val in re.findall(r"(\d+)\s*(?:minutes?|mins?|m\b|分钟|分(?!钟))", text, re.IGNORECASE):
        mins += int(val)
        matched = True

    if not matched:
        if re.search(r"<\s*1\s*(?:min|minute|分钟)", text, re.IGNORECASE):
            return timedelta(minutes=1)
        return None
    return timedelta(days=days, hours=hours, minutes=mins)


def _apply_ampm(hour: int, ampm: str | None) -> int:
    if not ampm:
        return hour
    tag = ampm.strip().lower()
    if tag in ("pm", "下午", "晚上"):
        if hour < 12:
            return hour + 12
    elif tag in ("am", "上午", "凌晨"):
        if hour == 12:
            return 0
    return hour


def _parse_absolute_reset_ts(text: str, now_dt: datetime) -> int | None:
    """解析常见中英文绝对重置时间（如 'Dec 22, 2026 3:45 PM', '12月22日 15:45', '今天 23:30'）。"""
    # 1) ISO / YYYY-MM-DD HH:MM
    m = re.search(r"(20\d{2})[-/](\d{1,2})[-/](\d{1,2})[T\s]+(\d{1,2}):(\d{2})", text)
    if m:
        try:
            dt = datetime(int(m.group(1)), int(m.group(2)), int(m.group(3)), int(m.group(4)), int(m.group(5)))
            return int(dt.timestamp())
        except ValueError:
            pass

    # 2) 中文日期：2026年12月22日 (下午)? 3:45 或 12月22日 15:45
    m = re.search(
        r"(?:(20\d{2})\s*年\s*)?(\d{1,2})\s*月\s*(\d{1,2})\s*[日号]?\s*(?:(上午|下午|凌晨|晚上)\s*)?(\d{1,2}):(\d{2})",
        text,
    )
    if m:
        year = int(m.group(1)) if m.group(1) else now_dt.year
        month = int(m.group(2))
        day = int(m.group(3))
        hour = _apply_ampm(int(m.group(5)), m.group(4))
        minute = int(m.group(6))
        try:
            dt = datetime(year, month, day, hour, minute)
            if not m.group(1) and dt < now_dt - timedelta(days=2):
                dt = datetime(year + 1, month, day, hour, minute)
            return int(dt.timestamp())
        except ValueError:
            pass

    # 3) 英文月日：Dec 22(, 2026)? (at)? 3:45 PM / Dec 22 15:45
    m = re.search(
        r"\b(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.?\s+(\d{1,2})(?:,?\s*(20\d{2}))?(?:,?\s*(?:at\s+)?)(\d{1,2}):(\d{2})(?:\s*(AM|PM))?\b",
        text,
        re.IGNORECASE,
    )
    if m:
        month = _MONTH_MAP.get(m.group(1).lower()[:3], 0)
        day = int(m.group(2))
        year = int(m.group(3)) if m.group(3) else now_dt.year
        hour = _apply_ampm(int(m.group(4)), m.group(6))
        minute = int(m.group(5))
        if month:
            try:
                dt = datetime(year, month, day, hour, minute)
                if not m.group(3) and dt < now_dt - timedelta(days=2):
                    dt = datetime(year + 1, month, day, hour, minute)
                return int(dt.timestamp())
            except ValueError:
                pass

    # 4) 今天 / 明天 / today / tomorrow + HH:MM (AM/PM)
    m = re.search(
        r"(today|tomorrow|今天|明天)?\s*(?:at\s+)?(?:(上午|下午|凌晨|晚上)\s*)?(\d{1,2}):(\d{2})(?:\s*(AM|PM))?",
        text,
        re.IGNORECASE,
    )
    if m and (m.group(1) or m.group(2) or m.group(5) or _RESET_LINE_HINT_RE.search(text)):
        day_hint = (m.group(1) or "").lower()
        ampm = m.group(2) or m.group(5)
        hour = _apply_ampm(int(m.group(3)), ampm)
        minute = int(m.group(4))
        if 0 <= hour <= 23 and 0 <= minute <= 59:
            base_date = now_dt.date()
            if day_hint in ("tomorrow", "明天"):
                base_date = base_date + timedelta(days=1)
            dt = datetime(base_date.year, base_date.month, base_date.day, hour, minute)
            if not day_hint and dt < now_dt - timedelta(minutes=2):
                dt = dt + timedelta(days=1)
            return int(dt.timestamp())

    return None


def _parse_reset_from_segment(lines: list[str], now_dt: datetime) -> tuple[int | None, str]:
    for line in lines:
        if not _RESET_LINE_HINT_RE.search(line):
            continue
        rel = _parse_relative_delta(line)
        if rel is not None:
            return int((now_dt + rel).timestamp()), line.strip()
        abs_ts = _parse_absolute_reset_ts(line, now_dt)
        if abs_ts is not None:
            return abs_ts, line.strip()
        return None, line.strip()
    return None, ""


def _parse_window_segment(
    lines: list[str],
    default_mins: int,
    now_dt: datetime,
    *,
    global_remaining_bias: bool,
) -> QuotaWindow | None:
    used_percent: float | None = None
    for idx, line in enumerate(lines):
        m = _PERCENT_RE.search(line)
        if not m:
            continue
        val = max(0.0, min(100.0, float(m.group(1))))
        context = line
        if idx > 0:
            context = f"{lines[idx - 1]} {context}"
        if idx + 1 < len(lines):
            context = f"{context} {lines[idx + 1]}"

        if _USED_HINT_RE.search(line):
            used_percent = val
        elif _REMAINING_HINT_RE.search(line):
            used_percent = round(100.0 - val, 1)
        elif _USED_HINT_RE.search(context) and not _REMAINING_HINT_RE.search(context):
            used_percent = val
        elif _REMAINING_HINT_RE.search(context) or global_remaining_bias:
            used_percent = round(100.0 - val, 1)
        else:
            used_percent = val
        break

    resets_at, reset_text = _parse_reset_from_segment(lines, now_dt)
    if used_percent is None and resets_at is None and not reset_text:
        return None
    return QuotaWindow(
        used_percent=used_percent,
        window_duration_mins=default_mins,
        resets_at=resets_at,
        reset_text=reset_text,
    )


def _detect_plan_from_text(text: str) -> str:
    for pattern, plan in (
        (r"\bChatGPT\s+Pro\b|\bPro\s+plan\b", "pro"),
        (r"\bChatGPT\s+Plus\b|\bPlus\s+plan\b", "plus"),
        (r"\bChatGPT\s+Team\b|\bTeam\s+plan\b", "team"),
        (r"\bChatGPT\s+Enterprise\b|\bEnterprise\s+plan\b", "enterprise"),
        (r"\bChatGPT\s+Free\b|\bFree\s+plan\b", "free"),
    ):
        if re.search(pattern, text, re.IGNORECASE):
            return plan
    return ""


def parse_usage_clipboard_text(raw_text: str, *, now_ts: float | None = None) -> QuotaSnapshot:
    """解析用户从 https://chatgpt.com/codex/settings/usage 复制的页面文本。"""
    cleaned = strip_ansi(raw_text or "").replace("\r\n", "\n").replace("\r", "\n")
    lines = [ln.strip() for ln in cleaned.splitlines() if ln.strip()]
    if not lines:
        raise ValueError("剪贴板内容为空。请先打开 Usage 页面并复制额度区域文本。")

    now_dt = datetime.fromtimestamp(now_ts if now_ts is not None else time.time())
    global_remaining_bias = bool(_REMAINING_HINT_RE.search(cleaned)) and not bool(
        _USED_HINT_RE.search(cleaned)
    )

    primary_idx = next((i for i, ln in enumerate(lines) if _PRIMARY_HEADER_RE.search(ln)), None)
    secondary_idx = next((i for i, ln in enumerate(lines) if _SECONDARY_HEADER_RE.search(ln)), None)

    primary: QuotaWindow | None = None
    secondary: QuotaWindow | None = None

    if primary_idx is not None:
        end = (
            secondary_idx
            if (secondary_idx is not None and secondary_idx > primary_idx)
            else min(len(lines), primary_idx + 6)
        )
        primary = _parse_window_segment(
            lines[primary_idx:end], 300, now_dt, global_remaining_bias=global_remaining_bias
        )

    if secondary_idx is not None:
        end = (
            primary_idx
            if (primary_idx is not None and primary_idx > secondary_idx)
            else min(len(lines), secondary_idx + 6)
        )
        secondary = _parse_window_segment(
            lines[secondary_idx:end], 10080, now_dt, global_remaining_bias=global_remaining_bias
        )

    if primary is None and secondary is None:
        raise ValueError(
            "未能在剪贴板文本中识别到 5 小时限额或周限额信息。"
            "请确认已从 ChatGPT Codex Usage 页面复制包含「5-hour / Weekly / 5小时 / 每周」与百分比的文本。"
        )

    return QuotaSnapshot(
        plan_type=_detect_plan_from_text(cleaned),
        primary=primary,
        secondary=secondary,
        source="clipboard",
        updated_at=utc_now_iso(),
    )
