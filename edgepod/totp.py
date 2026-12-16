"""离线 RFC 6238 TOTP 2FA 验证码生成与 Windows DPAPI / 便携明文双模式存储。

纯 Python 标准库 + Windows 原生 CryptProtectData/CryptUnprotectData 实现，
零外部依赖、零网络请求。
"""

from __future__ import annotations

import base64
import binascii
import ctypes
from ctypes import wintypes
from dataclasses import dataclass
import hashlib
import hmac
import os
import re
import struct
import time
from typing import Any
from urllib.parse import parse_qs, unquote, urlencode, urlparse


TOTP_STORAGE_DPAPI = "dpapi"
TOTP_STORAGE_PLAIN = "plain"
VALID_TOTP_STORAGE_MODES = (TOTP_STORAGE_DPAPI, TOTP_STORAGE_PLAIN)

_DPAPI_PREFIX = "dpapi:"
_PLAIN_PREFIX = "plain:"
_DPAPI_ENTROPY = b"EdgePod.TOTP.v1"

_SUPPORTED_ALGORITHMS = {
    "SHA1": hashlib.sha1,
    "SHA256": hashlib.sha256,
    "SHA512": hashlib.sha512,
}

_CLEAN_SECRET_RE = re.compile(r"[\s\-_]+")


class TotpError(ValueError):
    """TOTP 密钥解析或校验错误。"""


class TotpDecryptError(RuntimeError):
    """Windows DPAPI 解密失败（例如密文拷贝自另一台设备或另一 Windows 用户）。"""


@dataclass(frozen=True)
class TotpConfig:
    """解析后的标准 TOTP 参数。"""

    secret: str  # 归一化大写 Base32（不含空白与填充）
    digits: int = 6
    period: int = 30
    algorithm: str = "SHA1"
    issuer: str = ""
    label: str = ""

    def canonical_value(self) -> str:
        """导出为可无损回读的规范字符串（默认参数用精简 Base32，非默认参数保留 otpauth URI）。"""
        if self.digits == 6 and self.period == 30 and self.algorithm == "SHA1":
            return self.secret
        query = urlencode(
            {
                "secret": self.secret,
                "digits": self.digits,
                "period": self.period,
                "algorithm": self.algorithm,
            }
        )
        return f"otpauth://totp/EdgePod?{query}"


@dataclass(frozen=True)
class TotpCodeResult:
    """单次实时计算得到的 2FA 验证码结果。"""

    code: str
    formatted_code: str
    remaining_seconds: int
    period: int
    digits: int
    next_code: str
    next_formatted_code: str
    timestamp: int
    issuer: str = ""
    label: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "formatted_code": self.formatted_code,
            "remaining_seconds": self.remaining_seconds,
            "period": self.period,
            "digits": self.digits,
            "next_code": self.next_code,
            "next_formatted_code": self.next_formatted_code,
            "timestamp": self.timestamp,
            "issuer": self.issuer,
            "label": self.label,
        }


def _normalize_base32_secret(raw_secret: str) -> tuple[str, bytes]:
    cleaned = _CLEAN_SECRET_RE.sub("", (raw_secret or "").strip()).upper().rstrip("=")
    if not cleaned:
        raise TotpError("2FA 密钥不能为空。")
    pad_len = (-len(cleaned)) % 8
    padded = cleaned + ("=" * pad_len)
    try:
        key_bytes = base64.b32decode(padded, casefold=True)
    except (binascii.Error, ValueError) as exc:
        raise TotpError("2FA 密钥格式无效，应为有效的 Base32 字符串或 otpauth://totp/... 链接。") from exc
    if len(key_bytes) < 5:
        raise TotpError("2FA 密钥过短，请检查是否完整复制了 Base32 密钥。")
    return cleaned, key_bytes


def parse_totp_input(raw: str) -> TotpConfig:
    """解析用户输入的 Base32 密钥或 otpauth://totp/... URI。"""
    text = (raw or "").strip()
    if not text:
        raise TotpError("请输入 2FA 密钥（Base32）或 otpauth://totp/... 链接。")

    if text.lower().startswith("otpauth://"):
        parsed = urlparse(text)
        kind = (parsed.netloc or "").strip().lower()
        if kind != "totp":
            raise TotpError(f"当前仅支持基于时间的 TOTP（otpauth://totp/...），不支持 {kind or '未知类型'}。")
        params = parse_qs(parsed.query, keep_blank_values=False)
        raw_secret = (params.get("secret") or [""])[0]
        if not raw_secret:
            raise TotpError("otpauth 链接中缺少 secret 参数。")
        secret, _ = _normalize_base32_secret(raw_secret)

        raw_algo = ((params.get("algorithm") or ["SHA1"])[0] or "SHA1").strip().upper()
        if raw_algo not in _SUPPORTED_ALGORITHMS:
            raise TotpError(f"不支持的 TOTP 哈希算法：{raw_algo}（支持 SHA1 / SHA256 / SHA512）。")

        raw_digits = (params.get("digits") or ["6"])[0]
        try:
            digits = int(raw_digits)
        except ValueError as exc:
            raise TotpError("otpauth 链接中的 digits 参数无效。") from exc
        if digits not in (6, 8):
            raise TotpError("仅支持 6 位或 8 位 TOTP 验证码。")

        raw_period = (params.get("period") or ["30"])[0]
        try:
            period = int(raw_period)
        except ValueError as exc:
            raise TotpError("otpauth 链接中的 period 参数无效。") from exc
        if period < 10 or period > 120:
            raise TotpError("otpauth 链接中的 period 周期应在 10 到 120 秒之间。")

        issuer = ((params.get("issuer") or [""])[0] or "").strip()
        label = unquote((parsed.path or "").lstrip("/")).strip()
        if ":" in label:
            prefix, rest = label.split(":", 1)
            if not issuer:
                issuer = prefix.strip()
            label = rest.strip()

        return TotpConfig(
            secret=secret,
            digits=digits,
            period=period,
            algorithm=raw_algo,
            issuer=issuer,
            label=label,
        )

    secret, _ = _normalize_base32_secret(text)
    return TotpConfig(secret=secret)


