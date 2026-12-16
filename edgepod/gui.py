"""Edge 多配置启动器 Windows 11 图形界面（纯标准库 tkinter/ttk）。"""

from __future__ import annotations

import ctypes
import os
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from typing import Callable

from . import __version__
from .edge_args import build_command_preview, find_edge_executable
from .models import (
    AppConfig,
    AppSettings,
    DEFAULT_PROFILES_ROOT,
    Profile,
    suggest_profile_dir,
    utc_now_iso,
    validate_profile_input,
)
from .safety import DeleteSafetyResult, format_bytes, validate_directory_for_deletion
from .shortcut import create_desktop_shortcut
from .storage import ConfigLoadError, ConfigStore
from .win_process import (
    ProfileRuntimeStatus,
    get_single_profile_status,
    graceful_close_profile,
    launch_edge_profile,
    move_directory_to_recycle_bin,
    open_directory,
    query_profiles_runtime_status,
)


# 色彩主题（Windows 11 轻量浅色风格）
COLOR_BG = "#F3F5F8"
COLOR_SURFACE = "#FFFFFF"
COLOR_BORDER = "#DCE1E8"
COLOR_TEXT = "#1B1F23"
COLOR_MUTED = "#57606A"
COLOR_ACCENT = "#0067C0"
COLOR_ACCENT_HOVER = "#005A9E"
COLOR_DANGER = "#C42B1C"
COLOR_DANGER_HOVER = "#A4262C"
COLOR_SUCCESS = "#107C10"
COLOR_WARN = "#9A6700"
COLOR_SELECT_BG = "#E5F1FB"
COLOR_BTN_BG = "#FFFFFF"
COLOR_BTN_HOVER = "#EDF2F7"

FONT_FAMILY = "Microsoft YaHei UI"
FONT_MONO = "Consolas"


def enable_high_dpi() -> None:
    """在 Windows 上启用高分屏 DPI 感知，避免 tkinter 模糊。"""
    if os.name != "nt":
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)  # Per-Monitor DPI Aware
        return
    except Exception:
        pass
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
        return
    except Exception:
        pass
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass


def configure_styles(root: tk.Tk) -> None:
    """配置现代化 ttk 样式。"""
    style = ttk.Style(root)
    if "clam" in style.theme_names():
        style.theme_use("clam")

    root.configure(bg=COLOR_BG)
    root.option_add("*Font", (FONT_FAMILY, 9))

    style.configure(".", background=COLOR_BG, foreground=COLOR_TEXT, font=(FONT_FAMILY, 9))
    style.configure("TFrame", background=COLOR_BG)
    style.configure("Card.TFrame", background=COLOR_SURFACE)
    style.configure("TLabel", background=COLOR_BG, foreground=COLOR_TEXT, font=(FONT_FAMILY, 9))
    style.configure("Card.TLabel", background=COLOR_SURFACE, foreground=COLOR_TEXT, font=(FONT_FAMILY, 9))
    style.configure("Muted.TLabel", background=COLOR_BG, foreground=COLOR_MUTED, font=(FONT_FAMILY, 9))
    style.configure("CardMuted.TLabel", background=COLOR_SURFACE, foreground=COLOR_MUTED, font=(FONT_FAMILY, 8))
    style.configure("Title.TLabel", background=COLOR_BG, foreground=COLOR_TEXT, font=(FONT_FAMILY, 13, "bold"))
    style.configure("Section.TLabel", background=COLOR_SURFACE, foreground=COLOR_TEXT, font=(FONT_FAMILY, 10, "bold"))
    style.configure("Warn.TLabel", background=COLOR_SURFACE, foreground=COLOR_WARN, font=(FONT_FAMILY, 9))
    style.configure("Danger.TLabel", background=COLOR_SURFACE, foreground=COLOR_DANGER, font=(FONT_FAMILY, 9))
    style.configure("Success.TLabel", background=COLOR_BG, foreground=COLOR_SUCCESS, font=(FONT_FAMILY, 9))

    style.configure(
        "TButton",
        background=COLOR_BTN_BG,
        foreground=COLOR_TEXT,
        bordercolor=COLOR_BORDER,
        lightcolor=COLOR_BTN_BG,
        darkcolor=COLOR_BTN_BG,
        relief="solid",
        borderwidth=1,
        padding=(12, 6),
        font=(FONT_FAMILY, 9),
    )
    style.map(
        "TButton",
        background=[("active", COLOR_BTN_HOVER), ("disabled", "#ECEFF3")],
        foreground=[("disabled", "#9AA3AD")],
    )

    style.configure(
        "Primary.TButton",
        background=COLOR_ACCENT,
        foreground="#FFFFFF",
        bordercolor=COLOR_ACCENT,
        lightcolor=COLOR_ACCENT,
        darkcolor=COLOR_ACCENT,
        relief="solid",
        borderwidth=1,
        padding=(14, 6),
        font=(FONT_FAMILY, 9, "bold"),
    )
    style.map(
        "Primary.TButton",
        background=[("active", COLOR_ACCENT_HOVER), ("disabled", "#9BC2E6")],
        foreground=[("disabled", "#FFFFFF")],
    )

    style.configure(
        "Danger.TButton",
        background=COLOR_DANGER,
        foreground="#FFFFFF",
        bordercolor=COLOR_DANGER,
        lightcolor=COLOR_DANGER,
        darkcolor=COLOR_DANGER,
        relief="solid",
        borderwidth=1,
        padding=(12, 6),
        font=(FONT_FAMILY, 9, "bold"),
    )
    style.map(
        "Danger.TButton",
        background=[("active", COLOR_DANGER_HOVER), ("disabled", "#E5ABA5")],
        foreground=[("disabled", "#FFFFFF")],
    )

    style.configure(
        "TEntry",
        fieldbackground="#FFFFFF",
        foreground=COLOR_TEXT,
        bordercolor=COLOR_BORDER,
        lightcolor=COLOR_BORDER,
        darkcolor=COLOR_BORDER,
        padding=(6, 5),
    )
    style.configure("TCheckbutton", background=COLOR_SURFACE, foreground=COLOR_TEXT, font=(FONT_FAMILY, 9))

    style.configure(
        "Treeview",
        background=COLOR_SURFACE,
        fieldbackground=COLOR_SURFACE,
        foreground=COLOR_TEXT,
        bordercolor=COLOR_BORDER,
        relief="flat",
        rowheight=32,
        font=(FONT_FAMILY, 9),
    )
    style.configure(
        "Treeview.Heading",
        background="#EEF2F6",
        foreground=COLOR_TEXT,
        bordercolor=COLOR_BORDER,
        relief="flat",
        padding=(8, 6),
        font=(FONT_FAMILY, 9, "bold"),
    )
    style.map(
        "Treeview",
        background=[("selected", COLOR_SELECT_BG)],
        foreground=[("selected", COLOR_TEXT)],
    )


