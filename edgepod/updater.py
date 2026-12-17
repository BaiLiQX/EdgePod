"""GitHub Releases 检查更新、SHA-256 校验与 Windows 便携版安全自更新模块。"""

from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import html
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from typing import Any, Callable
import urllib.error
import urllib.parse
import urllib.request
import uuid
import xml.etree.ElementTree as ET
import zipfile

from . import APP_NAME, __version__
from .models import utc_now_iso
from .storage import app_base_dir


GITHUB_OWNER = "BaiLiQX"
GITHUB_REPO = "EdgePod"
GITHUB_LATEST_RELEASE_API = (
    f"https://api.github.com/repos/{GITHUB_OWNER}/{GITHUB_REPO}/releases/latest"
)
GITHUB_LATEST_RELEASE_WEB = (
    f"https://github.com/{GITHUB_OWNER}/{GITHUB_REPO}/releases/latest"
)
GITHUB_RELEASES_ATOM = (
    f"https://github.com/{GITHUB_OWNER}/{GITHUB_REPO}/releases.atom"
)
GITHUB_RELEASES_PAGE = f"https://github.com/{GITHUB_OWNER}/{GITHUB_REPO}/releases"
USER_AGENT = f"{APP_NAME}/{__version__} (+https://github.com/{GITHUB_OWNER}/{GITHUB_REPO})"

API_TIMEOUT_SEC = 15
DOWNLOAD_TIMEOUT_SEC = 30
DOWNLOAD_CHUNK_SIZE = 64 * 1024
MAX_PACKAGE_BYTES = 250 * 1024 * 1024  # 250 MB 安全上限

_SEMVER_RE = re.compile(
    r"^[vV]?(?P<core>\d+(?:\.\d+)*)(?:-(?P<pre>[0-9A-Za-z.-]+))?(?:\+[0-9A-Za-z.-]+)?$"
)
_SHA256_LINE_RE = re.compile(r"^\s*([0-9a-fA-F]{64})\s+[*]?(.+?)\s*$")
_PROTECTED_TOP_ENTRIES = {"data"}


def is_safe_https_url(url: str) -> bool:
    """仅允许 https:// URL，避免打开或请求不安全协议。"""
    text = (url or "").strip()
    if not text:
        return False
    parsed = urllib.parse.urlparse(text)
    return parsed.scheme.lower() == "https" and bool(parsed.netloc)


def normalize_version_str(raw: str) -> str:
    """规范化版本字符串（去除前导 v/V 与空白）。"""
    text = str(raw or "").strip()
    if text.startswith(("v", "V")):
        text = text[1:].strip()
    return text


def parse_version(raw: str) -> tuple[tuple[int, ...], int, tuple[tuple[int, int | str], ...]] | None:
    """解析语义化版本号为可比较元组；无法解析时返回 None。

    排序规则遵循 SemVer：
    - 核心数字段补齐后逐位比较（1.2.8 > 1.2.7）
    - 正式版高于同核心预发布版（1.2.8 > 1.2.8-rc.1）
    - 预发布版逐段按数字/字典序比较（1.2.8-rc.2 > 1.2.8-rc.1）
    """
    text = str(raw or "").strip()
    match = _SEMVER_RE.match(text)
    if not match:
        return None
    core_parts = [int(part) for part in match.group("core").split(".")]
    while len(core_parts) < 3:
        core_parts.append(0)
    while len(core_parts) > 3 and core_parts[-1] == 0:
        core_parts.pop()

    pre = match.group("pre")
    if not pre:
        return (tuple(core_parts), 1, ())

    pre_tokens: list[tuple[int, int | str]] = []
    for token in pre.split("."):
        if token.isdigit():
            pre_tokens.append((0, int(token)))
        else:
            pre_tokens.append((1, token.lower()))
    return (tuple(core_parts), 0, tuple(pre_tokens))


def is_newer_version(latest: str, current: str) -> bool:
    """判断 latest 是否严格高于 current。"""
    parsed_latest = parse_version(latest)
    parsed_current = parse_version(current)
    if parsed_latest is None or parsed_current is None:
        return False
    # 长度对齐核心版本段，例如 1.2.7 与 1.2.7.1
    l_core, l_rel, l_pre = parsed_latest
    c_core, c_rel, c_pre = parsed_current
    max_len = max(len(l_core), len(c_core))
    l_padded = l_core + (0,) * (max_len - len(l_core))
    c_padded = c_core + (0,) * (max_len - len(c_core))
    return (l_padded, l_rel, l_pre) > (c_padded, c_rel, c_pre)


def parse_sha256sums(content: str, target_filename: str) -> str | None:
    """从 SHA256SUMS.txt 内容中提取目标压缩包的 64 位小写 SHA-256 哈希。"""
    target_name = Path(target_filename).name.casefold()
    if not target_name:
        return None
    for line in (content or "").splitlines():
        match = _SHA256_LINE_RE.match(line)
        if not match:
            continue
        digest, raw_name = match.group(1), match.group(2)
        if Path(raw_name.strip().strip('"')).name.casefold() == target_name:
            return digest.lower()
    return None


