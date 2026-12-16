"""本地目录删除防误删安全校验测试。"""

from __future__ import annotations

import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from edgepod.models import Profile
from edgepod.safety import validate_directory_for_deletion


class TestSafetyValidation(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name)
        self.root = self.base / "Edge-Profiles"
        self.root.mkdir()
        self.outside = self.base / "Outside-Dir"
        self.outside.mkdir()

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_valid_isolated_subdir_allowed(self) -> None:
        target = self.root / "chatgpt-1"
        target.mkdir()
        (target / "sample.txt").write_text("hello", encoding="utf-8")

        p1 = Profile(id="1", name="ChatGPT 1", data_dir=str(target))
        p2 = Profile(id="2", name="ChatGPT 2", data_dir=str(self.root / "chatgpt-2"))

        res = validate_directory_for_deletion(
            target_dir=str(target),
            profiles_root=str(self.root),
            all_profiles=[p1, p2],
            deleting_profile_id="1",
            is_running=False,
        )
        self.assertTrue(res.allowed, res.reason)
        self.assertTrue(res.exists)
        self.assertEqual(res.file_count, 1)
        self.assertEqual(res.total_bytes, 5)

    def test_reject_running_profile(self) -> None:
        target = self.root / "running-prof"
        target.mkdir()
        p1 = Profile(id="1", name="Running", data_dir=str(target))
        res = validate_directory_for_deletion(
            target_dir=str(target),
            profiles_root=str(self.root),
            all_profiles=[p1],
            deleting_profile_id="1",
            is_running=True,
        )
        self.assertFalse(res.allowed)
        self.assertIn("正在运行", res.reason)

    def test_reject_root_itself_and_outside_dir(self) -> None:
        p_root = Profile(id="1", name="Root", data_dir=str(self.root))
        res_root = validate_directory_for_deletion(
            target_dir=str(self.root),
            profiles_root=str(self.root),
            all_profiles=[p_root],
            deleting_profile_id="1",
        )
        self.assertFalse(res_root.allowed)

        p_out = Profile(id="2", name="Outside", data_dir=str(self.outside))
        res_out = validate_directory_for_deletion(
            target_dir=str(self.outside),
            profiles_root=str(self.root),
            all_profiles=[p_out],
            deleting_profile_id="2",
        )
        self.assertFalse(res_out.allowed)
        self.assertIn("受管根目录", res_out.reason)

    def test_reject_drive_root_and_relative_path(self) -> None:
        res_drive = validate_directory_for_deletion(
            target_dir=r"C:\\",
            profiles_root=str(self.root),
            all_profiles=[],
            deleting_profile_id="1",
        )
        self.assertFalse(res_drive.allowed)

        res_rel = validate_directory_for_deletion(
            target_dir="relative\\dir",
            profiles_root=str(self.root),
            all_profiles=[],
            deleting_profile_id="1",
        )
        self.assertFalse(res_rel.allowed)

    def test_reject_shared_or_nested_profile_dirs(self) -> None:
        parent_dir = self.root / "shared"
        child_dir = parent_dir / "nested"
        child_dir.mkdir(parents=True)

        p1 = Profile(id="1", name="P1", data_dir=str(parent_dir))
        p2 = Profile(id="2", name="P2", data_dir=str(child_dir))

        res_parent = validate_directory_for_deletion(
            target_dir=str(parent_dir),
            profiles_root=str(self.root),
            all_profiles=[p1, p2],
            deleting_profile_id="1",
        )
        self.assertFalse(res_parent.allowed)
        self.assertIn("共享或嵌套", res_parent.reason)

        res_child = validate_directory_for_deletion(
            target_dir=str(child_dir),
            profiles_root=str(self.root),
            all_profiles=[p1, p2],
            deleting_profile_id="2",
        )
        self.assertFalse(res_child.allowed)
        self.assertIn("共享或嵌套", res_child.reason)

    def test_reject_windows_junction(self) -> None:
        if os.name != "nt":
            self.skipTest("仅在 Windows 测试 Junction")
        junction_path = self.root / "linked-profile"
        proc = subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(junction_path), str(self.outside)],
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0:
            self.skipTest(f"无法创建测试 Junction: {proc.stderr}")

        try:
            p = Profile(id="1", name="Junction", data_dir=str(junction_path))
            res = validate_directory_for_deletion(
                target_dir=str(junction_path),
                profiles_root=str(self.root),
                all_profiles=[p],
                deleting_profile_id="1",
            )
            self.assertFalse(res.allowed)
            self.assertIn("符号链接", res.reason)
        finally:
            subprocess.run(["cmd", "/c", "rmdir", str(junction_path)], capture_output=True)


if __name__ == "__main__":
    unittest.main()
