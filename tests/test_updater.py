"""GitHub Releases 检查更新、SHA-256 校验与 Windows 便携版安全自更新单元测试。"""

from __future__ import annotations

import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import unittest
import urllib.error
import zipfile

from edgepod.updater import (
    SelfUpdateCapability,
    UpdateManager,
    build_windows_updater_script,
    check_for_updates,
    check_self_update_capability,
    extract_and_validate_portable_zip,
    is_newer_version,
    is_safe_https_url,
    parse_sha256sums,
    parse_version,
    select_release_assets,
    write_updater_script,
)


class _FakeHttpResponse:
    def __init__(
        self,
        body: bytes,
        headers: dict[str, str] | None = None,
        *,
        final_url: str = "",
    ) -> None:
        self._buf = io.BytesIO(body)
        self.headers = headers or {"Content-Length": str(len(body))}
        self._final_url = final_url

    def read(self, size: int = -1) -> bytes:
        return self._buf.read(size)

    def geturl(self) -> str:
        return self._final_url

    def __enter__(self) -> "_FakeHttpResponse":
        return self

    def __exit__(self, *_args: object) -> None:
        self._buf.close()


class _FakeOpener:
    def __init__(self, routes: dict[str, bytes | Exception | _FakeHttpResponse]) -> None:
        self._routes = routes

    def open(self, req: object, timeout: int = 15) -> _FakeHttpResponse:  # noqa: ARG002
        url = req.full_url if hasattr(req, "full_url") else str(req)
        if url not in self._routes:
            raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)
        target = self._routes[url]
        if isinstance(target, Exception):
            raise target
        if isinstance(target, _FakeHttpResponse):
            return target
        return _FakeHttpResponse(target, final_url=url)


def _build_fake_portable_zip(
    zip_path: Path,
    *,
    exe_name: str = "EdgePod.exe",
    exe_content: bytes = b"new-exe-binary",
    internal_files: dict[str, bytes] | None = None,
    include_data_dir: bool = True,
    nested_root: str = "EdgePod",
) -> bytes:
    prefix = f"{nested_root}/" if nested_root else ""
    files = internal_files or {"python313.dll": b"dll-v2"}
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(f"{prefix}{exe_name}", exe_content)
        for rel, content in files.items():
            zf.writestr(f"{prefix}_internal/{rel}", content)
        zf.writestr(f"{prefix}assets/pod_edge.ico", b"ico-v2")
        zf.writestr(f"{prefix}使用说明.txt", "新版说明".encode("utf-8"))
        if include_data_dir:
            zf.writestr(f"{prefix}data/profiles.json", b'{"should_never_overwrite": true}')
    return zip_path.read_bytes()


