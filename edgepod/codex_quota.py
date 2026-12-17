"""Codex 官方额度与登录状态查询（codex app-server，失败自动优雅降级为 codex login status）。"""

from __future__ import annotations

import base64
from dataclasses import dataclass
from datetime import datetime
import json
import os
from pathlib import Path
import queue
import subprocess
import threading
import time
from typing import Any

from . import __version__
from .codex_integration import (
    CREATE_NO_WINDOW,
    build_codex_subprocess_argv,
    build_codex_subprocess_env,
    decode_process_bytes,
    is_windows_batch_script,
    strip_ansi,
    terminate_codex_process,
)
from .models import QuotaSnapshot, QuotaWindow, utc_now_iso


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
    subscription_expires_date: str = ""  # YYYY-MM-DD（来自只读 JWT 解码）
    subscription_active_until: str = ""  # 原始 ISO 时间戳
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
            "subscription_expires_date": self.subscription_expires_date,
            "subscription_active_until": self.subscription_active_until,
            "degraded_reason": self.degraded_reason,
        }


def default_codex_auth_path() -> Path:
    """获取本机 Codex auth.json 默认路径（优先尊重 CODEX_HOME 环境变量）。"""
    codex_home = os.environ.get("CODEX_HOME", "").strip()
    if codex_home:
        return Path(codex_home) / "auth.json"
    return Path.home() / ".codex" / "auth.json"


def decode_subscription_expiry_from_jwt(jwt_token: str) -> tuple[str, str]:
    """仅对 JWT payload 做只读 Base64 解码，提取 chatgpt_subscription_active_until。

    返回 (local_yyyy_mm_dd, raw_iso_str)；不校验/不保留任何密钥或令牌原文。
    """
    if not isinstance(jwt_token, str) or jwt_token.count(".") != 2:
        return "", ""
    try:
        payload_b64 = jwt_token.split(".")[1]
        payload_b64 += "=" * (-len(payload_b64) % 4)
        claims = json.loads(base64.urlsafe_b64decode(payload_b64).decode("utf-8"))
        if not isinstance(claims, dict):
            return "", ""
        auth_claim = claims.get("https://api.openai.com/auth")
        if not isinstance(auth_claim, dict):
            return "", ""
        raw_until = str(auth_claim.get("chatgpt_subscription_active_until") or "").strip()
        if not raw_until:
            return "", ""
        dt = datetime.fromisoformat(raw_until.replace("Z", "+00:00"))
        local_date = dt.astimezone().strftime("%Y-%m-%d")
        return local_date, raw_until
    except Exception:
        return "", ""