def select_release_assets(
    assets: list[dict[str, Any]],
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """从 GitHub Release assets 中匹配 Windows 便携版 zip 与 SHA256SUMS.txt。"""
    if not isinstance(assets, list):
        return None, None

    portable_candidates: list[tuple[int, dict[str, Any]]] = []
    sha_asset: dict[str, Any] | None = None

    for item in assets:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").strip()
        url = str(item.get("browser_download_url") or "").strip()
        if not name or not is_safe_https_url(url):
            continue
        lower = name.lower()
        if lower in ("sha256sums.txt", "sha256sums"):
            sha_asset = item
            continue
        if lower.endswith(".zip"):
            score = 0
            if lower.startswith("edgepod-") and "win64" in lower and "portable" in lower:
                score = 100
            elif "win64" in lower and "portable" in lower:
                score = 80
            elif lower.startswith("edgepod-") and "portable" in lower:
                score = 60
            elif lower.startswith("edgepod-"):
                score = 40
            if score > 0:
                portable_candidates.append((score, item))

    portable_candidates.sort(key=lambda pair: pair[0], reverse=True)
    zip_asset = portable_candidates[0][1] if portable_candidates else None
    return zip_asset, sha_asset


@dataclass
class SelfUpdateCapability:
    """当前运行环境是否具备便携版原地自更新条件。"""

    can_self_update: bool
    is_frozen: bool
    app_dir: str
    exe_name: str
    reason: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "can_self_update": self.can_self_update,
            "is_frozen": self.is_frozen,
            "app_dir": self.app_dir,
            "exe_name": self.exe_name,
            "reason": self.reason,
        }


def check_self_update_capability(
    *,
    is_frozen: bool | None = None,
    base_dir: Path | None = None,
    executable_path: Path | None = None,
) -> SelfUpdateCapability:
    """检查当前环境是否支持便携版原地覆盖自更新。"""
    frozen = bool(getattr(sys, "frozen", False)) if is_frozen is None else bool(is_frozen)
    target_dir = (base_dir or app_base_dir()).resolve()
    exe_path = (executable_path or Path(sys.executable)).resolve()
    exe_name = f"{APP_NAME}.exe"

    if not frozen:
        return SelfUpdateCapability(
            can_self_update=False,
            is_frozen=False,
            app_dir=str(target_dir),
            exe_name=exe_name,
            reason="当前为源码运行模式，不支持原地覆盖更新；请通过 git pull 或前往 GitHub 下载便携包。",
        )

    if os.name != "nt":
        return SelfUpdateCapability(
            can_self_update=False,
            is_frozen=True,
            app_dir=str(target_dir),
            exe_name=exe_path.name or exe_name,
            reason="原地自更新仅支持 Windows 绿色便携版。",
        )

    try:
        exe_path.relative_to(target_dir)
    except ValueError:
        return SelfUpdateCapability(
            can_self_update=False,
            is_frozen=True,
            app_dir=str(target_dir),
            exe_name=exe_path.name or exe_name,
            reason="当前可执行文件不在便携根目录内，已安全禁用原地替换。",
        )

    # 写权限预检（例如放在 C:\Program Files 等只读目录时提前降级提示）
    probe = target_dir / f".edgepod-update-probe-{os.getpid()}-{uuid.uuid4().hex[:6]}.tmp"
    try:
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
    except OSError:
        return SelfUpdateCapability(
            can_self_update=False,
            is_frozen=True,
            app_dir=str(target_dir),
            exe_name=exe_path.name or exe_name,
            reason=f"当前程序目录（{target_dir}）没有写入权限，请前往 GitHub 下载新版手动覆盖，或将 EdgePod 移至可写目录。",
        )

    return SelfUpdateCapability(
        can_self_update=True,
        is_frozen=True,
        app_dir=str(target_dir),
        exe_name=exe_path.name or exe_name,
        reason="",
    )


@dataclass
class UpdateCheckResult:
    """单次 GitHub Release 检查结果。"""

    ok: bool
    current_version: str = __version__
    latest_version: str = ""
    has_update: bool = False
    release_name: str = ""
    release_notes: str = ""
    release_url: str = GITHUB_RELEASES_PAGE
    published_at: str = ""
    asset_name: str = ""
    asset_size: int = 0
    asset_url: str = ""
    sha256_url: str = ""
    can_self_update: bool = False
    self_update_reason: str = ""
    checked_at: str = field(default_factory=utc_now_iso)
    error: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "current_version": self.current_version,
            "latest_version": self.latest_version,
            "has_update": self.has_update,
            "release_name": self.release_name,
            "release_notes": self.release_notes,
            "release_url": self.release_url,
            "published_at": self.published_at,
            "asset_name": self.asset_name,
            "asset_size": self.asset_size,
            "asset_url": self.asset_url,
            "sha256_url": self.sha256_url,
            "can_self_update": self.can_self_update,
            "self_update_reason": self.self_update_reason,
            "checked_at": self.checked_at,
            "error": self.error,
        }


def _build_url_opener() -> urllib.request.OpenerDirector:
    """构建自动继承系统代理与环境变量代理的 urllib opener。"""
    return urllib.request.build_opener(urllib.request.ProxyHandler())


def _format_network_error(exc: Exception) -> str:
    if isinstance(exc, urllib.error.HTTPError):
        code = exc.code
        if code == 404:
            return "尚未在 GitHub Releases 找到已发布的正式版本。"
        if code in (403, 429):
            return "GitHub API 访问频率受限，请稍后再试或直接前往 GitHub Releases 页面查看。"
        return f"GitHub 返回 HTTP {code} 错误，请稍后再试。"
    if isinstance(exc, urllib.error.URLError):
        reason = str(exc.reason or exc)
        return f"无法连接 GitHub，请检查网络连接或 Windows 系统代理设置（{reason}）。"
    if isinstance(exc, TimeoutError):
        return "连接 GitHub 超时，请检查网络或系统代理后重试。"
    return f"检查更新失败：{exc}"


def _html_notes_to_text(raw_html: str) -> str:
    """将 GitHub releases.atom 中的简单 HTML 节点转为可读纯文本。"""
    if not raw_html:
        return ""
    text = raw_html
    text = re.sub(r"(?i)<\s*li[^>]*>", "\n- ", text)
    text = re.sub(r"(?i)<\s*/?\s*(p|div|h[1-6]|ul|ol|br|tr)[^>]*>", "\n", text)
    text = re.sub(r"<[^>]+>", "", text)
    text = html.unescape(text)
    lines = [line.strip() for line in text.splitlines()]
    compact: list[str] = []
    for line in lines:
        if not line:
            if compact and compact[-1] != "":
                compact.append("")
            continue
        compact.append(line)
    return "\n".join(compact).strip()