class TestUpdaterLogic(unittest.TestCase):
    def test_version_parsing_and_comparison(self) -> None:
        self.assertTrue(is_newer_version("v1.2.8", "1.2.7"))
        self.assertTrue(is_newer_version("1.3.0", "v1.2.9"))
        self.assertTrue(is_newer_version("1.2.7.1", "1.2.7"))
        self.assertFalse(is_newer_version("1.2.7", "1.2.7"))
        self.assertFalse(is_newer_version("v1.2.6", "1.2.7"))

        # SemVer 预发布排序：1.3.0 > 1.3.0-rc.2 > 1.3.0-rc.1 > 1.2.7
        self.assertTrue(is_newer_version("1.3.0-rc.1", "1.2.7"))
        self.assertTrue(is_newer_version("1.3.0-rc.2", "1.3.0-rc.1"))
        self.assertTrue(is_newer_version("1.3.0", "1.3.0-rc.2"))
        self.assertFalse(is_newer_version("1.3.0-rc.2", "1.3.0"))

        self.assertIsNone(parse_version("invalid-tag"))
        self.assertFalse(is_newer_version("invalid-tag", "1.2.7"))

    def test_safe_https_url_validation(self) -> None:
        self.assertTrue(is_safe_https_url("https://github.com/BaiLiQX/EdgePod/releases"))
        self.assertFalse(is_safe_https_url("http://github.com/BaiLiQX/EdgePod/releases"))
        self.assertFalse(is_safe_https_url("file:///C:/Windows/win.ini"))
        self.assertFalse(is_safe_https_url("javascript:alert(1)"))

    def test_parse_sha256sums_and_asset_selection(self) -> None:
        h = "a" * 64
        txt = f"{h.upper()}  EdgePod-v1.2.8-win64-portable.zip\n"
        self.assertEqual(parse_sha256sums(txt, "EdgePod-v1.2.8-win64-portable.zip"), h)
        self.assertEqual(parse_sha256sums(f"{h} *EdgePod-v1.2.8-win64-portable.zip", "edgepod-v1.2.8-win64-portable.zip"), h)
        self.assertIsNone(parse_sha256sums(txt, "other.zip"))

        assets = [
            {"name": "source.zip", "browser_download_url": "https://example.com/source.zip"},
            {
                "name": "EdgePod-v1.2.8-win64-portable.zip",
                "browser_download_url": "https://github.com/BaiLiQX/EdgePod/releases/download/v1.2.8/EdgePod-v1.2.8-win64-portable.zip",
                "size": 123456,
            },
            {
                "name": "SHA256SUMS.txt",
                "browser_download_url": "https://github.com/BaiLiQX/EdgePod/releases/download/v1.2.8/SHA256SUMS.txt",
            },
        ]
        zip_a, sha_a = select_release_assets(assets)
        self.assertIsNotNone(zip_a)
        self.assertIsNotNone(sha_a)
        self.assertEqual(zip_a["name"], "EdgePod-v1.2.8-win64-portable.zip")
        self.assertEqual(sha_a["name"], "SHA256SUMS.txt")

    def test_capability_guard_source_vs_frozen(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            app_dir = Path(tmp)
            exe_path = app_dir / "EdgePod.exe"
            exe_path.write_bytes(b"exe")

            src_cap = check_self_update_capability(
                is_frozen=False,
                base_dir=app_dir,
                executable_path=exe_path,
            )
            self.assertFalse(src_cap.can_self_update)
            self.assertIn("源码运行", src_cap.reason)

            frozen_cap = check_self_update_capability(
                is_frozen=True,
                base_dir=app_dir,
                executable_path=exe_path,
            )
            if os.name == "nt":
                self.assertTrue(frozen_cap.can_self_update, frozen_cap.reason)

            outside_cap = check_self_update_capability(
                is_frozen=True,
                base_dir=app_dir,
                executable_path=app_dir.parent / "other.exe",
            )
            self.assertFalse(outside_cap.can_self_update)

    def test_extract_portable_zip_strips_data_and_blocks_zip_slip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            good_zip = base / "good.zip"
            _build_fake_portable_zip(good_zip, include_data_dir=True)

            staged = extract_and_validate_portable_zip(good_zip, base / "out_good")
            self.assertTrue((staged / "EdgePod.exe").is_file())
            self.assertTrue((staged / "_internal" / "python313.dll").is_file())
            # 必须剔除新包内自带的 data/ 目录，杜绝覆盖用户配置
            self.assertFalse((staged / "data").exists())

            # Zip Slip 必须被拒绝
            slip_zip = base / "slip.zip"
            with zipfile.ZipFile(slip_zip, "w") as zf:
                zf.writestr("../escape.txt", b"evil")
            with self.assertRaises(ValueError):
                extract_and_validate_portable_zip(slip_zip, base / "out_slip")

            # 缺少 _internal 必须被拒绝
            bad_zip = base / "bad.zip"
            with zipfile.ZipFile(bad_zip, "w") as zf:
                zf.writestr("EdgePod/EdgePod.exe", b"exe-only")
            with self.assertRaises(ValueError):
                extract_and_validate_portable_zip(bad_zip, base / "out_bad")

    def test_check_for_updates_and_rate_limit_error(self) -> None:
        api_url = "https://api.github.com/repos/BaiLiQX/EdgePod/releases/latest"
        cap = SelfUpdateCapability(
            can_self_update=True,
            is_frozen=True,
            app_dir=r"D:\LocalTools\EdgePod",
            exe_name="EdgePod.exe",
        )
        payload = {
            "tag_name": "v1.2.8",
            "name": "EdgePod v1.2.8",
            "body": "### 新增\n- 支持应用内安全更新",
            "html_url": "https://github.com/BaiLiQX/EdgePod/releases/tag/v1.2.8",
            "published_at": "2026-12-18T08:00:00Z",
            "assets": [
                {
                    "name": "EdgePod-v1.2.8-win64-portable.zip",
                    "browser_download_url": "https://github.com/BaiLiQX/EdgePod/releases/download/v1.2.8/EdgePod-v1.2.8-win64-portable.zip",
                    "size": 2048,
                }
            ],
        }
        opener = _FakeOpener({api_url: json.dumps(payload).encode("utf-8")})
        res = check_for_updates(
            current_version="1.2.7",
            api_url=api_url,
            capability=cap,
            opener=opener,  # type: ignore[arg-type]
        )
        self.assertTrue(res.ok, res.error)
        self.assertTrue(res.has_update)
        self.assertEqual(res.latest_version, "1.2.8")
        self.assertTrue(res.can_self_update)

        # 限流 403 且回退也不可用时应返回友好中文提示
        err_opener = _FakeOpener({api_url: urllib.error.HTTPError(api_url, 403, "Forbidden", {}, None)})
        err_res = check_for_updates(
            current_version="1.2.7",
            api_url=api_url,
            capability=cap,
            opener=err_opener,  # type: ignore[arg-type]
        )
        self.assertFalse(err_res.ok)
        self.assertIn("频率受限", err_res.error)

        # 限流 403 时自动回退到 GitHub 网页重定向 + Atom 源 + HEAD 探测附件
        web_latest = "https://github.com/BaiLiQX/EdgePod/releases/latest"
        atom_url = "https://github.com/BaiLiQX/EdgePod/releases.atom"
        zip_url = "https://github.com/BaiLiQX/EdgePod/releases/download/v1.2.8/EdgePod-v1.2.8-win64-portable.zip"
        sha_url = "https://github.com/BaiLiQX/EdgePod/releases/download/v1.2.8/SHA256SUMS.txt"
        atom_xml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<feed xmlns="http://www.w3.org/2005/Atom">'
            '<entry>'
            '<id>tag:github.com,2008:Repository/1/v1.2.8</id>'
            '<updated>2026-12-18T08:00:00Z</updated>'
            '<link rel="alternate" type="text/html" href="https://github.com/BaiLiQX/EdgePod/releases/tag/v1.2.8"/>'
            '<title>EdgePod v1.2.8</title>'
            '<content type="html">&lt;ul&gt;&lt;li&gt;新增自动更新&lt;/li&gt;&lt;/ul&gt;</content>'
            '</entry>'
            '</feed>'
        ).encode("utf-8")
        fb_opener = _FakeOpener(
            {
                api_url: urllib.error.HTTPError(api_url, 403, "Forbidden", {}, None),
                web_latest: _FakeHttpResponse(
                    b"",
                    final_url="https://github.com/BaiLiQX/EdgePod/releases/tag/v1.2.8",
                ),
                atom_url: atom_xml,
                zip_url: _FakeHttpResponse(b"", headers={"Content-Length": "4096"}),
                sha_url: _FakeHttpResponse(b"", headers={"Content-Length": "120"}),
            }
        )
        fb_res = check_for_updates(
            current_version="1.2.7",
            api_url=api_url,
            capability=cap,
            opener=fb_opener,  # type: ignore[arg-type]
        )
        self.assertTrue(fb_res.ok, fb_res.error)
        self.assertTrue(fb_res.has_update)
        self.assertEqual(fb_res.latest_version, "1.2.8")
        self.assertEqual(fb_res.asset_size, 4096)
        self.assertEqual(fb_res.sha256_url, sha_url)
        self.assertIn("新增自动更新", fb_res.release_notes)

    def test_update_manager_download_verify_and_sha_mismatch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            app_dir = base / "app"
            app_dir.mkdir()
            staging_parent = base / "staging"
            zip_file = base / "release.zip"
            zip_bytes = _build_fake_portable_zip(zip_file)
            good_sha = hashlib.sha256(zip_bytes).hexdigest()

            api_url = "https://api.github.com/repos/BaiLiQX/EdgePod/releases/latest"
            zip_url = "https://github.com/BaiLiQX/EdgePod/releases/download/v1.2.8/EdgePod-v1.2.8-win64-portable.zip"
            sha_url = "https://github.com/BaiLiQX/EdgePod/releases/download/v1.2.8/SHA256SUMS.txt"

            release_json = json.dumps(
                {
                    "tag_name": "v1.2.8",
                    "name": "v1.2.8",
                    "body": "测试更新",
                    "html_url": "https://github.com/BaiLiQX/EdgePod/releases/tag/v1.2.8",
                    "assets": [
                        {
                            "name": "EdgePod-v1.2.8-win64-portable.zip",
                            "browser_download_url": zip_url,
                            "size": len(zip_bytes),
                        },
                        {
                            "name": "SHA256SUMS.txt",
                            "browser_download_url": sha_url,
                        },
                    ],
                }
            ).encode("utf-8")

            cap = SelfUpdateCapability(
                can_self_update=True,
                is_frozen=True,
                app_dir=str(app_dir),
                exe_name="EdgePod.exe",
            )
            launched_scripts: list[Path] = []

            def fake_launcher(script_path: Path) -> int:
                launched_scripts.append(script_path)
                return 43210

            # 1) 正常校验通过 → ready → 生成脚本并拉起
            good_opener = _FakeOpener(
                {
                    api_url: release_json,
                    zip_url: zip_bytes,
                    sha_url: f"{good_sha}  EdgePod-v1.2.8-win64-portable.zip\n".encode("utf-8"),
                }
            )
            mgr = UpdateManager(
                current_version="1.2.7",
                api_url=api_url,
                staging_parent=staging_parent,
                capability_fn=lambda: cap,
                opener_factory=lambda: good_opener,  # type: ignore[arg-type,return-value]
                launcher_fn=fake_launcher,
            )
            chk = mgr.check()
            self.assertTrue(chk["ok"], chk)
            dl = mgr.start_download()
            self.assertTrue(dl["ok"], dl)

            deadline = time.monotonic() + 5.0
            while time.monotonic() < deadline:
                st = mgr.get_status()
                if st["phase"] in ("ready", "error", "cancelled"):
                    break
                time.sleep(0.05)

            st = mgr.get_status()
            self.assertEqual(st["phase"], "ready", st)
            self.assertTrue(st["sha256_verified"])
            self.assertTrue(st["ready_to_apply"])

            applied = mgr.launch_staged_update(target_pid=999999)
            self.assertTrue(applied["ok"], applied)
            self.assertEqual(applied["helper_pid"], 43210)
            self.assertEqual(len(launched_scripts), 1)
            self.assertTrue(launched_scripts[0].is_file())
            script_text = launched_scripts[0].read_text(encoding="utf-8-sig")
            self.assertIn("data", script_text)
            self.assertIn(".edgepod-update-backup-", script_text)

            # 2) SHA-256 不匹配必须中止并报错
            bad_opener = _FakeOpener(
                {
                    api_url: release_json,
                    zip_url: zip_bytes,
                    sha_url: f"{'0' * 64}  EdgePod-v1.2.8-win64-portable.zip\n".encode("utf-8"),
                }
            )
            mgr_bad = UpdateManager(
                current_version="1.2.7",
                api_url=api_url,
                staging_parent=staging_parent,
                capability_fn=lambda: cap,
                opener_factory=lambda: bad_opener,  # type: ignore[arg-type,return-value]
                launcher_fn=fake_launcher,
            )
            self.assertTrue(mgr_bad.check()["ok"])
            self.assertTrue(mgr_bad.start_download()["ok"])
            deadline = time.monotonic() + 5.0
            while time.monotonic() < deadline:
                st_bad = mgr_bad.get_status()
                if st_bad["phase"] in ("ready", "error", "cancelled"):
                    break
                time.sleep(0.05)
            st_bad = mgr_bad.get_status()
            self.assertEqual(st_bad["phase"], "error")
            self.assertIn("SHA-256", st_bad["error"])

    @unittest.skipUnless(os.name == "nt", "Windows PowerShell updater integration test")
    def test_windows_updater_script_replaces_files_and_preserves_data(self) -> None:
        ps_exe = shutil.which("powershell.exe")
        if not ps_exe:
            self.skipTest("powershell.exe not found")

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            app_dir = base / "EdgePod-App"
            app_dir.mkdir()
            (app_dir / "_internal").mkdir()
            (app_dir / "_internal" / "stale_old.dll").write_text("old", encoding="utf-8")
            (app_dir / "data").mkdir()
            user_data_file = app_dir / "data" / "profiles.json"
            user_data_file.write_text('{"keep": "user-secret-profiles"}', encoding="utf-8")
            # 使用无窗口 .cmd 作为模拟可执行文件，被重启后写出标记文件
            (app_dir / "EdgePodMock.cmd").write_text("@echo off\r\necho old>restarted.txt\r\n", encoding="ascii")

            staging_root = base / "staging" / "v1.2.8"
            source_dir = staging_root / "extracted" / "EdgePod"
            (source_dir / "_internal").mkdir(parents=True)
            (source_dir / "_internal" / "fresh_new.dll").write_text("new", encoding="utf-8")
            (source_dir / "EdgePodMock.cmd").write_text(
                "@echo off\r\necho v1.2.8>restarted.txt\r\n",
                encoding="ascii",
            )
            # 刻意塞入一个 data 目录验证脚本自身也会双保险跳过
            (source_dir / "data").mkdir()
            (source_dir / "data" / "profiles.json").write_text('{"corrupted": true}', encoding="utf-8")

            log_path = base / "staging" / "last-update.log"
            script_path = staging_root / "apply_update.ps1"
            content = build_windows_updater_script(
                target_pid=99999999,  # 不存在的 PID，脚本立即进入替换流程
                app_dir=app_dir,
                source_dir=source_dir,
                staging_root=staging_root,
                exe_name="EdgePodMock.cmd",
                log_path=log_path,
            )
            write_updater_script(script_path, content)

            proc = subprocess.run(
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
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, f"stdout={proc.stdout}\nstderr={proc.stderr}")

            # 1) 用户 data/profiles.json 必须原封不动
            self.assertEqual(
                user_data_file.read_text(encoding="utf-8"),
                '{"keep": "user-secret-profiles"}',
            )
            # 2) 旧 _internal 废弃文件已清空，新文件已就位
            self.assertFalse((app_dir / "_internal" / "stale_old.dll").exists())
            self.assertTrue((app_dir / "_internal" / "fresh_new.dll").is_file())
            # 3) 备份目录已清理
            leftover_backups = [p for p in app_dir.iterdir() if p.name.startswith(".edgepod-update-backup")]
            self.assertEqual(leftover_backups, [])
            # 4) 等待模拟新版启动后写出的标记文件
            marker = app_dir / "restarted.txt"
            deadline = time.monotonic() + 5.0
            while time.monotonic() < deadline and not marker.is_file():
                time.sleep(0.1)
            self.assertTrue(marker.is_file(), "Updated executable was not relaunched")
            self.assertEqual(marker.read_text(encoding="ascii").strip(), "v1.2.8")


if __name__ == "__main__":
    unittest.main()
