#!/python3
"""psdconfig_ui —— PS 式「首选项」：左边类别列表，右边该类的具体设置。

类别照 Photoshop 2022 的首选项分组摆（常规/界面/工作区/通知/工具/历史记录与撤销/
文件处理/导出/性能/暂存盘/光标/透明度与色域/单位与标尺/参考线网格切片/增效工具/文字/技术预览）。
真正接通程序的几项：选项卡主题、撤销步数与内存上限、最近文件数量、棋盘格大小、
绘画光标形状；其余先如实保存，标注「已保存，未接入」。
"""
import copy
import os
import tkinter as tk
from tkinter import ttk, colorchooser, messagebox

import psdconfig as CFG

FONT = ("Segoe UI", 9)
FONT_B = ("Segoe UI", 10, "bold")
BG = "#F3F2F1"
INK = "#323130"
SUB = "#605E5C"


def _hex(s, default="#000000"):
    s = (s or "").strip()
    if not s.startswith("#"):
        s = "#" + s
    if len(s) != 7:
        return default
    try:
        int(s[1:], 16)
    except Exception:
        return default
    return s.upper()


def _cats():
    try:
        import psdoptions as OPT
        theme_names = list(OPT.TAB_THEMES.keys())
        cur_theme = OPT.DEFAULT_TAB_THEME
    except Exception:
        theme_names, cur_theme = ["Windows File Explorer"], "Windows File Explorer"
    return [
        ("常规", [
            ("combo", "general.interpolation", "图像插值",
             ["邻近（硬边）", "双线性", "双三次较平滑", "双三次更锐利"]),
            ("combo", "general.color_picker", "颜色选取器", ["系统", "Adobe（PS 风格）"]),
            ("check", "general.show_splash", "启动时显示启动画面"),
            ("note", "插值方式作用于「自由变换」的缩放与旋转；拾色器选自绘的 PS 风格面板。"),
        ]),
        ("界面", [
            ("theme", "theme.current", "选项卡主题", theme_names, cur_theme),
            ("combo", "interface.brightness", "界面亮度", ["深色", "中等深色", "浅色"]),
            ("check", "interface.status_hex", "状态栏显示十六进制色值"),
            ("check", "interface.status_elapsed", "状态栏显示操作耗时"),
            ("note", "主题、亮度、状态栏色值与耗时都在保存后立即生效。"),
        ]),
        ("工作区", [
            ("check", "ui.restore", "启动时恢复上次窗口大小与位置"),
            ("check", "workspace.remember_tool", "记住上次使用的工具"),
            ("combo", "workspace.panel_style", "面板样式", ["标准", "紧凑"]),
            ("note", "窗口几何、工具记忆、面板密度都是保存后下次启动生效。"),
        ]),
        ("通知", [
            ("check", "notify.enabled", "在状态栏显示提示"),
            ("spin", "notify.timeout_ms", "提示停留时间（毫秒）", 1000, 15000, 500),
            ("note", "提示统一走界面底部的状态栏，不弹窗打扰。"),
        ]),
        ("工具", [
            ("check", "tools.auto_select", "移动工具：自动选择图层"),
            ("check", "tools.show_transform", "移动工具：显示变换控件"),
            ("note", "自动选择图层按像素透明度命中；变换控件对应选项栏的同名复选框。"),
        ]),
        ("历史记录与撤销", [
            ("spin", "history.undo_steps", "历史记录状态（步）", 1, 100, 1),
            ("spin", "history.undo_mb", "撤销内存上限（MB）", 32, 1024, 16),
            ("info", "undo_now", "当前撤销栈"),
            ("note", "快照是整份 PSD 的拷贝，平板内存有限，步数别拉太高。"),
        ]),
        ("文件处理", [
            ("spin", "files.recent_max", "最近文件数量", 0, 20, 1),
            ("check", "files.auto_recover", "自动保存恢复信息"),
            ("spin", "files.autosave_min", "自动保存间隔（分钟）", 1, 60, 1),
            ("text", "files.last_dir", "默认打开目录"),
            ("note", "自动恢复按「自动保存间隔」把改动过的文档写进暂存盘目录。"),
        ]),
        ("导出", [
            ("combo", "export.format", "默认导出格式", ["PNG", "JPEG", "TIFF", "PDF"]),
            ("spin", "export.quality", "JPEG 质量", 1, 100, 5),
            ("note", "导出对话框按默认格式预填文件名，JPEG 用这里的质量。"),
        ]),
        ("性能", [
            ("info", "mem_now", "进程内存占用"),
            ("note", "渲染走 Pillow/Tk，Termux 上没有可用的 GL 路径，因此不设 GPU 开关。"),
        ]),
        ("暂存盘", [
            ("text", "scratch.dir", "暂存盘目录（自动恢复文件存放地）"),
            ("info", "scratch_now", "当前撤销快照位置"),
            ("note", "撤销快照仍在内存；这个目录用来放自动恢复的 .恢复.psd。"),
        ]),
        ("光标", [
            ("combo", "cursors.paint", "绘画光标", ["默认（方块）", "精确（十字）"]),
            ("note", "影响画笔 / 橡皮 / 图章的画布光标，保存后立即生效。"),
        ]),
        ("透明度与色域", [
            ("spin", "transparency.checker", "棋盘格大小（像素）", 4, 32, 2),
            ("check", "transparency.gamut_warning", "色域警告"),
            ("color", "transparency.gamut_color", "色域警告颜色"),
            ("note", "棋盘格大小即时作用于画布背景。"),
        ]),
        ("单位与标尺", [
            ("combo", "units.ruler", "标尺单位", ["像素", "英寸", "厘米", "毫米"]),
            ("spin", "units.column", "列尺寸（点）", 1, 999, 1),
            ("note", "状态栏坐标按这里的单位换算显示，文档分辨率按 96 dpi 折算。"),
        ]),
        ("参考线、网格和切片", [
            ("check", "guides.show", "在画布上显示网格"),
            ("spin", "guides.grid_size", "网格线间隔（像素）", 5, 500, 5),
            ("color", "guides.grid_color", "网格颜色"),
            ("check", "guides.snap", "视图：对齐到网格"),
            ("note", "网格直接画在画布上；对齐开启后画布坐标吸到网格交点。"),
        ]),
        ("增效工具", [
            ("text", "plugins.brush_file", "ABR 笔刷预设文件"),
            ("check", "plugins.auto_load", "启动时自动载入该笔刷文件"),
            ("note", "默认是 ~/.psdstudio_brushes.npz（从 ABR 载入后缓存的笔尖表）。"),
        ]),
        ("文字", [
            ("text", "type.font", "默认字体"),
            ("spin", "type.size", "默认字号（点）", 8, 300, 2),
            ("note", "文字工具的输入框与落成的图层都用这里的字体与字号。"),
        ]),
        ("技术预览", [
            ("check", "preview.noise_gradient", "杂色（Noise）渐变"),
            ("note", "杂色渐变已接入：渐变编辑器里勾「杂色」，可调粗糙度与 RGB/HSB 模型。"),
        ]),
    ]