def read_codex_subscription_expiry(auth_path: Path | None = None) -> tuple[str, str]:
    """只读解码本地 ~/.codex/auth.json 的 id_token 订阅到期时间，失败优雅返回空。"""
    target = auth_path if auth_path is not None else default_codex_auth_path()
    try:
        if not target.is_file():
            return "", ""
        data = json.loads(target.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return "", ""
        tokens = data.get("tokens")
        if not isinstance(tokens, dict):
            return "", ""
        for field_name in ("id_token", "access_token"):
            raw_token = tokens.get(field_name)
            if isinstance(raw_token, str):
                date_str, raw_iso = decode_subscription_expiry_from_jwt(raw_token)
                if date_str:
                    return date_str, raw_iso
        return "", ""
    except Exception:
        return "", ""


def query_codex_login_status(codex_exe: str, *, timeout: float = 6.0) -> tuple[bool, str]:
    """调用官方 `codex login status` 获取登录状态文本（智能 UTF-8/GBK 解码，CLI 异常抛错不污染状态栏）。"""
    is_cmd = is_windows_batch_script(codex_exe)
    creationflags = CREATE_NO_WINDOW if os.name == "nt" else 0
    proc = subprocess.run(
        build_codex_subprocess_argv(codex_exe, ["login", "status"]),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        env=build_codex_subprocess_env() if is_cmd else None,
        timeout=timeout,
        creationflags=creationflags,
    )
    output = strip_ansi(decode_process_bytes(proc.stdout)).strip()
    lines = [ln.strip() for ln in output.splitlines() if ln.strip()]
    non_warn = [ln for ln in lines if not ln.upper().startswith("WARNING:")]
    primary_line = (non_warn[0] if non_warn else (lines[0] if lines else "")).strip()
    lower = output.lower()

    if proc.returncode == 0 and "not logged in" not in lower:
        if "logged in using chatgpt" in lower:
            return True, "已登录 ChatGPT"
        if "logged in using api" in lower:
            return True, "已登录 API Key"
        return True, primary_line[:80] or "已登录 Codex"

    if "not logged in" in lower:
        return False, "当前未登录 Codex"

    # 非 0 退出且不是「未登录」：属于 CLI 执行/环境错误，抛出清晰解码后的异常信息，绝不直接塞进左上角状态胶囊
    err_detail = " ".join((non_warn or lines)[:2])[:180] or f"退出码 {proc.returncode}"
    raise RuntimeError(f"codex CLI 执行失败：{err_detail}")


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


def query_codex_app_server(codex_exe: str, *, timeout: float = 8.0) -> dict[int, dict[str, Any]]:
    """通过官方 `codex app-server --stdio` JSON-RPC 查询账号与限额信息（始终 refreshToken=false）。"""
    is_cmd = is_windows_batch_script(codex_exe)
    creationflags = CREATE_NO_WINDOW if os.name == "nt" else 0
    proc = subprocess.Popen(
        build_codex_subprocess_argv(codex_exe, ["app-server", "--stdio"]),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=build_codex_subprocess_env() if is_cmd else None,
        creationflags=creationflags,
    )

    msg_queue: queue.Queue[dict[str, Any] | None] = queue.Queue()
    stderr_lines: list[str] = []

    def _reader() -> None:
        assert proc.stdout is not None
        try:
            for raw_line in proc.stdout:
                line = decode_process_bytes(raw_line).strip()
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

    def _stderr_reader() -> None:
        if proc.stderr is None:
            return
        try:
            for raw_err in proc.stderr:
                txt = strip_ansi(decode_process_bytes(raw_err)).strip()
                if txt:
                    stderr_lines.append(txt)
                    if len(stderr_lines) > 20:
                        del stderr_lines[:-20]
        except Exception:
            pass
        finally:
            try:
                proc.stderr.close()
            except Exception:
                pass

    reader_thread = threading.Thread(target=_reader, daemon=True)
    stderr_thread = threading.Thread(target=_stderr_reader, daemon=True)
    reader_thread.start()
    stderr_thread.start()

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
            proc.stdin.write((json.dumps(req) + "\n").encode("utf-8"))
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
        terminate_codex_process(proc, is_cmd_wrapper=is_cmd)
        stderr_thread.join(timeout=0.4)

    if 2 not in responses and stderr_lines:
        raise RuntimeError(" ".join(stderr_lines[-2:])[:180])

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
            status_text = (
                "已登录 ChatGPT"
                if acc_type.lower() == "chatgpt"
                else f"已登录 ({acc_type or 'Codex'})"
            )
            sub_date, sub_iso = read_codex_subscription_expiry()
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
                subscription_expires_date=sub_date,
                subscription_active_until=sub_iso,
                degraded_reason=degraded,
            )

        app_server_error = "app-server 未返回账号字段"
    except Exception as exc:
        app_server_error = str(exc)

    # 优雅降级：回退到官方 `codex login status`
    try:
        logged_in, status_text = query_codex_login_status(codex_exe)
        sub_date, sub_iso = read_codex_subscription_expiry() if logged_in else ("", "")
        return CodexActiveQuotaResult(
            ok=True,
            mode="status_only" if logged_in else "not_logged_in",
            logged_in=logged_in,
            status_text=status_text,
            subscription_expires_date=sub_date,
            subscription_active_until=sub_iso,
            degraded_reason=f"已降级为仅登录状态（{app_server_error}）" if app_server_error else "",
        )
    except Exception as exc:
        return CodexActiveQuotaResult(
            ok=False,
            mode="unavailable",
            logged_in=False,
            status_text="Codex CLI 异常",
            degraded_reason=str(exc),
        )
