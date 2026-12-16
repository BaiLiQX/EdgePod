"""离线 RFC 6238 TOTP 2FA 引擎、Windows DPAPI / 便携明文存储与 API 集成测试。"""

from __future__ import annotations

import base64
import json
import os
from pathlib import Path
import tempfile
import unittest

from edgepod.storage import ConfigStore
from edgepod.totp import (
    TOTP_STORAGE_DPAPI,
    TOTP_STORAGE_PLAIN,
    TotpDecryptError,
    TotpError,
    can_read_stored_totp,
    convert_totp_storage,
    decode_totp_from_storage,
    detect_totp_storage,
    encode_totp_for_storage,
    generate_totp,
    parse_totp_input,
)
from edgepod.web_api import LauncherApi


# RFC 6238 附录 B 官方测试向量密钥：ASCII "12345678901234567890"
RFC_SHA1_SECRET = base64.b32encode(b"12345678901234567890").decode("ascii")
RFC_SHA256_SECRET = base64.b32encode(b"12345678901234567890123456789012").decode("ascii")


class TotpEngineTests(unittest.TestCase):
    def test_rfc6238_official_vectors(self) -> None:
        # RFC 6238 Appendix B: T=59 (8 digits SHA1 -> 94287082, 6 digits -> 287082)
        uri_sha1_8 = f"otpauth://totp/Test:user?secret={RFC_SHA1_SECRET}&digits=8&period=30&algorithm=SHA1"
        res_59 = generate_totp(uri_sha1_8, timestamp=59)
        self.assertEqual(res_59.code, "94287082")
        self.assertEqual(res_59.formatted_code, "9428 7082")
        self.assertEqual(res_59.remaining_seconds, 1)

        res_6 = generate_totp(RFC_SHA1_SECRET, timestamp=59)
        self.assertEqual(res_6.code, "287082")
        self.assertEqual(res_6.formatted_code, "287 082")

        # T=1111111109 (8 digits SHA1 -> 07081804)
        res_111 = generate_totp(uri_sha1_8, timestamp=1111111109)
        self.assertEqual(res_111.code, "07081804")

        # T=59 SHA256 8 digits -> 46119246
        uri_sha256 = f"otpauth://totp/Test?secret={RFC_SHA256_SECRET}&digits=8&period=30&algorithm=SHA256"
        res_256 = generate_totp(uri_sha256, timestamp=59)
        self.assertEqual(res_256.code, "46119246")

    def test_parse_base32_and_otpauth_variants(self) -> None:
        spaced = "jbsw y3dp-ehpk 3pxp"
        cfg = parse_totp_input(spaced)
        self.assertEqual(cfg.secret, "JBSWY3DPEHPK3PXP")
        self.assertEqual(cfg.digits, 6)
        self.assertEqual(cfg.period, 30)
        self.assertEqual(cfg.algorithm, "SHA1")

        uri = "otpauth://totp/OpenAI:alice%40example.com?secret=jbswy3dpehpk3pxp&issuer=OpenAI&digits=6&period=30"
        cfg2 = parse_totp_input(uri)
        self.assertEqual(cfg2.secret, "JBSWY3DPEHPK3PXP")
        self.assertEqual(cfg2.issuer, "OpenAI")
        self.assertEqual(cfg2.label, "alice@example.com")

        with self.assertRaises(TotpError):
            parse_totp_input("otpauth://hotp/Test?secret=JBSWY3DPEHPK3PXP&counter=1")
        with self.assertRaises(TotpError):
            parse_totp_input("not-valid-base32!!!")
        with self.assertRaises(TotpError):
            parse_totp_input("ABCD")

    @unittest.skipUnless(os.name == "nt", "DPAPI 仅在 Windows 上可用")
    def test_dpapi_and_plain_storage_roundtrip_and_convert(self) -> None:
        raw = "JBSW Y3DP EHPK 3PXP"
        dpapi_val = encode_totp_for_storage(raw, TOTP_STORAGE_DPAPI)
        self.assertTrue(dpapi_val.startswith("dpapi:"))
        self.assertNotIn("JBSWY3DPEHPK3PXP", dpapi_val)
        self.assertEqual(detect_totp_storage(dpapi_val), TOTP_STORAGE_DPAPI)
        self.assertTrue(can_read_stored_totp(dpapi_val))

        decoded = decode_totp_from_storage(dpapi_val)
        self.assertEqual(decoded.secret, "JBSWY3DPEHPK3PXP")

        # 转换为便携明文
        plain_val, converted, err = convert_totp_storage(dpapi_val, TOTP_STORAGE_PLAIN)
        self.assertTrue(converted)
        self.assertEqual(err, "")
        self.assertEqual(plain_val, "plain:JBSWY3DPEHPK3PXP")
        self.assertEqual(detect_totp_storage(plain_val), TOTP_STORAGE_PLAIN)

        # 再转回 DPAPI
        dpapi_val2, converted2, err2 = convert_totp_storage(plain_val, TOTP_STORAGE_DPAPI)
        self.assertTrue(converted2)
        self.assertEqual(err2, "")
        self.assertTrue(dpapi_val2.startswith("dpapi:"))
        self.assertEqual(decode_totp_from_storage(dpapi_val2).secret, "JBSWY3DPEHPK3PXP")

        # 损坏的 DPAPI 密文优雅报错
        bad_dpapi = "dpapi:" + base64.b64encode(b"corrupted-ciphertext").decode("ascii")
        self.assertFalse(can_read_stored_totp(bad_dpapi))
        with self.assertRaises(TotpDecryptError):
            decode_totp_from_storage(bad_dpapi)