def _parse_atom_entry_for_tag(atom_xml: str, tag_name: str) -> tuple[str, str, str]:
    """从 releases.atom 提取指定 tag 的 (title, updated, notes)。"""
    try:
        root = ET.fromstring(atom_xml)
    except ET.ParseError:
        return "", "", ""

    ns = {"atom": "http://www.w3.org/2005/Atom"}
    tag_cf = tag_name.casefold()
    for entry in root.findall("atom:entry", ns):
        entry_id = (entry.findtext("atom:id", default="", namespaces=ns) or "").strip()
        link_el = entry.find("atom:link", ns)
        href = (link_el.attrib.get("href", "") if link_el is not None else "").strip()
        if entry_id.casefold().endswith(f"/{tag_cf}") or href.casefold().endswith(f"/tag/{tag_cf}"):
            title = (entry.findtext("atom:title", default="", namespaces=ns) or "").strip()
            updated = (entry.findtext("atom:updated", default="", namespaces=ns) or "").strip()
            content = entry.findtext("atom:content", default="", namespaces=ns) or ""
            return title, updated, _html_notes_to_text(content)
    return "", "", ""


def _head_asset_size(
    opener: urllib.request.OpenerDirector,
    url: str,
    timeout: int,
) -> tuple[bool, int]:
    """发送轻量化 HEAD 请求确认 Release 附件存在并获取体积。"""
    if not is_safe_https_url(url):
        return False, 0
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT}, method="HEAD")
    try:
        with opener.open(req, timeout=timeout) as resp:
            raw_len = resp.headers.get("Content-Length") if hasattr(resp, "headers") else None
            size = int(raw_len) if raw_len and str(raw_len).isdigit() else 0
            return True, size
    except Exception:
        return False, 0


def _check_via_github_web_fallback(
    *,
    current_version: str,
    cap: SelfUpdateCapability,
    opener: urllib.request.OpenerDirector,
    timeout: int,
    web_latest_url: str = GITHUB_LATEST_RELEASE_WEB,
    atom_url: str = GITHUB_RELEASES_ATOM,
) -> UpdateCheckResult:
    """当 api.github.com 触发共享代理 IP 频率限制时，自动回退到 GitHub 网页重定向与 Atom 源。"""
    req = urllib.request.Request(
        web_latest_url,
        headers={"User-Agent": USER_AGENT},
        method="HEAD",
    )
    try:
        with opener.open(req, timeout=timeout) as resp:
            final_url = str(resp.geturl() if hasattr(resp, "geturl") else "").strip()
    except urllib.error.HTTPError as exc:
        if exc.code == 405:
            get_req = urllib.request.Request(
                web_latest_url,
                headers={"User-Agent": USER_AGENT},
                method="GET",
            )
            with opener.open(get_req, timeout=timeout) as resp:
                final_url = str(resp.geturl() if hasattr(resp, "geturl") else "").strip()
        else:
            raise

    tag_match = re.search(r"/releases/tag/([^/?#]+)", final_url)
    if not tag_match:
        raise ValueError("未能从 GitHub Releases 重定向地址识别最新版本号。")

    tag_name = urllib.parse.unquote(tag_match.group(1)).strip()
    latest_version = normalize_version_str(tag_name)
    if not latest_version or parse_version(latest_version) is None:
        raise ValueError(f"无法识别远端版本号：{tag_name or '(空)'}")

    release_url = final_url if is_safe_https_url(final_url) else f"{GITHUB_RELEASES_PAGE}/tag/{tag_name}"
    release_name = f"{APP_NAME} v{latest_version}"
    published_at = ""
    release_notes = ""

    # 尝试从 Atom 源补充更新说明与发布时间（失败不影响核心版本判断）
    if is_safe_https_url(atom_url):
        try:
            atom_req = urllib.request.Request(
                atom_url,
                headers={"User-Agent": USER_AGENT},
                method="GET",
            )
            with opener.open(atom_req, timeout=timeout) as atom_resp:
                atom_xml = atom_resp.read(512 * 1024).decode("utf-8", errors="replace")
            a_title, a_updated, a_notes = _parse_atom_entry_for_tag(atom_xml, tag_name)
            if a_title:
                release_name = a_title
            if a_updated:
                published_at = a_updated
            if a_notes:
                release_notes = a_notes
        except Exception:
            pass

    has_update = is_newer_version(latest_version, current_version)
    asset_name = ""
    asset_url = ""
    asset_size = 0
    sha256_url = ""

    if has_update:
        expected_zip_name = f"{APP_NAME}-v{latest_version}-win64-portable.zip"
        candidate_zip_url = (
            f"https://github.com/{GITHUB_OWNER}/{GITHUB_REPO}/releases/download/"
            f"{urllib.parse.quote(tag_name)}/{urllib.parse.quote(expected_zip_name)}"
        )
        candidate_sha_url = (
            f"https://github.com/{GITHUB_OWNER}/{GITHUB_REPO}/releases/download/"
            f"{urllib.parse.quote(tag_name)}/SHA256SUMS.txt"
        )
        zip_ok, zip_size = _head_asset_size(opener, candidate_zip_url, timeout)
        if zip_ok:
            asset_name = expected_zip_name
            asset_url = candidate_zip_url
            asset_size = zip_size
            sha_ok, _ = _head_asset_size(opener, candidate_sha_url, timeout)
            if sha_ok:
                sha256_url = candidate_sha_url

    can_apply = cap.can_self_update
    apply_reason = cap.reason
    if can_apply and has_update and not asset_url:
        can_apply = False
        apply_reason = "未探测到便携版 zip 附件，请前往 GitHub 页面手动下载。"

    return UpdateCheckResult(
        ok=True,
        current_version=current_version,
        latest_version=latest_version,
        has_update=has_update,
        release_name=release_name,
        release_notes=release_notes,
        release_url=release_url,
        published_at=published_at,
        asset_name=asset_name,
        asset_size=asset_size,
        asset_url=asset_url,
        sha256_url=sha256_url,
        can_self_update=can_apply,
        self_update_reason=apply_reason,
    )