def _format_code(code: str) -> str:
    if len(code) == 6:
        return f"{code[:3]} {code[3:]}"
    if len(code) == 8:
        return f"{code[:4]} {code[4:]}"
    return code


def _compute_hotp(key_bytes: bytes, counter: int, digits: int, algorithm: str) -> str:
    hash_fn = _SUPPORTED_ALGORITHMS[algorithm]
    msg = struct.pack(">Q", counter)
    digest = hmac.new(key_bytes, msg, hash_fn).digest()
    offset = digest[-1] & 0x0F
    binary = struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF
    otp = binary % (10**digits)
    return str(otp).zfill(digits)


def generate_totp(cfg_or_raw: TotpConfig | str, *, timestamp: float | None = None) -> TotpCodeResult:
    """根据当前时间戳离线生成 RFC 6238 TOTP 验证码及剩余有效秒数。"""
    cfg = cfg_or_raw if isinstance(cfg_or_raw, TotpConfig) else parse_totp_input(cfg_or_raw)
    _, key_bytes = _normalize_base32_secret(cfg.secret)

    now_sec = int(time.time() if timestamp is None else timestamp)
    counter = now_sec // cfg.period
    elapsed = now_sec % cfg.period
    remaining = cfg.period - elapsed

    code = _compute_hotp(key_bytes, counter, cfg.digits, cfg.algorithm)
    next_code = _compute_hotp(key_bytes, counter + 1, cfg.digits, cfg.algorithm)
    return TotpCodeResult(
        code=code,
        formatted_code=_format_code(code),
        remaining_seconds=remaining,
        period=cfg.period,
        digits=cfg.digits,
        next_code=next_code,
        next_formatted_code=_format_code(next_code),
        timestamp=now_sec,
        issuer=cfg.issuer,
        label=cfg.label,
    )


# ---- Windows DPAPI 加密 / 解密 ----


class _DataBlob(ctypes.Structure):
    _fields_ = [
        ("cbData", wintypes.DWORD),
        ("pbData", ctypes.POINTER(ctypes.c_char)),
    ]


def _make_blob(data: bytes) -> tuple[_DataBlob, ctypes.Array[ctypes.c_char]]:
    buf = ctypes.create_string_buffer(data, len(data))
    blob = _DataBlob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    return blob, buf


def _dpapi_protect(plaintext: bytes) -> bytes:
    if os.name != "nt":  # pragma: no cover
        raise TotpDecryptError("Windows DPAPI 仅在 Windows 系统上可用。")
    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    crypt32.CryptProtectData.argtypes = [
        ctypes.POINTER(_DataBlob),
        wintypes.LPCWSTR,
        ctypes.POINTER(_DataBlob),
        wintypes.LPVOID,
        wintypes.LPVOID,
        wintypes.DWORD,
        ctypes.POINTER(_DataBlob),
    ]
    crypt32.CryptProtectData.restype = wintypes.BOOL
    kernel32.LocalFree.argtypes = [wintypes.HLOCAL]
    kernel32.LocalFree.restype = wintypes.HLOCAL

    in_blob, _in_buf = _make_blob(plaintext)
    ent_blob, _ent_buf = _make_blob(_DPAPI_ENTROPY)
    out_blob = _DataBlob()

    ok = crypt32.CryptProtectData(
        ctypes.byref(in_blob),
        "EdgePod TOTP Secret",
        ctypes.byref(ent_blob),
        None,
        None,
        0,  # 当前 Windows 用户作用域
        ctypes.byref(out_blob),
    )
    if not ok:
        err = ctypes.get_last_error()
        raise TotpDecryptError(f"Windows DPAPI 加密失败（错误码 {err}）。")
    try:
        return ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        if out_blob.pbData:
            kernel32.LocalFree(out_blob.pbData)


