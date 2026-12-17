"""构建 EdgePod 绿色便携版文件夹、Release 压缩包与 SHA256SUMS.txt。"""

from __future__ import annotations

import hashlib
from pathlib import Path
import shutil
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from edgepod import APP_NAME, __version__  # noqa: E402


DIST_DIR = ROOT / "dist"
BUILD_DIR = ROOT / "build"
BUNDLE_DIR = DIST_DIR / APP_NAME
ZIP_NAME = f"{APP_NAME}-v{__version__}-win64-portable.zip"
ZIP_PATH = DIST_DIR / ZIP_NAME
SHA_PATH = DIST_DIR / "SHA256SUMS.txt"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def run_build() -> Path:
    icon_path = ROOT / "assets" / "app.ico"
    pod_icon_path = ROOT / "assets" / "pod_edge.ico"
    if not icon_path.is_file() or not pod_icon_path.is_file():
        subprocess.run([sys.executable, str(ROOT / "scripts" / "make_icon.py")], check=True)

    # 保护用户本地测试留在 dist/EdgePod/data/ 里的 profiles.json（绝不打进公开 zip，构建后原样恢复）
    preserved_profiles: bytes | None = None
    local_profiles_file = BUNDLE_DIR / "data" / "profiles.json"
    if local_profiles_file.is_file():
        preserved_profiles = local_profiles_file.read_bytes()

    # 清理旧产物
    if BUNDLE_DIR.exists():
        shutil.rmtree(BUNDLE_DIR)
    for old_artifact in (ZIP_PATH, SHA_PATH):
        if old_artifact.exists():
            old_artifact.unlink()

    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onedir",
        "--windowed",
        f"--name={APP_NAME}",
        f"--icon={icon_path}",
        f"--distpath={DIST_DIR}",
        f"--workpath={BUILD_DIR}",
        f"--specpath={BUILD_DIR}",
        # 内嵌前端资源与图标
        f"--add-data={ROOT / 'edgepod' / 'web'};edgepod/web",
        f"--add-data={icon_path};assets",
        f"--add-data={pod_icon_path};assets",
        # pywebview / pythonnet / clr_loader 必需数据与平台模块
        "--collect-data=webview",
        "--collect-data=pythonnet",
        "--collect-data=clr_loader",
        "--hidden-import=webview.platforms.edgechromium",
        "--hidden-import=webview.platforms.winforms",
        "--hidden-import=clr",
        # 剔除未使用的标准库与旧 tkinter GUI，减小体积
        "--exclude-module=tkinter",
        "--exclude-module=_tkinter",
        "--exclude-module=edgepod.gui",
        "--exclude-module=unittest",
        "--exclude-module=pydoc",
        "--exclude-module=doctest",
        "--exclude-module=test",
        str(ROOT / "launcher_entry.py"),
    ]

    print(f"Building {APP_NAME} v{__version__} with PyInstaller...")
    subprocess.run(cmd, cwd=str(ROOT), check=True)

    # 预创建空的便携 data 目录，拷贝独立 Pod 浏览器图标供任务栏与桌面快捷方式长期引用
    (BUNDLE_DIR / "data").mkdir(parents=True, exist_ok=True)
    (BUNDLE_DIR / "assets").mkdir(parents=True, exist_ok=True)
    shutil.copy2(pod_icon_path, BUNDLE_DIR / "assets" / "pod_edge.ico")
    quick_guide = BUNDLE_DIR / "使用说明.txt"
    quick_guide.write_text(
        f"{APP_NAME} v{__version__}（Windows 11 绿色便携版）\n"
        "========================================\n\n"
        f"1. 直接双击 {APP_NAME}.exe 即可运行，无需安装 Python 或其他运行库。\n"
        "2. 配置文件自动保存在本目录的 data\\profiles.json，拷贝整个文件夹到其他电脑即可保留配置。\n"
        "3. 各 Edge 隔离环境数据默认存放在 D:\\Edge-Profiles 下（可在软件内「设置」修改）。\n"
        "4. 所有配置均纯本地存储，不收集统计、不读取 Edge 内部数据；仅在你主动检查/下载更新时访问 GitHub Releases。\n",
        encoding="utf-8",
    )

    # 打包为 zip（顶层保留 EdgePod/ 目录，解压即用不散落文件）
    print(f"Creating portable zip: {ZIP_PATH}")
    with zipfile.ZipFile(ZIP_PATH, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for file_path in sorted(BUNDLE_DIR.rglob("*")):
            if file_path.is_file():
                arcname = Path(APP_NAME) / file_path.relative_to(BUNDLE_DIR)
                zf.write(file_path, arcname=str(arcname))

    checksum = sha256_file(ZIP_PATH)
    SHA_PATH.write_text(f"{checksum}  {ZIP_NAME}\n", encoding="utf-8")

    if preserved_profiles is not None:
        local_profiles_file.parent.mkdir(parents=True, exist_ok=True)
        local_profiles_file.write_bytes(preserved_profiles)
        print(f"Restored local user config (excluded from zip): {local_profiles_file}")

    dir_bytes = sum(p.stat().st_size for p in BUNDLE_DIR.rglob("*") if p.is_file())
    zip_bytes = ZIP_PATH.stat().st_size
    print(f"Done! Folder: {BUNDLE_DIR} ({dir_bytes / (1024 * 1024):.2f} MB)")
    print(f"Done! Zip:    {ZIP_PATH} ({zip_bytes / (1024 * 1024):.2f} MB)")
    print(f"SHA256:       {checksum}")
    return ZIP_PATH


if __name__ == "__main__":
    run_build()
