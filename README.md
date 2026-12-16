# EdgePod

Windows 11 轻量 **Microsoft Edge 多配置隔离启动器**（绿色便携版，复用系统原生 WebView2，非 Electron）。

为多账号场景（如多个 ChatGPT Plus / Claude / Gemini / 工作与个人订阅账号）通过 `--user-data-dir` 管理互相隔离的 Edge 环境，彻底告别手动复制快捷方式和拼接启动参数。

## 下载与使用（绿色免安装）

前往本仓库的 [**Releases 页面**](https://github.com/BaiLiQX/EdgePod/releases) 下载最新的 `EdgePod-v*-win64-portable.zip`：

1. 解压压缩包到任意目录（例如 `D:\Tools\EdgePod`）。
2. 双击运行 `EdgePod.exe` 即可，**无需目标电脑安装 Python 或 .NET 运行时**。
3. 配置文件自动保存在软件同级的 `data\profiles.json`，整包拷贝到其他 Windows 10/11 电脑即可沿用配置。

> **系统要求**：Windows 11（已内置 WebView2），或已安装 Microsoft Edge / WebView2 Runtime 的 Windows 10 64 位系统。

## 核心功能

- **多配置隔离管理 & 默认纯净基础配置**：图形界面增删改、复制配置（名称、备注、独立数据目录、默认启动网址、是否启用 `--app` 应用模式），新建配置默认统一收纳在 `D:\Edge-Profiles\<独立子目录>` 下；默认采用**纯净基础模式**（自动附带 `--no-first-run`、`--no-default-browser-check`、`--disable-sync`、`--disable-features=msImplicitSignIn,msEdgeAccountConsistency`，不弹欢迎/导入历史向导、不自动联动微软账号同步），如需登录微软账号同步书签/扩展或彻底禁用扩展（`--disable-extensions`），可在新建/编辑配置时按需勾选。
- **现代 Windows 11 界面**：支持浅色 / 深色 / 跟随系统主题、卡片视图与列表视图切换、搜索与状态筛选（全部 / 运行中 / 应用模式 / 已配代理）、常用 AI 站点网址快捷填入与实时启动命令预览。
- **独立 Pod 浏览器图标 & 任务栏分组**：EdgePod 启动的常规隔离 Edge 窗口与生成的桌面 `.lnk` 快捷方式默认使用专属紫罗兰色 **Pod 图标**（`assets/pod_edge.ico`）并通过 Win32 `WM_SETICON` + `AppUserModelID` 在 Windows 11 任务栏与本机原生 Edge 分开显示，一眼区分原生浏览器与隔离舱窗口（不修改任何 Edge 内部文件）。
- **订阅到期时间自动识别与手动覆盖**：
  - 允许以只读方式本地解码 `~/.codex/auth.json` 中的 `id_token` JWT 声明（仅提取 `chatgpt_subscription_active_until`，0 网络请求、不保存任何令牌），自动填充当前生效配置的订阅到期日并在主台与卡片展示剩余天数预警（≤7 天黄色、≤2 天/已过期红色）；
  - 新建/编辑配置时也支持手动选择日期覆盖（手动设置后不会被自动刷新冲掉，亦可一键清空恢复自动识别）。
- **一键快捷操作**：一键启动对应 Edge（支持双击卡片快速启动）、打开数据目录、生成 Windows 桌面 `.lnk` 快捷方式（兼容 OneDrive 桌面重定向）、复制完整启动命令。
- **可选代理参数**：每个配置预留独立代理字段，留空不生效；填写如 `http://127.0.0.1:7890`、`socks5://127.0.0.1:1080` 时自动转为 `--proxy-server=...`，填写以 `--` 开头的完整参数时直接透传。
- **运行状态监控与优雅关闭**：基于 Win32 `NtQueryInformationProcess` 精确匹配每个 `--user-data-dir` 的运行状态与窗口数；关闭时仅向对应 Edge 顶层窗口发送标准 `WM_CLOSE` 消息让浏览器正常保存数据退出，**绝不强杀进程**。
- **本地离线 2FA（TOTP）验证码生成器（DPAPI 加密 / 便携明文可选）**：
  - 支持标准 RFC 6238 TOTP（Base32 密钥与 `otpauth://totp/...` 链接），纯 Python 标准库离线算码，0 网络请求，绝不自动填表；
  - 支持在配置卡片上绑定 2FA 密钥（底部显示快捷 🔑 按钮，点击弹出 6 位实时验证码、30 秒倒计时条、最后 5 秒下一组预览及一键复制），也可随时从顶栏「2FA」打开**临时算码（不落盘）**；
  - **隔离 Edge 伴随式迷你 2FA 浮窗（启动自动浮现 · 关闭自动消失 · 多屏防越界）**：默认开启伴随模式（顶栏浮窗图标与「全局设置」可一键开关）：当你打开绑定了 2FA 密钥的隔离 Edge 时自动浮现并吸附在其右上角（随窗口拖动/缩放同步跟随），切到 EdgePod 主窗口、未绑 2FA 的配置或其他任何软件时自动隐藏，**关闭隔离 Edge 后自动销毁消失**；点验证码自动复制并回焦原 Edge 窗口（0 浏览器扩展、0 DOM 注入、兼容 `--app` 模式及多屏/高分屏 DPI 缩放）。如需在非 Edge 软件对照看码，也可从 2FA 弹窗手动「弹出锁定置顶浮窗」。
  - 密钥存储方式支持双模式自由切换：**本机 DPAPI 加密（默认推荐，磁盘不存明文）** 或 **便携明文（多设备拷走即用）**，既可在单配置上独立选择，也可在「全局设置」中一键批量转换现有密钥。
- **Codex 双模式一键登录联动、额度状态查询 & 桌面端优雅重启**：
  - **浏览器 OAuth（默认 · 全账号通用）+ 设备码（备选）**：点击任意配置卡片上的「登录 Codex」，默认通过官方 `codex app-server`（`account/login/start`）获取标准浏览器 OAuth 授权链接并直接用**该配置对应的隔离 Edge**打开（不弹窗干扰系统默认浏览器、无需输入设备码，兼容关闭了设备码的 Team / Business / Plus / Pro 全类型账号）；弹窗顶部亦可一键切换为「设备码登录」（`codex login --device-auth`）。全程共用同一套 `~/.codex` 工作环境、规则、Skills 与插件。
  - **图形化 Codex 状态主台 & 低风控查询策略**：
    - 顶部提供可折叠的图形化主台，通过双 SVG 环形仪表盘直观展示当前生效账号的 5 小时与 7 天周限额、重置倒计时、套餐徽标及 Codex 桌面端运行态与一键 `WM_CLOSE` 正常重启；
    - 通过官方 `codex app-server`（始终 `refreshToken: false`，不可用时优雅降级为 `codex login status`）查询当前生效账号额度，自动缓存快照到对应配置卡片并标出 **「⚡ 当前 Codex 生效」**，按本机时钟每 30 秒纯本地推算倒计时或「已过重置时间」（0 网络请求）；
    - 默认**关闭后台定时轮询**（仅在启动 / 完成登录或绑定 / 手动刷新时查询），内置 **30 秒手动防连点冷却**与异常自动停止轮询保护；设置中可选保守的 `15 / 30 / 60 分钟` 前台抖动定时（±15% 随机抖动，窗口最小化不触发）及 `≥ 15 分钟` 冷却的回焦补查。
  - **桌面端优雅重启**：自动探测本机 Codex 桌面端（`OpenAI.Codex`）运行状态，可一键通过 `WM_CLOSE` 正常关闭并重启 Codex 桌面端以加载新账号登录态（绝不强杀）。

## 隐私与防误删边界

- **纯本地运行**：配置仅保存在本地 `data/profiles.json`，不联网、不收集数据、不读取任何 Edge 内部文件。
- **默认仅删配置记录**：删除配置时默认不碰磁盘目录。
- **多层防误删校验**：如主动勾选「同时将本地数据目录移入 Windows 回收站」，程序会强制校验：
  - 目标目录严格位于受管数据根目录内（禁止磁盘根目录、系统目录、用户关键目录、Edge 默认目录及受管根目录自身）；
  - 不包含符号链接或 Windows 目录联接（Junction）；
  - 未与其他配置共享或嵌套；
  - 对应 Edge 当前未在运行；
  - 需手动输入完整配置名称二次确认，且执行时通过 `SHFileOperationW(FOF_ALLOWUNDO)` 移入回收站，可手动恢复。

## 快捷键

- `Ctrl+N`：新建配置
- `Ctrl+K` / `Ctrl+F`：聚焦搜索框
- `F5`：手动刷新运行状态
- `Esc`：关闭当前弹窗
- 双击配置卡片：快速启动对应 Edge

## 从源码运行与打包

需要 Python 3.11–3.13 与 [uv](https://docs.astral.sh/uv/)：

```powershell
# 1. 同步依赖（含 pywebview 与 pyinstaller）
uv sync --python 3.13 --group build

# 2. 运行 EdgePod
uv run python main.py

# 3. 运行测试
uv run python -m unittest discover -s tests -v

# 4. 构建绿色便携版文件夹、Release 压缩包与 SHA256SUMS.txt
uv run --group build python scripts/build_portable.py
```

构建产物输出至 `dist/`：
- `dist/EdgePod/` — 绿色便携文件夹
- `dist/EdgePod-v1.2.5-win64-portable.zip` — Release 分发压缩包
- `dist/SHA256SUMS.txt` — 压缩包 SHA-256 校验值

> 如需无依赖的经典 `tkinter` 界面，可运行 `python main.py --tk`。

## 项目结构

```text
EdgePod/
├── launcher_entry.py          # PyInstaller 独立 exe 入口
├── main.py / app.pyw          # 源码启动入口
├── pyproject.toml             # 项目与依赖配置（uv）
├── assets/
│   ├── app.ico                # EdgePod 主程序多分辨率图标
│   └── pod_edge.ico           # 隔离 Edge 窗口与快捷方式专属图标
├── scripts/
│   ├── make_icon.py           # 生成 assets/app.ico
│   └── build_portable.py      # 一键打包绿色版与 Release 压缩包
├── edgepod/
│   ├── models.py              # 数据模型、命名规范与输入校验
│   ├── storage.py             # 本地 JSON 原子读写与便携路径解析
│   ├── edge_args.py           # Edge 路径探测与参数/代理拼接
│   ├── safety.py              # 本地目录删除防误删安全校验
│   ├── win_process.py         # Win32 进程探测、优雅关闭与回收站删除
│   ├── shortcut.py            # 桌面路径解析与 .lnk 快捷方式生成
│   ├── codex_integration.py   # Codex CLI 双模式登录联动与桌面端优雅重启
│   ├── codex_quota.py         # Codex 官方额度查询与优雅降级
│   ├── totp.py                # 离线 RFC 6238 TOTP 2FA 算码与 DPAPI/明文存储
│   ├── web_api.py             # WebView2 前端与 Python 核心桥接层
│   ├── gui.py                 # 兼容保留的经典 tkinter 界面
│   └── web/                   # 现代 Windows 11 Fluent 前端（HTML/CSS/JS）
└── tests/                     # 单元、安全、Web API 与集成测试
```

## License

[MIT](LICENSE)