def center_window(win: tk.Toplevel | tk.Tk, parent: tk.Misc | None = None) -> None:
    """将窗口居中显示在父窗口或屏幕中央。"""
    win.update_idletasks()
    w = win.winfo_reqwidth()
    h = win.winfo_reqheight()
    if parent is not None and parent.winfo_ismapped():
        px = parent.winfo_rootx()
        py = parent.winfo_rooty()
        pw = parent.winfo_width()
        ph = parent.winfo_height()
        x = max(20, px + (pw - w) // 2)
        y = max(20, py + (ph - h) // 2)
    else:
        sw = win.winfo_screenwidth()
        sh = win.winfo_screenheight()
        x = max(20, (sw - w) // 2)
        y = max(20, (sh - h) // 2)
    win.geometry(f"+{x}+{y}")


class ProfileDialog(tk.Toplevel):
    """新建 / 编辑配置对话框。"""

    def __init__(
        self,
        parent: tk.Tk,
        *,
        settings: AppSettings,
        existing_profiles: list[Profile],
        edge_exe: str | None,
        editing: Profile | None = None,
    ) -> None:
        super().__init__(parent)
        self.transient(parent)
        self.grab_set()
        self.configure(bg=COLOR_SURFACE)
        self.resizable(True, False)

        self.settings = settings
        self.existing_profiles = existing_profiles
        self.edge_exe = edge_exe
        self.editing = editing
        self.result: Profile | None = None

        self._dir_manually_edited = editing is not None
        self._dir_unlocked = editing is None

        self.title("编辑配置" if editing else "新建 Edge 配置")
        self.minsize(640, 490)

        self.name_var = tk.StringVar(value=editing.name if editing else "")
        self.dir_var = tk.StringVar(
            value=editing.data_dir
            if editing
            else suggest_profile_dir(
                "",
                settings.profiles_root,
                {p.data_dir for p in existing_profiles},
            )
        )
        self.url_var = tk.StringVar(value=editing.startup_url if editing else "")
        self.app_mode_var = tk.BooleanVar(value=editing.app_mode if editing else False)
        self.proxy_var = tk.StringVar(value=editing.proxy if editing else "")
        self.notes_var = tk.StringVar(value=editing.notes if editing else "")

        self._build_ui()
        self._bind_traces()
        self._update_preview()
        center_window(self, parent)
        self.name_entry.focus_set()

    def _build_ui(self) -> None:
        container = ttk.Frame(self, style="Card.TFrame", padding=18)
        container.pack(fill="both", expand=True)
        container.columnconfigure(1, weight=1)

        row = 0
        ttk.Label(container, text="配置名称 *", style="Card.TLabel").grid(
            row=row, column=0, sticky="w", pady=(0, 8), padx=(0, 12)
        )
        self.name_entry = ttk.Entry(container, textvariable=self.name_var)
        self.name_entry.grid(row=row, column=1, columnspan=2, sticky="ew", pady=(0, 8))

        row += 1
        ttk.Label(container, text="数据目录 *", style="Card.TLabel").grid(
            row=row, column=0, sticky="w", pady=(4, 2), padx=(0, 12)
        )
        dir_row = ttk.Frame(container, style="Card.TFrame")
        dir_row.grid(row=row, column=1, columnspan=2, sticky="ew", pady=(4, 2))
        dir_row.columnconfigure(0, weight=1)

        self.dir_entry = ttk.Entry(dir_row, textvariable=self.dir_var)
        self.dir_entry.grid(row=0, column=0, sticky="ew")
        self.browse_btn = ttk.Button(dir_row, text="浏览...", command=self._browse_dir)
        self.browse_btn.grid(row=0, column=1, padx=(6, 0))

        if self.editing is not None:
            self.unlock_btn = ttk.Button(
                dir_row, text="更改目录", command=self._unlock_dir_edit
            )
            self.unlock_btn.grid(row=0, column=2, padx=(6, 0))
            self.dir_entry.configure(state="readonly")
            self.browse_btn.configure(state="disabled")

        row += 1
        dir_hint = (
            f"默认创建在 {self.settings.profiles_root} 下，随名称自动生成独立子目录。"
            if self.editing is None
            else "已锁定以防误改路径导致找不到原登录态；如需更改路径请点「更改目录」（不会自动迁移原文件）。"
        )
        ttk.Label(container, text=dir_hint, style="CardMuted.TLabel").grid(
            row=row, column=1, columnspan=2, sticky="w", pady=(0, 10)
        )

        row += 1
        ttk.Label(container, text="默认启动网址", style="Card.TLabel").grid(
            row=row, column=0, sticky="w", pady=(4, 2), padx=(0, 12)
        )
        ttk.Entry(container, textvariable=self.url_var).grid(
            row=row, column=1, columnspan=2, sticky="ew", pady=(4, 2)
        )

        row += 1
        ttk.Label(
            container,
            text="例如 https://chatgpt.com、https://claude.ai；留空则打开 Edge 默认页。",
            style="CardMuted.TLabel",
        ).grid(row=row, column=1, columnspan=2, sticky="w", pady=(0, 8))

        row += 1
        ttk.Checkbutton(
            container,
            text="启用 --app 应用模式（独立精简窗口，无地址栏/标签栏，需填写默认启动网址）",
            variable=self.app_mode_var,
        ).grid(row=row, column=1, columnspan=2, sticky="w", pady=(0, 10))

        row += 1
        ttk.Label(container, text="代理参数（可选）", style="Card.TLabel").grid(
            row=row, column=0, sticky="w", pady=(4, 2), padx=(0, 12)
        )
        ttk.Entry(container, textvariable=self.proxy_var).grid(
            row=row, column=1, columnspan=2, sticky="ew", pady=(4, 2)
        )

        row += 1
        ttk.Label(
            container,
            text="留空不生效；后续可填 http://127.0.0.1:7890、socks5://127.0.0.1:1080 或完整 --proxy-server=... 参数。",
            style="CardMuted.TLabel",
        ).grid(row=row, column=1, columnspan=2, sticky="w", pady=(0, 10))

        row += 1
        ttk.Label(container, text="备注", style="Card.TLabel").grid(
            row=row, column=0, sticky="w", pady=(4, 8), padx=(0, 12)
        )
        ttk.Entry(container, textvariable=self.notes_var).grid(
            row=row, column=1, columnspan=2, sticky="ew", pady=(4, 8)
        )

        row += 1
        ttk.Label(container, text="启动命令预览", style="Card.TLabel").grid(
            row=row, column=0, sticky="nw", pady=(6, 4), padx=(0, 12)
        )
        self.preview_text = tk.Text(
            container,
            height=3,
            wrap="char",
            font=(FONT_MONO, 8),
            bg="#F6F8FA",
            fg=COLOR_TEXT,
            relief="solid",
            borderwidth=1,
            highlightthickness=0,
            padx=8,
            pady=6,
        )
        self.preview_text.grid(row=row, column=1, columnspan=2, sticky="ew", pady=(6, 12))
        self.preview_text.configure(state="disabled")

        row += 1
        btn_bar = ttk.Frame(container, style="Card.TFrame")
        btn_bar.grid(row=row, column=0, columnspan=3, sticky="e", pady=(6, 0))
        ttk.Button(btn_bar, text="取消", command=self.destroy).pack(side="right", padx=(8, 0))
        ttk.Button(btn_bar, text="保存配置", style="Primary.TButton", command=self._on_save).pack(
            side="right"
        )

        self.bind("<Escape>", lambda _e: self.destroy())
        self.bind("<Return>", lambda _e: self._on_save())

    def _bind_traces(self) -> None:
        self.name_var.trace_add("write", self._on_name_changed)
        self.dir_var.trace_add("write", lambda *_: self._update_preview())
        self.url_var.trace_add("write", lambda *_: self._update_preview())
        self.app_mode_var.trace_add("write", lambda *_: self._update_preview())
        self.proxy_var.trace_add("write", lambda *_: self._update_preview())
        self.dir_entry.bind("<KeyRelease>", self._mark_dir_manual)

    def _mark_dir_manual(self, _event: tk.Event) -> None:
        if self._dir_unlocked:
            self._dir_manually_edited = True

    def _on_name_changed(self, *_: object) -> None:
        if self.editing is None and not self._dir_manually_edited:
            existing_dirs = {p.data_dir for p in self.existing_profiles}
            suggested = suggest_profile_dir(
                self.name_var.get(),
                self.settings.profiles_root,
                existing_dirs,
            )
            self.dir_var.set(suggested)
        self._update_preview()

    def _unlock_dir_edit(self) -> None:
        self._dir_unlocked = True
        self._dir_manually_edited = True
        self.dir_entry.configure(state="normal")
        self.browse_btn.configure(state="normal")
        if hasattr(self, "unlock_btn"):
            self.unlock_btn.configure(state="disabled")

    def _browse_dir(self) -> None:
        initial = self.dir_var.get().strip() or self.settings.profiles_root
        if not os.path.isdir(initial):
            initial = self.settings.profiles_root if os.path.isdir(self.settings.profiles_root) else ""
        chosen = filedialog.askdirectory(parent=self, title="选择 Edge 数据目录", initialdir=initial)
        if chosen:
            self._dir_manually_edited = True
            self.dir_var.set(os.path.normpath(chosen))

    def _update_preview(self) -> None:
        temp = Profile(
            name=self.name_var.get().strip() or "未命名",
            data_dir=self.dir_var.get().strip() or self.settings.profiles_root,
            notes=self.notes_var.get().strip(),
            startup_url=self.url_var.get().strip(),
            app_mode=bool(self.app_mode_var.get()),
            proxy=self.proxy_var.get().strip(),
        )
        preview = build_command_preview(temp, self.edge_exe)
        self.preview_text.configure(state="normal")
        self.preview_text.delete("1.0", "end")
        self.preview_text.insert("1.0", preview)
        self.preview_text.configure(state="disabled")

    def _on_save(self) -> None:
        name = self.name_var.get().strip()
        data_dir = os.path.normpath(self.dir_var.get().strip()) if self.dir_var.get().strip() else ""
        startup_url = self.url_var.get().strip()
        app_mode = bool(self.app_mode_var.get())
        proxy = self.proxy_var.get().strip()
        notes = self.notes_var.get().strip()

        errors = validate_profile_input(
            name=name,
            data_dir=data_dir,
            startup_url=startup_url,
            app_mode=app_mode,
            proxy=proxy,
            existing_profiles=self.existing_profiles,
            editing_id=self.editing.id if self.editing else None,
        )
        if errors:
            messagebox.showwarning("配置校验未通过", "\n".join(errors), parent=self)
            return

        now = utc_now_iso()
        if self.editing is not None:
            self.result = Profile(
                id=self.editing.id,
                name=name,
                data_dir=data_dir,
                notes=notes,
                startup_url=startup_url,
                app_mode=app_mode,
                proxy=proxy,
                created_at=self.editing.created_at,
                updated_at=now,
            )
        else:
            self.result = Profile(
                name=name,
                data_dir=data_dir,
                notes=notes,
                startup_url=startup_url,
                app_mode=app_mode,
                proxy=proxy,
                created_at=now,
                updated_at=now,
            )
        self.destroy()


class DeleteProfileDialog(tk.Toplevel):
    """安全删除配置对话框：默认仅删配置记录；删本地目录需通过安全校验并输入名称确认。"""

    def __init__(
        self,
        parent: tk.Tk,
        *,
        profile: Profile,
        safety: DeleteSafetyResult,
    ) -> None:
        super().__init__(parent)
        self.transient(parent)
        self.grab_set()
        self.configure(bg=COLOR_SURFACE)
        self.resizable(False, False)

        self.profile = profile
        self.safety = safety
        self.confirmed = False
        self.delete_directory = False

        self.title("删除配置")
        self.delete_dir_var = tk.BooleanVar(value=False)
        self.confirm_name_var = tk.StringVar(value="")

        self._build_ui()
        center_window(self, parent)

    def _build_ui(self) -> None:
        box = ttk.Frame(self, style="Card.TFrame", padding=18)
        box.pack(fill="both", expand=True)

        ttk.Label(
            box,
            text=f"确定要删除配置「{self.profile.name}」吗？",
            style="Section.TLabel",
        ).pack(anchor="w")

        ttk.Label(
            box,
            text="默认仅删除本启动器中的配置记录，不会动磁盘上的浏览器数据。",
            style="CardMuted.TLabel",
        ).pack(anchor="w", pady=(4, 12))

        path_frame = tk.Frame(box, bg="#F6F8FA", highlightbackground=COLOR_BORDER, highlightthickness=1)
        path_frame.pack(fill="x", pady=(0, 12))
        tk.Label(
            path_frame,
            text=f"关联目录：{self.safety.normalized_target or self.profile.data_dir}",
            bg="#F6F8FA",
            fg=COLOR_TEXT,
            font=(FONT_MONO, 8),
            justify="left",
            wraplength=500,
            padx=10,
            pady=8,
        ).pack(anchor="w")

        chk = ttk.Checkbutton(
            box,
            text="同时将本地数据目录移入 Windows 回收站（可选，默认不勾选）",
            variable=self.delete_dir_var,
            command=self._on_toggle_delete_dir,
        )
        chk.pack(anchor="w")

        if not self.safety.allowed:
            chk.configure(state="disabled")
            style_name = "CardMuted.TLabel" if not self.safety.exists else "Warn.TLabel"
            ttk.Label(
                box,
                text=f"安全提示：{self.safety.reason}",
                style=style_name,
                wraplength=500,
            ).pack(anchor="w", pady=(6, 4))
        else:
            count_text = (
                f"超过 {self.safety.file_count} 个文件"
                if self.safety.truncated_scan
                else f"约 {self.safety.file_count} 个文件"
            )
            size_text = format_bytes(self.safety.total_bytes)
            if self.safety.truncated_scan:
                size_text += "+"
            ttk.Label(
                box,
                text=f"目录检查通过（{count_text}，大小 {size_text}）。勾选后将移入回收站，可手动恢复。",
                style="CardMuted.TLabel",
                wraplength=500,
            ).pack(anchor="w", pady=(4, 4))

        self.confirm_frame = ttk.Frame(box, style="Card.TFrame")
        ttk.Label(
            self.confirm_frame,
            text=f"防误删二次确认：请输入配置名称「{self.profile.name}」以启用删除：",
            style="Danger.TLabel",
            wraplength=500,
        ).pack(anchor="w", pady=(8, 4))
        self.confirm_entry = ttk.Entry(self.confirm_frame, textvariable=self.confirm_name_var)
        self.confirm_entry.pack(fill="x")
        self.confirm_name_var.trace_add("write", lambda *_: self._refresh_confirm_btn())

        btn_bar = ttk.Frame(box, style="Card.TFrame")
        btn_bar.pack(fill="x", pady=(16, 0))
        ttk.Button(btn_bar, text="取消", command=self.destroy).pack(side="right", padx=(8, 0))
        self.confirm_btn = ttk.Button(
            btn_bar,
            text="仅删除配置记录",
            style="Danger.TButton",
            command=self._on_confirm,
        )
        self.confirm_btn.pack(side="right")

        self.bind("<Escape>", lambda _e: self.destroy())

    def _on_toggle_delete_dir(self) -> None:
        if self.delete_dir_var.get():
            self.confirm_frame.pack(fill="x", pady=(4, 0))
            self.confirm_btn.configure(text="删除配置并移入回收站")
            self.confirm_entry.focus_set()
        else:
            self.confirm_frame.pack_forget()
            self.confirm_name_var.set("")
            self.confirm_btn.configure(text="仅删除配置记录")
        self._refresh_confirm_btn()
        self.update_idletasks()

    def _refresh_confirm_btn(self) -> None:
        if not self.delete_dir_var.get():
            self.confirm_btn.configure(state="normal")
            return
        matched = self.confirm_name_var.get().strip() == self.profile.name
        self.confirm_btn.configure(state="normal" if matched else "disabled")

    def _on_confirm(self) -> None:
        if self.delete_dir_var.get():
            if not self.safety.allowed:
                return
            if self.confirm_name_var.get().strip() != self.profile.name:
                return
            self.delete_directory = True
        else:
            self.delete_directory = False
        self.confirmed = True
        self.destroy()


class SettingsDialog(tk.Toplevel):
    """全局设置对话框。"""

    def __init__(
        self,
        parent: tk.Tk,
        *,
        settings: AppSettings,
        config_path: str,
        detected_edge: str | None,
    ) -> None:
        super().__init__(parent)
        self.transient(parent)
        self.grab_set()
        self.configure(bg=COLOR_SURFACE)
        self.resizable(True, False)
        self.minsize(600, 320)

        self.title("全局设置")
        self.config_path = config_path
        self.detected_edge = detected_edge
        self.result: AppSettings | None = None

        self.root_var = tk.StringVar(value=settings.profiles_root)
        self.edge_var = tk.StringVar(value=settings.edge_exe)
        self.refresh_var = tk.StringVar(value=str(settings.auto_refresh_seconds))

        self._build_ui()
        center_window(self, parent)

    def _build_ui(self) -> None:
        frame = ttk.Frame(self, style="Card.TFrame", padding=18)
        frame.pack(fill="both", expand=True)
        frame.columnconfigure(1, weight=1)

        row = 0
        ttk.Label(frame, text="默认数据根目录", style="Card.TLabel").grid(
            row=row, column=0, sticky="w", padx=(0, 12), pady=(0, 2)
        )
        ttk.Entry(frame, textvariable=self.root_var).grid(row=row, column=1, sticky="ew", pady=(0, 2))
        ttk.Button(frame, text="浏览...", command=self._browse_root).grid(
            row=row, column=2, padx=(6, 0), pady=(0, 2)
        )

        row += 1
        ttk.Label(
            frame,
            text=f"新建配置默认放在该目录下（默认 {DEFAULT_PROFILES_ROOT}）；修改不会影响已有配置的路径。",
            style="CardMuted.TLabel",
        ).grid(row=row, column=1, columnspan=2, sticky="w", pady=(0, 10))

        row += 1
        ttk.Label(frame, text="Edge 路径（可选）", style="Card.TLabel").grid(
            row=row, column=0, sticky="w", padx=(0, 12), pady=(4, 2)
        )
        ttk.Entry(frame, textvariable=self.edge_var).grid(row=row, column=1, sticky="ew", pady=(4, 2))
        ttk.Button(frame, text="浏览...", command=self._browse_edge).grid(
            row=row, column=2, padx=(6, 0), pady=(4, 2)
        )

        row += 1
        detected_text = (
            f"留空自动探测。当前探测结果：{self.detected_edge}"
            if self.detected_edge
            else "留空自动探测。当前未自动探测到 msedge.exe，请手动指定。"
        )
        ttk.Label(frame, text=detected_text, style="CardMuted.TLabel", wraplength=440).grid(
            row=row, column=1, columnspan=2, sticky="w", pady=(0, 10)
        )

        row += 1
        ttk.Label(frame, text="状态刷新间隔（秒）", style="Card.TLabel").grid(
            row=row, column=0, sticky="w", padx=(0, 12), pady=(4, 2)
        )
        ttk.Entry(frame, textvariable=self.refresh_var, width=10).grid(
            row=row, column=1, sticky="w", pady=(4, 2)
        )

        row += 1
        ttk.Label(
            frame,
            text="默认 3 秒自动检测 Edge 运行状态；设为 0 表示仅手动刷新。",
            style="CardMuted.TLabel",
        ).grid(row=row, column=1, columnspan=2, sticky="w", pady=(0, 12))

        row += 1
        ttk.Label(frame, text="本地配置文件", style="Card.TLabel").grid(
            row=row, column=0, sticky="w", padx=(0, 12), pady=(4, 6)
        )
        ttk.Label(frame, text=self.config_path, style="CardMuted.TLabel").grid(
            row=row, column=1, sticky="w", pady=(4, 6)
        )
        ttk.Button(frame, text="打开目录", command=self._open_config_dir).grid(
            row=row, column=2, padx=(6, 0), pady=(4, 6)
        )

        row += 1
        btn_bar = ttk.Frame(frame, style="Card.TFrame")
        btn_bar.grid(row=row, column=0, columnspan=3, sticky="e", pady=(14, 0))
        ttk.Button(btn_bar, text="取消", command=self.destroy).pack(side="right", padx=(8, 0))
        ttk.Button(btn_bar, text="保存设置", style="Primary.TButton", command=self._on_save).pack(
            side="right"
        )

        self.bind("<Escape>", lambda _e: self.destroy())

    def _browse_root(self) -> None:
        current = self.root_var.get().strip()
        initial = current if os.path.isdir(current) else ""
        chosen = filedialog.askdirectory(parent=self, title="选择默认数据根目录", initialdir=initial)
        if chosen:
            self.root_var.set(os.path.normpath(chosen))

    def _browse_edge(self) -> None:
        chosen = filedialog.askopenfilename(
            parent=self,
            title="选择 msedge.exe",
            filetypes=[("Microsoft Edge", "msedge.exe"), ("可执行文件", "*.exe")],
        )
        if chosen:
            self.edge_var.set(os.path.normpath(chosen))

    def _open_config_dir(self) -> None:
        try:
            open_directory(os.path.dirname(self.config_path), create_if_missing=True)
        except Exception as exc:
            messagebox.showerror("打开目录失败", str(exc), parent=self)

    def _on_save(self) -> None:
        root = self.root_var.get().strip()
        if not root or not os.path.isabs(root):
            messagebox.showwarning("参数无效", "默认数据根目录必须是有效的绝对路径。", parent=self)
            return
        edge_exe = self.edge_var.get().strip()
        if edge_exe and not os.path.isfile(edge_exe):
            messagebox.showwarning("路径无效", f"找不到指定的 Edge 文件：\n{edge_exe}", parent=self)
            return
        try:
            refresh = int(self.refresh_var.get().strip())
            if refresh < 0 or refresh > 60:
                raise ValueError
        except ValueError:
            messagebox.showwarning("参数无效", "刷新间隔必须是 0 到 60 之间的整数。", parent=self)
            return

        self.result = AppSettings(
            profiles_root=os.path.normpath(root),
            edge_exe=os.path.normpath(edge_exe) if edge_exe else "",
            auto_refresh_seconds=refresh,
        )
        self.destroy()


class EdgeLauncherApp:
    """主窗口控制器。"""

    def __init__(self, root: tk.Tk, store: ConfigStore | None = None) -> None:
        self.root = root
        self.store = store or ConfigStore()
        self.config: AppConfig = AppConfig()
        self.runtime_statuses: dict[str, ProfileRuntimeStatus] = {}
        self._refresh_in_flight = False
        self._refresh_after_id: str | None = None
        self._closing = False

        self.search_var = tk.StringVar(value="")
        self.summary_var = tk.StringVar(value="共 0 个配置")
        self.root_info_var = tk.StringVar(value="")
        self.status_bar_var = tk.StringVar(value="就绪")
        self.detail_dir_var = tk.StringVar(value="未选择配置")
        self.detail_cmd_var = tk.StringVar(value="")

        self.root.title(f"EdgePod v{__version__}")
        self.root.geometry("1040x650")
        self.root.minsize(880, 540)

        configure_styles(self.root)
        self._load_config()
        self._build_ui()
        self._bind_events()
        self._refresh_header_info()
        self._rebuild_tree()
        self.request_status_refresh()
        self._schedule_auto_refresh()
        center_window(self.root)

    def _load_config(self) -> None:
        try:
            self.config = self.store.load()
        except ConfigLoadError as exc:
            msg = str(exc)
            if exc.backup_path:
                msg += f"\n\n原损坏文件已备份至：\n{exc.backup_path}\n\n将使用空配置启动。"
            messagebox.showerror("配置文件损坏", msg, parent=self.root)
            self.config = AppConfig()

    def _save_config(self) -> bool:
        try:
            self.store.save(self.config)
            return True
        except Exception as exc:
            messagebox.showerror("保存配置失败", str(exc), parent=self.root)
            return False

    def _current_edge_exe(self) -> str | None:
        return find_edge_executable(self.config.settings.edge_exe)

    def _build_ui(self) -> None:
        outer = ttk.Frame(self.root, padding=(16, 14, 16, 12))
        outer.pack(fill="both", expand=True)

        # 顶部标题与全局操作栏
        header = ttk.Frame(outer)
        header.pack(fill="x", pady=(0, 10))

        title_col = ttk.Frame(header)
        title_col.pack(side="left", fill="x", expand=True)
        ttk.Label(title_col, text="EdgePod", style="Title.TLabel").pack(anchor="w")
        ttk.Label(title_col, textvariable=self.root_info_var, style="Muted.TLabel").pack(anchor="w", pady=(2, 0))

        top_btns = ttk.Frame(header)
        top_btns.pack(side="right", anchor="center")
        ttk.Button(top_btns, text="+ 新建配置", style="Primary.TButton", command=self.on_add).pack(
            side="left", padx=(0, 8)
        )
        ttk.Button(top_btns, text="刷新状态", command=lambda: self.request_status_refresh(manual=True)).pack(
            side="left", padx=(0, 8)
        )
        ttk.Button(top_btns, text="全局设置", command=self.on_settings).pack(side="left")

        # 搜索与汇总栏
        filter_bar = ttk.Frame(outer)
        filter_bar.pack(fill="x", pady=(0, 8))
        ttk.Label(filter_bar, text="筛选：", style="Muted.TLabel").pack(side="left")
        self.search_entry = ttk.Entry(filter_bar, textvariable=self.search_var, width=34)
        self.search_entry.pack(side="left", padx=(4, 6))
        ttk.Button(filter_bar, text="清空", command=lambda: self.search_var.set("")).pack(side="left")
        ttk.Label(filter_bar, textvariable=self.summary_var, style="Muted.TLabel").pack(side="right")

        # 配置列表卡片
        table_card = tk.Frame(outer, bg=COLOR_SURFACE, highlightbackground=COLOR_BORDER, highlightthickness=1)
        table_card.pack(fill="both", expand=True)

        columns = ("status", "name", "mode", "url", "proxy", "notes")
        self.tree = ttk.Treeview(
            table_card,
            columns=columns,
            show="headings",
            selectmode="browse",
        )
        self.tree.heading("status", text="运行状态")
        self.tree.heading("name", text="配置名称")
        self.tree.heading("mode", text="启动模式")
        self.tree.heading("url", text="默认启动网址")
        self.tree.heading("proxy", text="代理参数")
        self.tree.heading("notes", text="备注")

        self.tree.column("status", width=128, minwidth=105, stretch=False)
        self.tree.column("name", width=175, minwidth=120, stretch=False)
        self.tree.column("mode", width=92, minwidth=82, stretch=False, anchor="center")
        self.tree.column("url", width=230, minwidth=140, stretch=True)
        self.tree.column("proxy", width=165, minwidth=110, stretch=False)
        self.tree.column("notes", width=190, minwidth=110, stretch=True)

        self.tree.tag_configure("running", foreground=COLOR_SUCCESS)
        self.tree.tag_configure("background", foreground=COLOR_WARN)
        self.tree.tag_configure("stopped", foreground=COLOR_TEXT)

        vsb = ttk.Scrollbar(table_card, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")

        # 选中项操作栏
        action_bar = ttk.Frame(outer)
        action_bar.pack(fill="x", pady=(10, 8))

        self.btn_launch = ttk.Button(
            action_bar, text="启动 Edge", style="Primary.TButton", command=self.on_launch
        )
        self.btn_launch.pack(side="left", padx=(0, 8))

        self.btn_close = ttk.Button(action_bar, text="正常关闭", command=self.on_graceful_close)
        self.btn_close.pack(side="left", padx=(0, 8))

        self.btn_open_dir = ttk.Button(action_bar, text="打开数据目录", command=self.on_open_dir)
        self.btn_open_dir.pack(side="left", padx=(0, 8))

        self.btn_shortcut = ttk.Button(action_bar, text="生成桌面快捷方式", command=self.on_create_shortcut)
        self.btn_shortcut.pack(side="left", padx=(0, 8))

        self.btn_edit = ttk.Button(action_bar, text="编辑", command=self.on_edit)
        self.btn_edit.pack(side="right")

        self.btn_delete = ttk.Button(action_bar, text="删除", command=self.on_delete)
        self.btn_delete.pack(side="right", padx=(0, 8))

        # 选中项详情预览卡片
        detail_card = tk.Frame(
            outer,
            bg=COLOR_SURFACE,
            highlightbackground=COLOR_BORDER,
            highlightthickness=1,
            padx=12,
            pady=8,
        )
        detail_card.pack(fill="x", pady=(0, 8))
        detail_card.columnconfigure(1, weight=1)

        tk.Label(detail_card, text="数据目录：", bg=COLOR_SURFACE, fg=COLOR_MUTED).grid(
            row=0, column=0, sticky="w"
        )
        tk.Label(
            detail_card,
            textvariable=self.detail_dir_var,
            bg=COLOR_SURFACE,
            fg=COLOR_TEXT,
            font=(FONT_MONO, 8),
            anchor="w",
        ).grid(row=0, column=1, sticky="ew")

        tk.Label(detail_card, text="启动命令：", bg=COLOR_SURFACE, fg=COLOR_MUTED).grid(
            row=1, column=0, sticky="w", pady=(4, 0)
        )
        tk.Label(
            detail_card,
            textvariable=self.detail_cmd_var,
            bg=COLOR_SURFACE,
            fg=COLOR_MUTED,
            font=(FONT_MONO, 8),
            anchor="w",
        ).grid(row=1, column=1, sticky="ew", pady=(4, 0))

        self.btn_copy_cmd = ttk.Button(detail_card, text="复制命令", command=self.on_copy_command)
        self.btn_copy_cmd.grid(row=0, column=2, rowspan=2, padx=(10, 0))

        # 底部状态栏
        status_bar = ttk.Frame(outer)
        status_bar.pack(fill="x")
        ttk.Label(status_bar, textvariable=self.status_bar_var, style="Muted.TLabel").pack(side="left")
        ttk.Label(
            status_bar,
            text="双击配置快速启动 · 右键更多操作",
            style="Muted.TLabel",
        ).pack(side="right")

        # 右键菜单
        self.context_menu = tk.Menu(self.root, tearoff=0)
        self.context_menu.add_command(label="启动 Edge", command=self.on_launch)
        self.context_menu.add_command(label="正常关闭窗口", command=self.on_graceful_close)
        self.context_menu.add_separator()
        self.context_menu.add_command(label="打开数据目录", command=self.on_open_dir)
        self.context_menu.add_command(label="生成桌面快捷方式", command=self.on_create_shortcut)
        self.context_menu.add_command(label="复制启动命令", command=self.on_copy_command)
        self.context_menu.add_separator()
        self.context_menu.add_command(label="编辑配置", command=self.on_edit)
        self.context_menu.add_command(label="复制一份配置", command=self.on_duplicate)
        self.context_menu.add_command(label="删除配置...", command=self.on_delete)

    def _bind_events(self) -> None:
        self.search_var.trace_add("write", lambda *_: self._rebuild_tree())
        self.tree.bind("<<TreeviewSelect>>", lambda _e: self._update_selection_state())
        self.tree.bind("<Double-1>", lambda _e: self.on_launch())
        self.tree.bind("<Button-3>", self._on_right_click)
        self.root.bind("<Control-n>", lambda _e: self.on_add())
        self.root.bind("<F5>", lambda _e: self.request_status_refresh(manual=True))
        self.tree.bind("<Return>", lambda _e: self.on_launch())
        self.tree.bind("<Delete>", lambda _e: self.on_delete())
        self.root.protocol("WM_DELETE_WINDOW", self._on_window_close)

    def _on_window_close(self) -> None:
        self._closing = True
        if self._refresh_after_id is not None:
            try:
                self.root.after_cancel(self._refresh_after_id)
            except tk.TclError:
                pass
        self.root.destroy()

    def _on_right_click(self, event: tk.Event) -> None:
        row_id = self.tree.identify_row(event.y)
        if row_id:
            self.tree.selection_set(row_id)
            self._update_selection_state()
            try:
                self.context_menu.tk_popup(event.x_root, event.y_root)
            finally:
                self.context_menu.grab_release()

    def _set_status(self, message: str) -> None:
        self.status_bar_var.set(message)

    def _refresh_header_info(self) -> None:
        edge_exe = self._current_edge_exe()
        edge_text = "Edge 已就绪" if edge_exe else "⚠ 未检测到 Edge，请在全局设置中指定路径"
        self.root_info_var.set(f"默认目录：{self.config.settings.profiles_root}    |    {edge_text}")

    def _selected_profile(self) -> Profile | None:
        selected = self.tree.selection()
        if not selected:
            return None
        pid = selected[0]
        for prof in self.config.profiles:
            if prof.id == pid:
                return prof
        return None

    def _filtered_profiles(self) -> list[Profile]:
        keyword = self.search_var.get().strip().casefold()
        if not keyword:
            return list(self.config.profiles)
        matched: list[Profile] = []
        for prof in self.config.profiles:
            haystack = "\n".join(
                [prof.name, prof.notes, prof.startup_url, prof.proxy, prof.data_dir]
            ).casefold()
            if keyword in haystack:
                matched.append(prof)
        return matched

    def _rebuild_tree(self, select_id: str | None = None) -> None:
        prev_selected = select_id or (self.tree.selection()[0] if self.tree.selection() else None)
        for item in self.tree.get_children():
            self.tree.delete(item)

        filtered = self._filtered_profiles()
        for prof in filtered:
            status = self.runtime_statuses.get(prof.id, ProfileRuntimeStatus())
            if status.running and status.window_count > 0:
                status_text = f"● {status.label}"
                tag = "running"
            elif status.running:
                status_text = f"◐ {status.label}"
                tag = "background"
            else:
                status_text = "○ 未运行"
                tag = "stopped"

            mode_text = "--app 应用" if prof.app_mode else "常规窗口"
            url_text = prof.startup_url or "（默认页）"
            proxy_text = prof.proxy or "未配置"
            notes_text = prof.notes or ""

            self.tree.insert(
                "",
                "end",
                iid=prof.id,
                values=(status_text, prof.name, mode_text, url_text, proxy_text, notes_text),
                tags=(tag,),
            )

        if prev_selected and self.tree.exists(prev_selected):
            self.tree.selection_set(prev_selected)
            self.tree.see(prev_selected)
        elif filtered:
            self.tree.selection_set(filtered[0].id)

        running_count = sum(
            1 for p in self.config.profiles if self.runtime_statuses.get(p.id, ProfileRuntimeStatus()).running
        )
        total = len(self.config.profiles)
        if len(filtered) != total:
            self.summary_var.set(f"显示 {len(filtered)} / {total} 个配置 · {running_count} 个运行中")
        else:
            self.summary_var.set(f"共 {total} 个配置 · {running_count} 个运行中")

        self._update_selection_state()

    def _update_selection_state(self) -> None:
        prof = self._selected_profile()
        has_sel = prof is not None
        status = self.runtime_statuses.get(prof.id, ProfileRuntimeStatus()) if prof else ProfileRuntimeStatus()

        state_all = "normal" if has_sel else "disabled"
        self.btn_launch.configure(state=state_all)
        self.btn_open_dir.configure(state=state_all)
        self.btn_shortcut.configure(state=state_all)
        self.btn_edit.configure(state=state_all)
        self.btn_delete.configure(state=state_all)
        self.btn_copy_cmd.configure(state=state_all)
        self.btn_close.configure(state="normal" if (has_sel and status.running) else "disabled")

        if prof is None:
            self.detail_dir_var.set("未选择配置（点击右上角「+ 新建配置」开始添加）")
            self.detail_cmd_var.set("")
            return

        exists_tag = "已存在" if os.path.isdir(prof.data_dir) else "首次启动时自动创建"
        self.detail_dir_var.set(f"{prof.data_dir}    [{exists_tag}]")
        self.detail_cmd_var.set(build_command_preview(prof, self._current_edge_exe()))

    def _schedule_auto_refresh(self) -> None:
        if self._refresh_after_id is not None:
            try:
                self.root.after_cancel(self._refresh_after_id)
            except tk.TclError:
                pass
            self._refresh_after_id = None

        interval = self.config.settings.auto_refresh_seconds
        if interval > 0 and not self._closing:
            self._refresh_after_id = self.root.after(interval * 1000, self._on_auto_refresh_tick)

    def _on_auto_refresh_tick(self) -> None:
        self._refresh_after_id = None
        if self._closing:
            return
        self.request_status_refresh(manual=False)
        self._schedule_auto_refresh()

    def request_status_refresh(self, *, manual: bool = False) -> None:
        if self._refresh_in_flight or self._closing:
            return
        self._refresh_in_flight = True
        profiles_snapshot = list(self.config.profiles)

        def _worker() -> None:
            try:
                statuses = query_profiles_runtime_status(profiles_snapshot)
            except Exception:
                statuses = {}
            if not self._closing:
                self.root.after(0, lambda: self._apply_runtime_statuses(statuses, manual=manual))

        threading.Thread(target=_worker, daemon=True).start()

    def _apply_runtime_statuses(
        self,
        statuses: dict[str, ProfileRuntimeStatus],
        *,
        manual: bool = False,
    ) -> None:
        self._refresh_in_flight = False
        if self._closing:
            return
        self.runtime_statuses = statuses
        self._rebuild_tree()
        if manual:
            running = sum(1 for st in statuses.values() if st.running)
            self._set_status(f"状态已刷新：当前 {running} 个配置运行中。")

    # ---- 核心业务操作 ----

    def on_add(self) -> None:
        dlg = ProfileDialog(
            self.root,
            settings=self.config.settings,
            existing_profiles=self.config.profiles,
            edge_exe=self._current_edge_exe(),
        )
        self.root.wait_window(dlg)
        if dlg.result is None:
            return

        self.config.profiles.append(dlg.result)
        if self._save_config():
            self._rebuild_tree(select_id=dlg.result.id)
            self._set_status(f"已添加配置「{dlg.result.name}」。")
            self.request_status_refresh()

    def on_edit(self) -> None:
        prof = self._selected_profile()
        if prof is None:
            return
        dlg = ProfileDialog(
            self.root,
            settings=self.config.settings,
            existing_profiles=self.config.profiles,
            edge_exe=self._current_edge_exe(),
            editing=prof,
        )
        self.root.wait_window(dlg)
        if dlg.result is None:
            return

        for idx, item in enumerate(self.config.profiles):
            if item.id == prof.id:
                self.config.profiles[idx] = dlg.result
                break
        if self._save_config():
            self._rebuild_tree(select_id=dlg.result.id)
            self._set_status(f"已更新配置「{dlg.result.name}」。")
            self.request_status_refresh()

    def on_duplicate(self) -> None:
        prof = self._selected_profile()
        if prof is None:
            return
        base_name = f"{prof.name} 副本"
        existing_names = {p.name.casefold() for p in self.config.profiles}
        name = base_name
        idx = 2
        while name.casefold() in existing_names:
            name = f"{base_name} {idx}"
            idx += 1

        new_dir = suggest_profile_dir(
            name,
            self.config.settings.profiles_root,
            {p.data_dir for p in self.config.profiles},
        )
        clone = Profile(
            name=name,
            data_dir=new_dir,
            notes=prof.notes,
            startup_url=prof.startup_url,
            app_mode=prof.app_mode,
            proxy=prof.proxy,
        )
        self.config.profiles.append(clone)
        if self._save_config():
            self._rebuild_tree(select_id=clone.id)
            self._set_status(f"已复制配置为「{clone.name}」（已分配独立新目录）。")

    def on_delete(self) -> None:
        prof = self._selected_profile()
        if prof is None:
            return

        # 删除前实时检测是否仍在运行，避免旧缓存误判
        live_status = get_single_profile_status(prof.data_dir)
        safety = validate_directory_for_deletion(
            target_dir=prof.data_dir,
            profiles_root=self.config.settings.profiles_root,
            all_profiles=self.config.profiles,
            deleting_profile_id=prof.id,
            is_running=live_status.running,
        )

        dlg = DeleteProfileDialog(self.root, profile=prof, safety=safety)
        self.root.wait_window(dlg)
        if not dlg.confirmed:
            return

        if dlg.delete_directory:
            # 最终执行前再次做实时安全复核
            live_again = get_single_profile_status(prof.data_dir)
            recheck = validate_directory_for_deletion(
                target_dir=prof.data_dir,
                profiles_root=self.config.settings.profiles_root,
                all_profiles=self.config.profiles,
                deleting_profile_id=prof.id,
                is_running=live_again.running,
            )
            if not recheck.allowed:
                messagebox.showerror("目录删除被安全校验拦截", recheck.reason, parent=self.root)
                return
            try:
                move_directory_to_recycle_bin(recheck.normalized_target)
            except Exception as exc:
                messagebox.showerror(
                    "移入回收站失败",
                    f"本地目录未能移入回收站，配置记录已保留：\n{exc}",
                    parent=self.root,
                )
                return

        self.config.profiles = [p for p in self.config.profiles if p.id != prof.id]
        if self._save_config():
            self._rebuild_tree()
            if dlg.delete_directory:
                self._set_status(f"已删除配置「{prof.name}」，原本地目录已移入回收站。")
            else:
                self._set_status(f"已删除配置记录「{prof.name}」（本地数据目录已保留）。")
            self.request_status_refresh()

    def on_launch(self) -> None:
        prof = self._selected_profile()
        if prof is None:
            return
        edge_exe = self._current_edge_exe()
        if not edge_exe:
            messagebox.showerror(
                "未找到 Microsoft Edge",
                "未能自动检测到 msedge.exe，请点击「全局设置」手动指定 Edge 路径。",
                parent=self.root,
            )
            return

        try:
            pid = launch_edge_profile(prof, edge_exe)
        except Exception as exc:
            messagebox.showerror("启动 Edge 失败", str(exc), parent=self.root)
            return

        self._set_status(f"已启动「{prof.name}」（PID {pid}）。")
        self._update_selection_state()
        self.root.after(900, self.request_status_refresh)

    def on_graceful_close(self) -> None:
        prof = self._selected_profile()
        if prof is None:
            return

        result = graceful_close_profile(prof.data_dir)
        self._set_status(result.message)

        if result.status == "no_window":
            messagebox.showinfo("提示", result.message, parent=self.root)
            self.request_status_refresh()
            return
        if result.status == "not_running":
            self.request_status_refresh()
            return

        # 异步轮询最多 5 秒，确认 Edge 是否正常退出，不阻塞 UI 且绝不强杀
        self._poll_graceful_exit(prof.name, prof.data_dir, remaining_checks=10)

    def _poll_graceful_exit(self, name: str, data_dir: str, remaining_checks: int) -> None:
        if self._closing:
            return

        def _check() -> None:
            st = get_single_profile_status(data_dir)
            if self._closing:
                return

            def _ui_update() -> None:
                if not st.running:
                    self._set_status(f"配置「{name}」已正常关闭。")
                    self.request_status_refresh()
                elif remaining_checks > 1:
                    self.root.after(
                        500,
                        lambda: self._poll_graceful_exit(name, data_dir, remaining_checks - 1),
                    )
                else:
                    self._set_status(
                        f"已向「{name}」发送正常关闭请求，但 Edge 仍在运行（可能有未保存提示或后台扩展运行，未执行强杀）。"
                    )
                    self.request_status_refresh()

            self.root.after(0, _ui_update)

        threading.Thread(target=_check, daemon=True).start()

    def on_open_dir(self) -> None:
        prof = self._selected_profile()
        if prof is None:
            return
        try:
            opened = open_directory(prof.data_dir, create_if_missing=True)
            self._set_status(f"已打开数据目录：{opened}")
            self._update_selection_state()
        except Exception as exc:
            messagebox.showerror("打开目录失败", str(exc), parent=self.root)

    def on_create_shortcut(self) -> None:
        prof = self._selected_profile()
        if prof is None:
            return
        edge_exe = self._current_edge_exe()
        if not edge_exe:
            messagebox.showerror(
                "未找到 Microsoft Edge",
                "未能自动检测到 msedge.exe，请先在「全局设置」中指定 Edge 路径。",
                parent=self.root,
            )
            return

        try:
            lnk_path = create_desktop_shortcut(prof, edge_exe)
        except Exception as exc:
            messagebox.showerror("生成桌面快捷方式失败", str(exc), parent=self.root)
            return

        self._set_status(f"已生成桌面快捷方式：{lnk_path.name}")
        messagebox.showinfo(
            "桌面快捷方式已创建",
            f"已成功生成快捷方式：\n{lnk_path}",
            parent=self.root,
        )

    def on_copy_command(self) -> None:
        prof = self._selected_profile()
        if prof is None:
            return
        cmd = build_command_preview(prof, self._current_edge_exe())
        self.root.clipboard_clear()
        self.root.clipboard_append(cmd)
        self._set_status(f"已复制「{prof.name}」的启动命令到剪贴板。")

    def on_settings(self) -> None:
        dlg = SettingsDialog(
            self.root,
            settings=self.config.settings,
            config_path=str(self.store.path),
            detected_edge=find_edge_executable(""),
        )
        self.root.wait_window(dlg)
        if dlg.result is None:
            return

        self.config.settings = dlg.result
        if self._save_config():
            self._refresh_header_info()
            self._update_selection_state()
            self._schedule_auto_refresh()
            self._set_status("全局设置已保存。")


def run_gui(store: ConfigStore | None = None) -> None:
    """启动 Edge 多配置启动器图形界面。"""
    enable_high_dpi()
    root = tk.Tk()
    EdgeLauncherApp(root, store=store)
    root.mainloop()