def check_for_updates(
    *,
    current_version: str = __version__,
    api_url: str = GITHUB_LATEST_RELEASE_API,
    timeout: int = API_TIMEOUT_SEC,
    capability: SelfUpdateCapability | None = None,
    opener: urllib.request.OpenerDirector | None = None,
    allow_web_fallback: bool = True,
) -> UpdateCheckResult:
    """请求 GitHub Releases latest 接口并比对本地版本（API 限流时自动回退至网页/Atom 源）。"""
    cap = capability or check_self_update_capability()
    if not is_safe_https_url(api_url):
        return UpdateCheckResult(
            ok=False,
            current_version=current_version,
            can_self_update=cap.can_self_update,
            self_update_reason=cap.reason,
            error="更新地址无效（仅允许 HTTPS）。",
        )

    req = urllib.request.Request(
        api_url,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": USER_AGENT,
            "X-GitHub-Api-Version": "2022-11-28",
        },
        method="GET",
    )
    http_opener = opener or _build_url_opener()
    try:
        with http_opener.open(req, timeout=timeout) as resp:
            raw = resp.read(2 * 1024 * 1024).decode("utf-8", errors="replace")
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise ValueError("GitHub 返回了非预期格式的响应。")
    except urllib.error.HTTPError as exc:
        if allow_web_fallback and exc.code in (403, 429):
            try:
                return _check_via_github_web_fallback(
                    current_version=current_version,
                    cap=cap,
                    opener=http_opener,
                    timeout=timeout,
                )
            except Exception:
                pass
        return UpdateCheckResult(
            ok=False,
            current_version=current_version,
            can_self_update=cap.can_self_update,
            self_update_reason=cap.reason,
            error=_format_network_error(exc),
        )
    except Exception as exc:
        return UpdateCheckResult(
            ok=False,
            current_version=current_version,
            can_self_update=cap.can_self_update,
            self_update_reason=cap.reason,
            error=_format_network_error(exc),
        )

    tag_name = str(data.get("tag_name") or "").strip()
    latest_version = normalize_version_str(tag_name)
    if not latest_version or parse_version(latest_version) is None:
        return UpdateCheckResult(
            ok=False,
            current_version=current_version,
            can_self_update=cap.can_self_update,
            self_update_reason=cap.reason,
            error=f"无法识别远端版本号：{tag_name or '(空)'}",
        )

    html_url = str(data.get("html_url") or "").strip()
    if not is_safe_https_url(html_url):
        html_url = GITHUB_RELEASES_PAGE

    zip_asset, sha_asset = select_release_assets(data.get("assets") or [])
    asset_name = str(zip_asset.get("name") or "") if zip_asset else ""
    asset_url = str(zip_asset.get("browser_download_url") or "") if zip_asset else ""
    try:
        asset_size = int(zip_asset.get("size") or 0) if zip_asset else 0
    except (TypeError, ValueError):
        asset_size = 0
    sha256_url = str(sha_asset.get("browser_download_url") or "") if sha_asset else ""

    has_update = is_newer_version(latest_version, current_version)
    can_apply = cap.can_self_update
    apply_reason = cap.reason
    if can_apply and has_update and not asset_url:
        can_apply = False
        apply_reason = "该 Release 未附带便携版 zip 压缩包，请前往 GitHub 页面手动下载。"

    return UpdateCheckResult(
        ok=True,
        current_version=current_version,
        latest_version=latest_version,
        has_update=has_update,
        release_name=str(data.get("name") or tag_name).strip(),
        release_notes=str(data.get("body") or "").strip(),
        release_url=html_url,
        published_at=str(data.get("published_at") or "").strip(),
        asset_name=asset_name,
        asset_size=asset_size,
        asset_url=asset_url,
        sha256_url=sha256_url,
        can_self_update=can_apply,
        self_update_reason=apply_reason,
    )


def extract_and_validate_portable_zip(
    zip_path: Path,
    extract_dir: Path,
    *,
    exe_name: str = f"{APP_NAME}.exe",
) -> Path:
    """安全解压便携版 zip（防 Zip Slip）并校验核心结构，返回待替换源目录。

    为确保绝不覆盖用户数据，会自动剔除解压结果中的 data/ 目录。
    """
    extract_dir.mkdir(parents=True, exist_ok=True)
    extract_root_resolved = extract_dir.resolve()

    with zipfile.ZipFile(zip_path, "r") as zf:
        members = zf.infolist()
        if not members:
            raise ValueError("更新压缩包为空。")

        for info in members:
            member_path = Path(info.filename)
            if member_path.is_absolute() or ".." in member_path.parts:
                raise ValueError(f"压缩包包含不安全路径：{info.filename}")
            dest_path = (extract_root_resolved / member_path).resolve()
            try:
                dest_path.relative_to(extract_root_resolved)
            except ValueError as exc:
                raise ValueError(f"压缩包路径越界：{info.filename}") from exc

            if info.is_dir():
                dest_path.mkdir(parents=True, exist_ok=True)
            else:
                dest_path.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(info, "r") as src, open(dest_path, "wb") as dst:
                    shutil.copyfileobj(src, dst, length=DOWNLOAD_CHUNK_SIZE)

    # 识别顶层目录结构：优先 EdgePod/EdgePod.exe，其次根目录直接包含 EdgePod.exe
    candidates: list[Path] = []
    if (extract_root_resolved / exe_name).is_file():
        candidates.append(extract_root_resolved)
    else:
        for child in sorted(extract_root_resolved.iterdir()):
            if child.is_dir() and (child / exe_name).is_file():
                candidates.append(child)

    if not candidates:
        raise ValueError(f"更新压缩包缺少主程序 {exe_name}，无法安全替换。")

    source_root = candidates[0]
    if not (source_root / "_internal").is_dir():
        raise ValueError("更新压缩包缺少 _internal 运行库目录，无法安全替换。")

    # 强制移除新包里附带的空 data/ 目录，确保替换阶段绝对不会触碰用户 data/profiles.json
    for child in list(source_root.iterdir()):
        if child.name.casefold() in _PROTECTED_TOP_ENTRIES:
            if child.is_dir():
                shutil.rmtree(child)
            else:
                child.unlink(missing_ok=True)

    return source_root