class PrefsDialog(tk.Toplevel):
    """左类别列表 + 右设置页；保存后写 settings.json 并即时应用能应用的项。"""

    def __init__(self, studio):
        super().__init__(studio)
        self.title("首选项")
        self.configure(bg=BG)
        self.resizable(True, True)
        self.minsize(760, 520)
        self.studio = studio
        self.cfg = copy.deepcopy(getattr(studio, "cfg", None) or CFG.load())
        self.cats = _cats()
        self.vars = {}
        self.pages = {}
        self.cur = 0
        self.result = False
        self._build()
        self.transient(studio.winfo_toplevel())
        self._center()
        self._select(0)
        try:
            self.grab_set()
        except Exception:
            pass

    # ---------------- 布局 ----------------
    def _build(self):
        outer = tk.Frame(self, bg=BG)
        outer.pack(fill="both", expand=True, padx=10, pady=10)

        left = tk.Frame(outer, bg="#FFFFFF", highlightthickness=1,
                        highlightbackground="#D2D0CE")
        left.pack(side="left", fill="y")
        tk.Label(left, text="类别", bg="#FFFFFF", fg=SUB, font=FONT,
                 anchor="w").pack(fill="x", padx=8, pady=(6, 2))
        self.lb = tk.Listbox(left, width=20, height=len(self.cats), bg="#FFFFFF",
                             fg=INK, font=FONT, relief="flat", highlightthickness=0,
                             activestyle="none", selectbackground="#CCE4F7",
                             selectforeground=INK, exportselection=False)
        self.lb.pack(fill="both", expand=True, padx=4, pady=(0, 4))
        for name, _items in self.cats:
            self.lb.insert("end", "  " + name)
        self.lb.bind("<<ListboxSelect>>", self._on_pick)

        right = tk.Frame(outer, bg=BG)
        right.pack(side="left", fill="both", expand=True, padx=(10, 0))

        self.lbl_cat = tk.Label(right, text="", bg=BG, fg=INK, font=FONT_B, anchor="w")
        self.lbl_cat.pack(fill="x", pady=(0, 6))
        tk.Frame(right, bg="#E1DFDD", height=1).pack(fill="x")

        self.holder = tk.Frame(right, bg=BG)
        self.holder.pack(fill="both", expand=True, pady=(10, 0))

        foot = tk.Frame(self, bg=BG)
        foot.pack(fill="x", padx=10, pady=(0, 10))
        self.lbl_path = tk.Label(foot, text="配置文件：%s" % CFG.path(), bg=BG, fg=SUB, font=FONT)
        self.lbl_path.pack(side="left")
        tk.Button(foot, text="取消", width=8, relief="flat", bg="#EDEBE9",
                  command=self.destroy).pack(side="right")
        tk.Button(foot, text="保存", width=8, relief="flat", bg="#2B579A", fg="#FFFFFF",
                  activebackground="#1F4A8A", activeforeground="#FFFFFF",
                  command=self._save).pack(side="right", padx=(0, 6))
        tk.Button(foot, text="恢复默认", relief="flat", bg="#EDEBE9",
                  command=self._reset).pack(side="right", padx=(0, 6))

        self.bind("<Escape>", lambda e: self.destroy())
        self.geometry("860x600")

    def _center(self):
        """按屏幕居中，别让对话框被屏幕边缘切掉（它比主窗还宽）。"""
        self.update_idletasks()
        try:
            sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
            w = max(self.winfo_width(), self.winfo_reqwidth(), 860)
            h = max(self.winfo_height(), self.winfo_reqheight(), 600)
            x = max((sw - w) // 2, 10)
            y = max(min((sh - h) // 3, sh - h - 30), 20)
            self.geometry("%dx%d+%d+%d" % (min(w, sw - 20), min(h, sh - 40), x, y))
        except Exception:
            pass

    # ---------------- 页面 ----------------
    def _on_pick(self, e=None):
        sel = self.lb.curselection()
        if sel:
            self._select(int(sel[0]))

    def _select(self, idx):
        self.cur = idx
        self.lb.selection_clear(0, "end")
        self.lb.selection_set(idx)
        self.lbl_cat.configure(text=self.cats[idx][0])
        for f in self.holder.winfo_children():
            f.pack_forget()
        pg = self.pages.get(idx)
        if pg is None:
            pg = self._make_page(idx)
            self.pages[idx] = pg
        pg.pack(fill="both", expand=True)

    def _make_page(self, idx):
        _name, items = self.cats[idx]
        f = tk.Frame(self.holder, bg=BG)
        r = 0
        for it in items:
            kind = it[0]
            if kind in ("note", "info"):
                txt = it[1] if kind == "note" else "%s：%s" % (it[2], self._info(it[1]))
                tk.Label(f, text=txt, bg=BG, fg=SUB, font=FONT, justify="left",
                         wraplength=560, anchor="w").grid(
                    row=r, column=0, columnspan=2, sticky="w", pady=(4, 8))
                r += 1
                continue
            key, label = it[1], it[2]
            tk.Label(f, text=label, bg=BG, fg=INK, font=FONT, anchor="w").grid(
                row=r, column=0, sticky="w", pady=5, padx=(0, 16))
            self._widget(f, r, key, it)
            r += 1
        return f

    def _value(self, key, default=""):
        return CFG.get(self.cfg, key, default)

    def _widget(self, f, r, key, it):
        kind = it[0]
        if kind == "check":
            var = tk.BooleanVar(value=bool(self._value(key, False)))
            tk.Checkbutton(f, variable=var, bg=BG, activebackground=BG,
                           highlightthickness=0).grid(row=r, column=1, sticky="w")
            self.vars[key] = ("check", var)
        elif kind == "spin":
            val = self._value(key, it[3])
            var = tk.StringVar(value=str(val))
            ttk.Spinbox(f, from_=it[3], to=it[4], increment=it[5], width=8,
                        textvariable=var).grid(row=r, column=1, sticky="w")
            self.vars[key] = ("spin", var)
        elif kind == "combo":
            vals = it[3]
            cur = self._value(key, vals[0])
            var = tk.StringVar(value=cur if cur in vals else vals[0])
            ttk.Combobox(f, textvariable=var, values=vals, state="readonly",
                         width=26).grid(row=r, column=1, sticky="w")
            self.vars[key] = ("combo", var)
        elif kind == "theme":
            vals, fallback = it[3], it[4]
            cur = self._value(key, "") or fallback
            var = tk.StringVar(value=cur if cur in vals else vals[0])
            ttk.Combobox(f, textvariable=var, values=vals, state="readonly",
                         width=26).grid(row=r, column=1, sticky="w")
            self.vars[key] = ("theme", var)
        elif kind == "text":
            var = tk.StringVar(value=str(self._value(key, "")))
            ttk.Entry(f, textvariable=var, width=34).grid(row=r, column=1, sticky="w")
            self.vars[key] = ("text", var)
        elif kind == "color":
            var = tk.StringVar(value=_hex(self._value(key, "#808080"), "#808080"))
            b = tk.Button(f, width=4, height=1, relief="flat", bg=var.get(),
                          activebackground=var.get())
            b.configure(command=lambda v=var, bb=b: self._pick_color(v, bb))
            b.grid(row=r, column=1, sticky="w")
            tk.Label(f, textvariable=var, bg=BG, fg=SUB, font=FONT).grid(
                row=r, column=2, sticky="w", padx=(6, 0))
            self.vars[key] = ("color", var)

    def _pick_color(self, var, btn):
        _rgb, hx = colorchooser.askcolor(color=var.get(), parent=self, title="选择颜色")
        if not hx:
            return
        var.set(hx.upper())
        btn.configure(bg=hx.upper(), activebackground=hx.upper())

    # ---------------- 信息行 ----------------
    def _info(self, which):
        try:
            if which == "undo_now":
                import psdedit_ui as EDU
                tab = self.studio.current()
                n = len(getattr(tab, "undo", []) or []) if tab else 0
                return "%d 步 / 上限 %d 步、%d MB" % (n, EDU.UNDO_MAX,
                                                   int(EDU.UNDO_BYTES // (1024 * 1024)))
            if which == "mem_now":
                return "%.1f MB (RSS)" % (self._rss())
            if which == "scratch_now":
                return CFG.get(self.cfg, "scratch.dir", "") or "内存"
        except Exception as ex:
            return "读取失败：%s" % ex
        return ""

    @staticmethod
    def _rss():
        try:
            with open("/proc/self/status", "r") as f:
                for ln in f:
                    if ln.startswith("VmRSS:"):
                        return float(ln.split()[1]) / 1024.0
        except Exception:
            pass
        return 0.0

    # ---------------- 动作 ----------------
    def _reset(self):
        self.cfg = CFG.defaults()
        for idx in list(self.pages):
            self.pages[idx].destroy()
        self.pages = {}
        self.vars = {}
        self._select(self.cur)

    def _save(self):
        for key, (kind, var) in self.vars.items():
            try:
                if kind == "check":
                    CFG.set(self.cfg, key, bool(var.get()))
                elif kind == "spin":
                    CFG.set(self.cfg, key, int(float(var.get())))
                elif kind == "color":
                    CFG.set(self.cfg, key, _hex(var.get(), "#808080"))
                else:
                    CFG.set(self.cfg, key, str(var.get()).strip())
            except Exception:
                pass
        self.studio.cfg = self.cfg
        ok = CFG.save(self.cfg)
        try:
            CFG.apply(self.studio, self.cfg)
            apply_live(self.studio, self.cfg)
        except Exception:
            pass
        self.result = ok
        try:
            self.studio.status("设置已保存 → %s" % CFG.path() if ok else "设置保存失败：%s" % CFG.path())
        except Exception:
            pass
        self.destroy()


def apply_live(studio, cfg):
    """真正接通的那几项立即生效：撤销上限、棋盘格、绘画光标。"""
    try:
        import psdedit_ui as EDU
        EDU.UNDO_MAX = max(1, int(CFG.get(cfg, "history.undo_steps", EDU.UNDO_MAX)))
        EDU.UNDO_BYTES = max(16, int(CFG.get(cfg, "history.undo_mb", 240))) * 1024 * 1024
        paint = CFG.get(cfg, "cursors.paint", "默认（方块）")
        cur = "crosshair" if "十字" in paint else "dotbox"
        EDU.PAINT_CURSOR["brush"] = cur
        EDU.PAINT_CURSOR["eraser"] = cur
        EDU.PAINT_CURSOR["stamp"] = cur
        for tab in getattr(studio, "docs", []) or []:
            try:
                EDU.set_tool(tab, tab.tool_def)
            except Exception:
                pass
        # 图像插值 → 变换使用的重采样核
        mapi = {"邻近（硬边）": "NEAREST", "双线性": "BILINEAR",
                "双三次较平滑": "LANCZOS", "双三次更锐利": "BICUBIC"}
        import psdedit as ED
        name = mapi.get(str(CFG.get(cfg, "general.interpolation", "双三次较平滑")), "LANCZOS")
        ED.RESAMPLE = getattr(ED.Image, name, ED.Image.LANCZOS)
        ED.ROT_RESAMPLE = getattr(ED.Image, name if name != "NEAREST" else "BILINEAR", ED.Image.BICUBIC)
    except Exception:
        pass
    # 状态栏 / 通知 / 网格 / 亮度 / 面板密度
    try:
        studio._notify_on = bool(CFG.get(cfg, "notify.enabled", True))
        studio._status_ms = int(CFG.get(cfg, "notify.timeout_ms", 3000) or 0)
        studio._status_hex = bool(CFG.get(cfg, "interface.status_hex", True))
        studio._unit = CFG.get(cfg, "units.ruler", "像素")
        studio._grid_on = bool(CFG.get(cfg, "guides.show", False))
        studio._grid_size = int(CFG.get(cfg, "guides.grid_size", 50) or 50)
        studio._grid_ink = CFG.get(cfg, "guides.grid_color", "#808080")
        studio._apply_brightness()
        import psdoptions as _OPT
        _OPT.RibbonBar.ROW_H = 2 if CFG.get(cfg, "workspace.panel_style", "标准") == "紧凑" else 3
    except Exception:
        pass
    try:
        import psdstudio as S
        S.CHECKER = max(2, int(CFG.get(cfg, "transparency.checker", S.CHECKER)))
        for tab in getattr(studio, "docs", []) or []:
            try:
                tab.render()
            except Exception:
                pass
    except Exception:
        pass


def open_prefs(studio):
    dlg = PrefsDialog(studio)
    studio.wait_window(dlg)
    return dlg.result