class TotpWebApiTests(unittest.TestCase):
    @unittest.skipUnless(os.name == "nt", "DPAPI 仅在 Windows 上可用")
    def test_profile_totp_lifecycle_and_settings_migration(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "profiles.json"
            root_dir = Path(tmp) / "profiles"
            api = LauncherApi(ConfigStore(cfg_path))
            api.save_settings({"profiles_root": str(root_dir), "totp_storage_mode": "dpapi"})

            # 1. 创建带 2FA 密钥的配置（默认 DPAPI 加密）
            created = api.save_profile(
                {
                    "name": "ChatGPT 主号",
                    "data_dir": str(root_dir / "chatgpt-main"),
                    "startup_url": "https://chatgpt.com",
                    "totp_secret_input": "JBSW Y3DP EHPK 3PXP",
                    "totp_storage_mode": "dpapi",
                }
            )
            self.assertTrue(created["ok"])
            pid = created["profile_id"]

            # 前端 state 绝不暴露原始或密文 totp_secret
            prof_state = created["state"]["profiles"][0]
            self.assertNotIn("totp_secret", prof_state)
            self.assertTrue(prof_state["has_totp"])
            self.assertEqual(prof_state["totp_storage"], "dpapi")
            self.assertTrue(prof_state["totp_readable"])

            # 磁盘 JSON 中是 dpapi: 密文，不含明文密钥
            raw_disk = cfg_path.read_text(encoding="utf-8")
            self.assertIn("dpapi:", raw_disk)
            self.assertNotIn("JBSWY3DPEHPK3PXP", raw_disk)

            # 2. 按需获取实时 6 位验证码
            code_res = api.get_profile_totp(pid)
            self.assertTrue(code_res["ok"])
            self.assertEqual(len(code_res["code"]), 6)
            self.assertTrue(code_res["code"].isdigit())
            self.assertEqual(code_res["storage_mode"], "dpapi")

            # 3. 编辑配置不重填密钥、但仅切换存储方式为 plain -> 自动转换
            switched = api.save_profile(
                {
                    "id": pid,
                    "name": "ChatGPT 主号",
                    "data_dir": str(root_dir / "chatgpt-main"),
                    "startup_url": "https://chatgpt.com",
                    "totp_secret_input": "",
                    "totp_storage_mode": "plain",
                }
            )
            self.assertTrue(switched["ok"])
            self.assertEqual(switched["state"]["profiles"][0]["totp_storage"], "plain")
            disk_json = json.loads(cfg_path.read_text(encoding="utf-8"))
            self.assertEqual(disk_json["profiles"][0]["totp_secret"], "plain:JBSWY3DPEHPK3PXP")

            # 4. 复制配置不会带走 2FA 密钥
            dup = api.duplicate_profile(pid)
            self.assertTrue(dup["ok"])
            dup_prof = next(p for p in dup["state"]["profiles"] if p["id"] == dup["profile_id"])
            self.assertFalse(dup_prof["has_totp"])

            # 5. 全局设置一键将所有已有 2FA 密钥迁移回 DPAPI
            migrated = api.save_settings(
                {
                    "profiles_root": str(root_dir),
                    "totp_storage_mode": "dpapi",
                    "migrate_existing_totp": True,
                }
            )
            self.assertTrue(migrated["ok"])
            self.assertIn("1 个配置", migrated["message"])
            self.assertEqual(
                next(p for p in migrated["state"]["profiles"] if p["id"] == pid)["totp_storage"],
                "dpapi",
            )

            # 6. 清除 2FA 密钥
            cleared = api.save_profile(
                {
                    "id": pid,
                    "name": "ChatGPT 主号",
                    "data_dir": str(root_dir / "chatgpt-main"),
                    "startup_url": "https://chatgpt.com",
                    "totp_clear": True,
                }
            )
            self.assertTrue(cleared["ok"])
            self.assertFalse(
                next(p for p in cleared["state"]["profiles"] if p["id"] == pid)["has_totp"]
            )

            # 7. 纯内存临时算码接口
            preview = api.preview_totp(RFC_SHA1_SECRET)
            self.assertTrue(preview["ok"])
            self.assertEqual(len(preview["code"]), 6)


if __name__ == "__main__":
    unittest.main()