def _ps_single_quote(value: str) -> str:
    """将字符串安全转义为 PowerShell 单引号字面量。"""
    return "'" + str(value).replace("'", "''") + "'"


def build_windows_updater_script(
    *,
    target_pid: int,
    app_dir: Path,
    source_dir: Path,
    staging_root: Path,
    exe_name: str = f"{APP_NAME}.exe",
    log_path: Path | None = None,
) -> str:
    """生成 Windows PowerShell 便携版原地安全替换脚本（跳过 data/，支持跨盘符，失败自动回滚）。"""
    resolved_log = log_path or (staging_root.parent / "last-update.log")
    return f"""$ErrorActionPreference = 'Stop'
$TargetPid = {int(target_pid)}
$AppDir = {_ps_single_quote(str(app_dir.resolve()))}
$SourceDir = {_ps_single_quote(str(source_dir.resolve()))}
$StagingRoot = {_ps_single_quote(str(staging_root.resolve()))}
$ExeName = {_ps_single_quote(exe_name)}
$LogPath = {_ps_single_quote(str(resolved_log.resolve()))}
# 备份目录放在 AppDir 同盘符下，确保 Move-Item 备份与回滚均为同卷原子重命名，不触发跨盘符 Move 报错
$BackupDir = Join-Path $AppDir ('.edgepod-update-backup-' + (Get-Date -Format 'yyyyMMddHHmmss'))

function Write-UpdateLog {{
    param([string]$Message)
    try {{
        $ts = Get-Date -Format 'yyyy-MM-dd HH:mm:ss'
        Add-Content -Path $LogPath -Value "[$ts] $Message" -Encoding UTF8
    }} catch {{}}
}}

function Show-ErrorDialog {{
    param([string]$Message)
    try {{
        Add-Type -AssemblyName PresentationFramework -ErrorAction SilentlyContinue
        [System.Windows.MessageBox]::Show($Message, 'EdgePod 更新提示', 'OK', 'Warning') | Out-Null
    }} catch {{}}
}}

function Move-SameVolumeWithRetry {{
    param(
        [string]$Src,
        [string]$Dst,
        [int]$Attempts = 20,
        [int]$DelayMs = 300
    )
    for ($i = 1; $i -le $Attempts; $i++) {{
        try {{
            Move-Item -LiteralPath $Src -Destination $Dst -Force
            return
        }} catch {{
            if ($i -eq $Attempts) {{ throw }}
            Start-Sleep -Milliseconds $DelayMs
        }}
    }}
}}

function Install-ItemWithRetry {{
    param(
        [string]$Src,
        [string]$Dst,
        [int]$Attempts = 10,
        [int]$DelayMs = 300
    )
    $srcRoot = [System.IO.Path]::GetPathRoot($Src)
    $dstRoot = [System.IO.Path]::GetPathRoot($Dst)
    $sameVolume = ($srcRoot -ieq $dstRoot)
    for ($i = 1; $i -le $Attempts; $i++) {{
        try {{
            if ($sameVolume) {{
                Move-Item -LiteralPath $Src -Destination $Dst -Force
            }} else {{
                Copy-Item -LiteralPath $Src -Destination $Dst -Recurse -Force
            }}
            return
        }} catch {{
            if ($i -eq $Attempts) {{ throw }}
            Start-Sleep -Milliseconds $DelayMs
        }}
    }}
}}

Write-UpdateLog "=== EdgePod Updater Started (PID=$TargetPid, AppDir=$AppDir) ==="

# 1. 等待旧 EdgePod 主进程完全退出以释放 exe 与 _internal DLL 文件锁
$deadline = (Get-Date).AddSeconds(35)
while ((Get-Date) -lt $deadline) {{
    $proc = Get-Process -Id $TargetPid -ErrorAction SilentlyContinue
    if (-not $proc) {{ break }}
    Start-Sleep -Milliseconds 250
}}
if (Get-Process -Id $TargetPid -ErrorAction SilentlyContinue) {{
    Write-UpdateLog "ERROR: Target PID $TargetPid did not exit within timeout; aborting without modifying files."
    Show-ErrorDialog "EdgePod 旧进程未能及时退出，已安全中止更新（原有程序和数据未受任何影响）。请关闭 EdgePod 后重试。"
    exit 1
}}
Start-Sleep -Milliseconds 500

# 2. 校验源目录
if (-not (Test-Path -LiteralPath (Join-Path $SourceDir $ExeName))) {{
    Write-UpdateLog "ERROR: Staged executable missing in $SourceDir"
    Show-ErrorDialog "更新临时文件不完整，已安全中止更新。"
    exit 1
}}

New-Item -ItemType Directory -Path $BackupDir -Force | Out-Null
$BackedUpNames = New-Object System.Collections.Generic.List[string]
$InstalledNames = New-Object System.Collections.Generic.List[string]

try {{
    $sourceItems = Get-ChildItem -LiteralPath $SourceDir -Force
    foreach ($item in $sourceItems) {{
        $name = $item.Name
        # 绝不触碰用户数据目录或自身备份目录
        if (($name -ieq 'data') -or ($name -like '.edgepod-update-backup*')) {{
            Write-UpdateLog "Skip protected entry: $name"
            continue
        }}
        $destPath = Join-Path $AppDir $name
        if (Test-Path -LiteralPath $destPath) {{
            $backupPath = Join-Path $BackupDir $name
            Write-UpdateLog "Backup existing: $name"
            Move-SameVolumeWithRetry -Src $destPath -Dst $backupPath
            $BackedUpNames.Add($name)
        }}
        Write-UpdateLog "Install new: $name"
        Install-ItemWithRetry -Src $item.FullName -Dst $destPath
        $InstalledNames.Add($name)
    }}
    Write-UpdateLog "File replacement completed successfully."
}} catch {{
    $errMsg = $_.Exception.Message
    Write-UpdateLog "ERROR during replacement: $errMsg. Starting rollback..."
    foreach ($name in $InstalledNames) {{
        $destPath = Join-Path $AppDir $name
        if (Test-Path -LiteralPath $destPath) {{
            try {{ Remove-Item -LiteralPath $destPath -Recurse -Force -ErrorAction SilentlyContinue }} catch {{}}
        }}
    }}
    foreach ($name in $BackedUpNames) {{
        $backupPath = Join-Path $BackupDir $name
        $destPath = Join-Path $AppDir $name
        if (Test-Path -LiteralPath $backupPath) {{
            try {{ Move-SameVolumeWithRetry -Src $backupPath -Dst $destPath -Attempts 10 -DelayMs 250 }} catch {{
                Write-UpdateLog "WARN rollback failed for $name : $($_.Exception.Message)"
            }}
        }}
    }}
    try {{ Remove-Item -LiteralPath $BackupDir -Recurse -Force -ErrorAction SilentlyContinue }} catch {{}}
    Write-UpdateLog "Rollback finished."
    Show-ErrorDialog "应用更新时发生错误，已自动回滚到旧版本（你的账号配置和 data 目录完好无损）。`n`n原因：$errMsg"
    $restoredExe = Join-Path $AppDir $ExeName
    if (Test-Path -LiteralPath $restoredExe) {{
        Start-Process -FilePath $restoredExe -WorkingDirectory $AppDir
    }}
    exit 1
}}

# 3. 清理同卷备份目录并启动新版 EdgePod
try {{
    Remove-Item -LiteralPath $BackupDir -Recurse -Force -ErrorAction SilentlyContinue
}} catch {{}}

$newExe = Join-Path $AppDir $ExeName
if (Test-Path -LiteralPath $newExe) {{
    Write-UpdateLog "Launching updated executable: $newExe"
    Start-Process -FilePath $newExe -WorkingDirectory $AppDir
}}

# 4. 清理本次更新临时目录（保留父目录中的 last-update.log 便于排错）
Start-Sleep -Milliseconds 800
try {{
    Remove-Item -LiteralPath $StagingRoot -Recurse -Force -ErrorAction SilentlyContinue
}} catch {{}}
Write-UpdateLog "=== EdgePod Updater Finished ==="
exit 0
"""


