# EdgePod

[![Release](https://img.shields.io/github/v/release/BaiLiQX/EdgePod?display_name=tag&color=0067c0)](https://github.com/BaiLiQX/EdgePod/releases)
[![Platform](https://img.shields.io/badge/platform-Windows%2010%2F11%20x64-0ea5a4)](#下载与使用)
[![License](https://img.shields.io/github/license/BaiLiQX/EdgePod?color=64748b)](LICENSE)

给 Windows 用户的轻量 **Microsoft Edge 多账号隔离启动器**。绿色解压即用，不依赖 Electron，也不动你的日常浏览器配置。

如果你同时维护多个 ChatGPT Plus / Team、Claude、Gemini 或工作/个人账号，不想反复切号、清 Cookie，也不想手动维护一堆 `--user-data-dir` 快捷方式，EdgePod 就是干这件事的。

---

## 能做什么

- **一账号一隔离环境**：每个配置自动分配独立的 Edge 数据目录（默认收纳在 `D:\Edge-Profiles`），Cookie、登录态与扩展完全隔离；新建环境默认跳过首次引导并屏蔽微软账号自动同步，开箱就是干净浏览器。
- **和日常 Edge 一眼区分**：EdgePod 启动的隔离窗口默认换用紫色 Pod 图标，并在 Windows 任务栏独立分组，不会和自己日常用的 Edge 混在一起。
- **内置离线 2FA 验证码 & 伴随浮窗**：支持给账号绑定 TOTP 密钥（Base32 或 `otpauth://`），纯本地算码。打开带 2FA 的隔离 Edge 时，右上角会自动吸附一个小巧的 6 位码浮窗，点一下自动复制并切回浏览器直接 `Ctrl+V`；切去别的软件自动隐藏，关掉 Edge 自动消失。
- **Codex 多号切换与额度总览**（可选，本机安装了 Codex 时自动启用）：
  - 点卡片上的「登录 Codex」直接用对应隔离 Edge 走官方 OAuth（或切设备码）完成授权，所有账号继续共用同一套 `~/.codex` 规则、技能与配置；
  - 顶部主台展示当前生效账号的 5 小时 / 7 天限额、重置倒计时、订阅到期日提醒，并可一键正常重启 Codex 桌面端加载新登录态；
  - 默认关闭后台轮询（仅启动、登录和手动点刷新时查询，内置 30 秒冷却），尽量减少多余请求。
- **独立代理 & 安全管理**：每个配置可单独填代理参数（留空不生效）；实时查看运行状态并正常关闭窗口（不强杀，避免损坏浏览器数据）；支持生成桌面快捷方式。
- **应用内安全更新**（默认关闭自动检查）：在「设置」中可随时手动检查 GitHub Releases 新版（自动继承 Windows 系统代理），便携版支持下载、SHA-256 校验、自动保留 `data\profiles.json` 并一键重启更新（异常自动回滚）。

---

## 下载与使用

前往 [Releases](https://github.com/BaiLiQX/EdgePod/releases) 下载最新版的 `EdgePod-v*-win64-portable.zip`：

1. 解压到任意文件夹（例如 `D:\Tools\EdgePod`）。
2. 双击 `EdgePod.exe` 运行，无需安装 Python 或其他运行库。
3. 点右上角 **「新建配置」**，填个名字和常用网址（如 `https://chatgpt.com`），点 **「启动」** 即可。

> **系统要求**：Windows 11（自带 WebView2），或已安装 Microsoft Edge / WebView2 的 64 位 Windows 10。

### 在线更新 / 覆盖升级

- **应用内一键更新（推荐）**：打开右上角「设置」→「软件更新」→ 点击 **「检查更新」**，检测到新版本后可在应用内下载便携包、自动核验 `SHA256SUMS.txt` 并重启完成原地替换（自动保留 `data\profiles.json`，不影响正在运行的隔离 Edge 窗口）。也可按需在设置中开启「启动时自动静默检查更新」（默认关闭）。
- **手动覆盖升级**：直接用新版压缩包里的文件覆盖旧目录即可，**保留原来的 `data\profiles.json`**，你的所有账号配置、备注、2FA 密钥和额度缓存都会原样继承。

---

## 常见问题

**1. 配置文件存在哪？会联网上传我的数据吗？**  
所有配置都存在软件同级的 `data\profiles.json` 里。EdgePod 自身不收集统计信息、不上传任何配置，也不读取 Edge 内部的 Cookie 或历史记录。仅在你主动点击检查/下载更新（或主动开启启动自动检查更新）时，会只读访问 GitHub Releases；使用 Codex 登录或刷新额度时，会调用你本机的官方 `codex` CLI。

**2. 2FA 密钥安全吗？换台电脑还能用吗？**  
提供两种存储方式，可在单个配置或「设置」里随时互转：
- **本机加密（默认）**：用 Windows DPAPI 加密后存盘，文件里看不到明文；如果整包拷到另一台电脑，需要重填 2FA 密钥。
- **便携明文**：整包拷走就能直接出码，只建议在个人离线环境使用。  
另外在「设置」里也能打开 **临时算码器**，粘贴即用、关闭即清，不写磁盘。

**3. 删除一个配置会把我的浏览器登录态删掉吗？**  
默认**只删除配置记录**，不会碰你的本地目录。如果你确实想清理磁盘空间，可以主动勾选移入 Windows 回收站——程序会强制校验路径安全性、要求输入完整配置名二次确认，且移入回收站后仍可手动恢复。

**4. 常用快捷键**  
`Ctrl+N` 新建配置 · `Ctrl+K` 搜索 · `F5` 刷新运行状态 · `Esc` 关闭弹窗 · 双击卡片快速启动。

---

## 更新日志

各版本详细改动见 [CHANGELOG.md](CHANGELOG.md)。

---

## 从源码运行与构建

需要 Python 3.11–3.13 与 [uv](https://docs.astral.sh/uv/)：

```powershell
uv sync --python 3.13 --group build
uv run python main.py                              # 运行
uv run python -m unittest discover -s tests -v     # 测试
uv run --group build python scripts/build_portable.py  # 打包 dist/ 便携版与 zip
```

## License

[MIT](LICENSE)