def _dpapi_unprotect(ciphertext: bytes) -> bytes:
    if os.name != "nt":  # pragma: no cover
        raise TotpDecryptError("Windows DPAPI 仅在 Windows 系统上可用。")
    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    crypt32.CryptUnprotectData.argtypes = [
        ctypes.POINTER(_DataBlob),
        ctypes.POINTER(wintypes.LPWSTR),
        ctypes.POINTER(_DataBlob),
        wintypes.LPVOID,
        wintypes.LPVOID,
        wintypes.DWORD,
        ctypes.POINTER(_DataBlob),
    ]
    crypt32.CryptUnprotectData.restype = wintypes.BOOL
    kernel32.LocalFree.argtypes = [wintypes.HLOCAL]
    kernel32.LocalFree.restype = wintypes.HLOCAL

    in_blob, _in_buf = _make_blob(ciphertext)
    ent_blob, _ent_buf = _make_blob(_DPAPI_ENTROPY)
    out_blob = _DataBlob()

    ok = crypt32.CryptUnprotectData(
        ctypes.byref(in_blob),
        None,
        ctypes.byref(ent_blob),
        None,
        None,
        0,
        ctypes.byref(out_blob),
    )
    if not ok:
        raise TotpDecryptError(
            "无法在本机解密该 2FA 密钥（可能来自另一台电脑或其他 Windows 用户）。请编辑配置重新填入 2FA 密钥。"
        )
    try:
        return ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        if out_blob.pbData:
            kernel32.LocalFree(out_blob.pbData)


# ---- 自描述双模式存储编解码（dpapi:<b64> / plain:<secret>） ----


def normalize_storage_mode(mode: str | None) -> str:
    cleaned = (mode or "").strip().lower()
    if cleaned in VALID_TOTP_STORAGE_MODES:
        return cleaned
    return TOTP_STORAGE_DPAPI


def detect_totp_storage(stored: str) -> str:
    """识别已保存字段的存储模式：'' | 'dpapi' | 'plain'。"""
    text = (stored or "").strip()
    if not text:
        return ""
    if text.startswith(_DPAPI_PREFIX):
        return TOTP_STORAGE_DPAPI
    return TOTP_STORAGE_PLAIN


def encode_totp_for_storage(raw_input: str, storage_mode: str = TOTP_STORAGE_DPAPI) -> str:
    """校验并按指定模式编码 2FA 密钥（dpapi 加密或 plain 便携明文）。"""
    cfg = parse_totp_input(raw_input)
    canonical = cfg.canonical_value()
    mode = normalize_storage_mode(storage_mode)
    if mode == TOTP_STORAGE_PLAIN:
        return f"{_PLAIN_PREFIX}{canonical}"
    protected = _dpapi_protect(canonical.encode("utf-8"))
    b64 = base64.b64encode(protected).decode("ascii")
    return f"{_DPAPI_PREFIX}{b64}"


def decode_totp_from_storage(stored: str) -> TotpConfig:
    """从配置字段解码得到内存中的 TotpConfig。"""
    text = (stored or "").strip()
    if not text:
        raise TotpError("该配置未保存 2FA 密钥。")
    if text.startswith(_DPAPI_PREFIX):
        raw_b64 = text[len(_DPAPI_PREFIX) :].strip()
        try:
            cipher = base64.b64decode(raw_b64.encode("ascii"), validate=True)
        except (binascii.Error, ValueError) as exc:
            raise TotpDecryptError("已保存的 DPAPI 2FA 密文已损坏，请重新填入密钥。") from exc
        plain_bytes = _dpapi_unprotect(cipher)
        try:
            plain_str = plain_bytes.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise TotpDecryptError("解密后的 2FA 密钥内容无效，请重新填入密钥。") from exc
        return parse_totp_input(plain_str)
    if text.startswith(_PLAIN_PREFIX):
        return parse_totp_input(text[len(_PLAIN_PREFIX) :])
    # 兼容手动在 JSON 中写入的裸 Base32 / otpauth 字符串
    return parse_totp_input(text)


def can_read_stored_totp(stored: str) -> bool:
    """检查已保存的 2FA 密钥能否在当前设备正常解码（不抛出异常）。"""
    if not (stored or "").strip():
        return False
    try:
        decode_totp_from_storage(stored)
        return True
    except (TotpError, TotpDecryptError):
        return False


def convert_totp_storage(stored: str, target_mode: str) -> tuple[str, bool, str]:
    """将已保存密钥转换为目标存储模式。返回 (new_stored, converted, error_message)。"""
    text = (stored or "").strip()
    if not text:
        return "", False, ""
    target = normalize_storage_mode(target_mode)
    current = detect_totp_storage(text)
    if current == target and (
        (target == TOTP_STORAGE_DPAPI and text.startswith(_DPAPI_PREFIX))
        or (target == TOTP_STORAGE_PLAIN and text.startswith(_PLAIN_PREFIX))
    ):
        return text, False, ""
    try:
        cfg = decode_totp_from_storage(text)
        converted = encode_totp_for_storage(cfg.canonical_value(), target)
        return converted, True, ""
    except (TotpError, TotpDecryptError) as exc:
        return text, False, str(exc)