def write_updater_script(script_path: Path, content: str) -> Path:
    """以 UTF-8 BOM 写入 PowerShell 脚本，确保 Windows PowerShell 5.1 正确解析中文路径。"""
    script_path.parent.mkdir(parents=True, exist_ok=True)
    script_path.write_text(content, encoding="utf-8-sig", newline="\r\n")
    return script_path


def launch_detached_powershell_script(script_path: Path) -> int:
    """启动脱离父进程的隐藏 PowerShell 进程执行替换脚本，返回子进程 PID。"""
    if os.name != "nt":
        raise RuntimeError("原地自更新脚本仅支持在 Windows 上执行。")
    ps_exe = shutil.which("powershell.exe") or r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe"
    creationflags = (
        getattr(subprocess, "DETACHED_PROCESS", 0x00000008)
        | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
        | getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    )
    proc = subprocess.Popen(
        [
            ps_exe,
            "-NoProfile",
            "-NonInteractive",
            "-ExecutionPolicy",
            "Bypass",
            "-WindowStyle",
            "Hidden",
            "-File",
            str(script_path),
        ],
        cwd=str(script_path.parent),
        creationflags=creationflags,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        close_fds=True,
    )
    return int(proc.pid)


def open_release_url(url: str) -> None:
    """使用系统默认浏览器安全打开 HTTPS Release 页面。"""
    target = (url or "").strip() or GITHUB_RELEASES_PAGE
    if not is_safe_https_url(target):
        raise ValueError("仅允许打开安全的 HTTPS 链接。")
    if os.name == "nt":
        os.startfile(target)  # type: ignore[attr-defined]
    else:
        import webbrowser

        webbrowser.open(target)


class UpdateManager:
    """管理检查更新、后台下载、SHA-256 校验、解压与启动原地更新的状态机。"""

    def __init__(
        self,
        *,
        current_version: str = __version__,
        api_url: str = GITHUB_LATEST_RELEASE_API,
        staging_parent: Path | None = None,
        capability_fn: Callable[[], SelfUpdateCapability] = check_self_update_capability,
        opener_factory: Callable[[], urllib.request.OpenerDirector] = _build_url_opener,
        launcher_fn: Callable[[Path], int] = launch_detached_powershell_script,
    ) -> None:
        self._current_version = current_version
        self._api_url = api_url
        self._staging_parent = staging_parent or (Path(tempfile.gettempdir()) / "EdgePod-Update")
        self._capability_fn = capability_fn
        self._opener_factory = opener_factory
        self._launcher_fn = launcher_fn

        self._lock = threading.RLock()
        self._phase: str = "idle"
        self._message: str = ""
        self._error: str = ""
        self._last_check: UpdateCheckResult | None = None
        self._downloaded_bytes: int = 0
        self._total_bytes: int = 0
        self._sha256_verified: bool = False
        self._sha256_actual: str = ""
        self._staged_version: str = ""
        self._staged_root: Path | None = None
        self._staging_root: Path | None = None
        self._cancel_event: threading.Event | None = None
        self._worker: threading.Thread | None = None

    def get_status(self) -> dict[str, Any]:
        with self._lock:
            cap = self._capability_fn()
            total = self._total_bytes
            done = self._downloaded_bytes
            percent = 0.0
            if total > 0:
                percent = min(100.0, round(done * 100.0 / total, 1))
            elif self._phase in ("verifying", "extracting", "ready", "applying"):
                percent = 100.0

            return {
                "ok": True,
                "phase": self._phase,
                "message": self._message,
                "error": self._error,
                "current_version": self._current_version,
                "downloaded_bytes": done,
                "total_bytes": total,
                "percent": percent,
                "sha256_verified": self._sha256_verified,
                "sha256_actual": self._sha256_actual,
                "staged_version": self._staged_version,
                "ready_to_apply": bool(
                    self._phase == "ready"
                    and self._staged_root is not None
                    and self._staged_root.is_dir()
                    and cap.can_self_update
                ),
                "capability": cap.to_dict(),
                "release": self._last_check.to_dict() if self._last_check else None,
            }

    def check(self) -> dict[str, Any]:
        with self._lock:
            if self._phase in ("downloading", "verifying", "extracting", "applying"):
                return {
                    "ok": False,
                    "error": "正在执行下载或安装更新，请等待完成或先取消。",
                    "status": self.get_status(),
                }
            prev_phase = self._phase
            self._phase = "checking"
            self._error = ""
            self._message = "正在检查 GitHub 最新版本…"

        cap = self._capability_fn()
        result = check_for_updates(
            current_version=self._current_version,
            api_url=self._api_url,
            capability=cap,
            opener=self._opener_factory(),
        )

        with self._lock:
            self._last_check = result
            if result.ok:
                # 若已经下载并就绪了同一个目标版本，保留 ready 状态避免重复下载
                if (
                    prev_phase == "ready"
                    and self._staged_version == result.latest_version
                    and self._staged_root is not None
                    and self._staged_root.is_dir()
                ):
                    self._phase = "ready"
                    self._message = f"v{result.latest_version} 已下载并准备就绪。"
                else:
                    self._phase = "idle"
                    self._message = (
                        f"发现新版本 v{result.latest_version}"
                        if result.has_update
                        else f"当前已是最新版本（v{self._current_version}）。"
                    )
                self._error = ""
            else:
                self._phase = "error"
                self._error = result.error
                self._message = result.error
            return {
                "ok": result.ok,
                "release": result.to_dict(),
                "error": result.error,
                "status": self.get_status(),
            }

    def start_download(self) -> dict[str, Any]:
        with self._lock:
            if self._phase in ("downloading", "verifying", "extracting", "applying"):
                return {"ok": True, "already_running": True, "status": self.get_status()}

            release = self._last_check
            if release is None or not release.ok or not release.has_update:
                return {"ok": False, "error": "当前没有可下载的新版本，请先检查更新。"}

            cap = self._capability_fn()
            if not cap.can_self_update:
                return {"ok": False, "error": cap.reason or "当前运行环境不支持应用内自更新。"}

            if not is_safe_https_url(release.asset_url):
                return {"ok": False, "error": "该版本未提供有效的便携版 zip 下载链接，请前往 GitHub 手动下载。"}

            if (
                self._phase == "ready"
                and self._staged_version == release.latest_version
                and self._staged_root is not None
                and self._staged_root.is_dir()
            ):
                return {"ok": True, "already_ready": True, "status": self.get_status()}

            self._cleanup_staging_locked()
            cancel_event = threading.Event()
            self._cancel_event = cancel_event
            self._phase = "downloading"
            self._error = ""
            self._message = f"正在下载 {release.asset_name or '更新包'}…"
            self._downloaded_bytes = 0
            self._total_bytes = max(0, int(release.asset_size or 0))
            self._sha256_verified = False
            self._sha256_actual = ""
            self._staged_version = ""

            worker = threading.Thread(
                target=self._download_worker,
                args=(release, cap, cancel_event),
                daemon=True,
                name="edgepod-update-download",
            )
            self._worker = worker
            worker.start()
            return {"ok": True, "started": True, "status": self.get_status()}

    def cancel_download(self) -> dict[str, Any]:
        with self._lock:
            ev = self._cancel_event
            if ev is not None:
                ev.set()
            if self._phase in ("downloading", "verifying", "extracting"):
                self._phase = "cancelled"
                self._message = "已取消更新下载。"
                self._error = ""
            elif self._phase == "ready":
                self._cleanup_staging_locked()
                self._phase = "idle"
                self._message = ""
                self._error = ""
            return {"ok": True, "status": self.get_status()}

    def _cleanup_staging_locked(self) -> None:
        if self._staging_root is not None and self._staging_root.exists():
            try:
                shutil.rmtree(self._staging_root, ignore_errors=True)
            except Exception:
                pass
        self._staging_root = None
        self._staged_root = None
        self._staged_version = ""

    def _download_worker(
        self,
        release: UpdateCheckResult,
        cap: SelfUpdateCapability,
        cancel_event: threading.Event,
    ) -> None:
        staging_root = self._staging_parent / f"v{release.latest_version}-{uuid.uuid4().hex[:8]}"
        zip_name = release.asset_name or f"{APP_NAME}-v{release.latest_version}-win64-portable.zip"
        zip_path = staging_root / zip_name
        extract_dir = staging_root / "extracted"

        try:
            staging_root.mkdir(parents=True, exist_ok=True)
            with self._lock:
                self._staging_root = staging_root

            opener = self._opener_factory()
            req = urllib.request.Request(
                release.asset_url,
                headers={"User-Agent": USER_AGENT},
                method="GET",
            )
            digest = hashlib.sha256()
            downloaded = 0

            with opener.open(req, timeout=DOWNLOAD_TIMEOUT_SEC) as resp, open(zip_path, "wb") as fh:
                content_len = resp.headers.get("Content-Length")
                if content_len and content_len.isdigit():
                    total_len = int(content_len)
                    if total_len > MAX_PACKAGE_BYTES:
                        raise ValueError("更新压缩包体积超过安全上限，已中止下载。")
                    with self._lock:
                        self._total_bytes = total_len

                while True:
                    if cancel_event.is_set():
                        raise _DownloadCancelled()
                    chunk = resp.read(DOWNLOAD_CHUNK_SIZE)
                    if not chunk:
                        break
                    downloaded += len(chunk)
                    if downloaded > MAX_PACKAGE_BYTES:
                        raise ValueError("更新压缩包体积超过安全上限，已中止下载。")
                    fh.write(chunk)
                    digest.update(chunk)
                    with self._lock:
                        self._downloaded_bytes = downloaded

            if cancel_event.is_set():
                raise _DownloadCancelled()

            actual_sha256 = digest.hexdigest().lower()
            verified = False

            # 若 Release 附带 SHA256SUMS.txt，强制校验完整性
            if release.sha256_url and is_safe_https_url(release.sha256_url):
                with self._lock:
                    self._phase = "verifying"
                    self._message = "正在校验安装包 SHA-256 完整性…"
                sha_req = urllib.request.Request(
                    release.sha256_url,
                    headers={"User-Agent": USER_AGENT},
                    method="GET",
                )
                try:
                    with opener.open(sha_req, timeout=API_TIMEOUT_SEC) as sha_resp:
                        sha_text = sha_resp.read(256 * 1024).decode("utf-8", errors="replace")
                except Exception as exc:
                    raise RuntimeError(f"下载 SHA256SUMS.txt 失败，无法校验安装包完整性：{exc}") from exc

                expected = parse_sha256sums(sha_text, zip_name)
                if not expected:
                    raise RuntimeError(f"SHA256SUMS.txt 中未找到 {zip_name} 的校验记录，已中止更新。")
                if expected != actual_sha256:
                    raise RuntimeError(
                        "安装包 SHA-256 校验失败，文件可能已损坏或与发布记录不一致，已中止更新。"
                    )
                verified = True

            if cancel_event.is_set():
                raise _DownloadCancelled()

            with self._lock:
                self._phase = "extracting"
                self._message = "正在解压并校验便携包结构…"

            staged_root = extract_and_validate_portable_zip(
                zip_path,
                extract_dir,
                exe_name=cap.exe_name,
            )

            # 解压完成后删除 zip 减小临时占用
            zip_path.unlink(missing_ok=True)

            if cancel_event.is_set():
                raise _DownloadCancelled()

            with self._lock:
                self._phase = "ready"
                self._sha256_verified = verified
                self._sha256_actual = actual_sha256
                self._staged_root = staged_root
                self._staged_version = release.latest_version
                self._total_bytes = max(self._total_bytes, downloaded)
                self._downloaded_bytes = downloaded
                verify_note = "（已通过 SHA-256 校验）" if verified else ""
                self._message = f"v{release.latest_version} 已准备就绪{verify_note}，点击重启即可完成更新。"
                self._error = ""
        except _DownloadCancelled:
            with self._lock:
                self._cleanup_staging_locked()
                self._phase = "cancelled"
                self._message = "已取消更新下载。"
                self._error = ""
        except Exception as exc:
            err_msg = _format_network_error(exc) if isinstance(exc, (urllib.error.URLError, TimeoutError)) else str(exc)
            with self._lock:
                self._cleanup_staging_locked()
                self._phase = "error"
                self._error = err_msg
                self._message = err_msg

    def launch_staged_update(self, *, target_pid: int | None = None) -> dict[str, Any]:
        """生成并拉起脱离父进程的替换脚本，准备退出当前 EdgePod 完成原地更新。"""
        with self._lock:
            cap = self._capability_fn()
            if not cap.can_self_update:
                return {"ok": False, "error": cap.reason or "当前环境不支持原地自更新。"}
            if self._phase != "ready" or self._staged_root is None or self._staging_root is None:
                return {"ok": False, "error": "尚未下载就绪的更新包，请先下载更新。"}
            if not (self._staged_root / cap.exe_name).is_file():
                return {"ok": False, "error": "暂存的更新文件已失效，请重新下载。"}

            pid = int(target_pid if target_pid is not None else os.getpid())
            script_path = self._staging_root / "apply_update.ps1"
            script_content = build_windows_updater_script(
                target_pid=pid,
                app_dir=Path(cap.app_dir),
                source_dir=self._staged_root,
                staging_root=self._staging_root,
                exe_name=cap.exe_name,
            )
            write_updater_script(script_path, script_content)

            try:
                helper_pid = self._launcher_fn(script_path)
            except Exception as exc:
                return {"ok": False, "error": f"启动更新程序失败：{exc}"}

            self._phase = "applying"
            self._message = f"正在退出并更新至 v{self._staged_version}，完成后将自动重启…"
            return {
                "ok": True,
                "helper_pid": helper_pid,
                "version": self._staged_version,
                "script_path": str(script_path),
                "message": self._message,
            }


class _DownloadCancelled(Exception):
    """内部控制异常：用户主动取消下载。"""
