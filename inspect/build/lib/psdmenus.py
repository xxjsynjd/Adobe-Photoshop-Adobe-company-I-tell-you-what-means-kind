#!/usr/bin/env python3
"""psdmenus —— 选择 / 视图 / 工具 / 窗口 四个菜单（按 Photoshop 2022 的项名）

图层菜单在 psdlayers_ui，图像菜单在 psdimage_ui，编辑菜单在 psdedit_ui；
这里只补剩下的四个，顺序跟课程一致：
    文件 编辑 图像 图层 选择 视图 滤镜 工具 窗口
"""
import os

import numpy as np
import tkinter as tk
from tkinter import ttk, messagebox, simpledialog, colorchooser

from PIL import Image, ImageFilter, ImageTk

import psdedit as E
import psdedit_ui as EDU
import psdoptions as OPT
import psdlayers_ui as LUI

GUIDE_COLOR = "#00B0F0"
SEL_COLOR = "#00E5FF"


# ---------------------------------------------------------------- 选区小工具

def _mask_of(tab):
    m = getattr(tab, "selarr", None)
    if m is not None:
        return np.asarray(m, dtype=bool)
    if getattr(tab, "sel", None):
        return E.sel_mask(tab.psd.size, tab.sel)
    return None


def _set_mask(tab, mask, note=""):
    mask = np.asarray(mask, dtype=bool)
    if not mask.any():
        EDU.deselect(tab, note=False)
        tab.studio.status("选区空了")
        return
    ys, xs = np.where(mask)
    tab.selarr = mask
    tab.sel_pts = None
    tab.sel_shape = "rect"
    tab.sel = (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1)
    tab.last_sel = (tab.sel, mask.copy())
    EDU.redraw_selection(tab)
    tab.studio.status(note or f"选区 {tab.sel[2]-tab.sel[0]}×{tab.sel[3]-tab.sel[1]}")


def _morph(mask, radius, op):
    im = Image.fromarray((mask * 255).astype(np.uint8), "L")
    # 半径封顶到半幅：填 400 时 801×801 的核在 800×600 图上要跑十几分钟，
    # 表现就是点完「确定」界面卡死；超过半幅的结果和空掩膜等价。
    r = max(0, int(radius))
    r = min(r, max(1, min(im.size) // 2))
    k = max(1, r) * 2 + 1
    if op == "expand":
        im = im.filter(ImageFilter.MaxFilter(k))
    elif op == "contract":
        im = im.filter(ImageFilter.MinFilter(k))
    elif op == "smooth":
        im = im.filter(ImageFilter.MedianFilter(k))
    elif op == "feather":
        im = im.filter(ImageFilter.GaussianBlur(max(0.5, float(radius))))
        return np.asarray(im) >= 128
    return np.asarray(im) >= 128


def _boundary(mask, width):
    inner = _morph(mask, width, "contract")
    return mask & ~inner


def need_tab(studio, fn):
    tab = studio.current()
    if tab is None:
        studio.status("先打开一个文档")
        return
    fn(tab)


def sel_all(tab):
    w, h = tab.psd.size
    _set_mask(tab, np.ones((h, w), bool), f"已全选 {w}×{h}")


def sel_invert(tab):
    m = _mask_of(tab)
    if m is None:
        tab.studio.status("还没有选区，反选等于全选")
        _set_mask(tab, np.ones((tab.psd.height, tab.psd.width), bool), "已全选")
        return
    _set_mask(tab, ~m, "已反选")


def sel_reselect(tab):
    last = getattr(tab, "last_sel", None)
    if not last:
        tab.studio.status("没有可恢复的选区")
        return
    sel, mask = last
    _set_mask(tab, mask.copy(), "已恢复上一个选区")


# ---------------------------------------------------------------- 选择菜单

def build_select_menu(studio, bar):
    men = tk.Menu(bar, tearoff=0)
    men.add_command(label="全部", accelerator="Ctrl+A", command=lambda: need_tab(studio, sel_all))
    men.add_command(label="取消选择", accelerator="Ctrl+D",
                    command=lambda: need_tab(studio, lambda t: EDU.deselect(t)))
    men.add_command(label="重新选择", accelerator="Ctrl+Shift+D",
                    command=lambda: need_tab(studio, sel_reselect))
    men.add_command(label="反选", accelerator="Ctrl+Shift+I",
                    command=lambda: need_tab(studio, sel_invert))
    men.add_separator()
    men.add_command(label="所有图层", accelerator="Ctrl+Alt+A",
                    command=lambda: need_tab(
                        studio, lambda t: _set_mask(t, np.ones((t.psd.height, t.psd.width), bool),
                                                    "已选择所有图层的范围")))
    men.add_command(label="取消选择所有图层", state="disabled")
    men.add_separator()
    men.add_command(label="色彩范围…", command=lambda: ColorRangeDialog(studio))

    mods = tk.Menu(men, tearoff=0)
    mods.add_command(label="边界…", command=lambda: modify_dialog(studio, "boundary", "边界宽度", 4, 1, 200))
    mods.add_command(label="平滑…", command=lambda: modify_dialog(studio, "smooth", "取样半径", 4, 1, 100))
    mods.add_command(label="扩展…", command=lambda: modify_dialog(studio, "expand", "扩展量", 4, 1, 400))
    mods.add_command(label="收缩…", command=lambda: modify_dialog(studio, "contract", "收缩量", 4, 1, 400))
    mods.add_command(label="羽化…", command=lambda: modify_dialog(studio, "feather", "羽化半径", 3, 0, 250))
    men.add_cascade(label="修改", menu=mods)

    men.add_command(label="扩大选取", command=lambda: grow_selection(studio, False))
    men.add_command(label="选取相似", command=lambda: grow_selection(studio, True))
    men.add_separator()
    men.add_command(label="变换选区", accelerator="Enter 应用 / Esc 取消",
                    command=lambda: need_tab(studio, lambda t: EDU.xform_start(t)))
    men.add_command(label="存储选区…", command=lambda: save_sel_dialog(studio))
    load = tk.Menu(men, tearoff=0)
    men.add_cascade(label="载入选区", menu=load)
    load.add_command(label="（先存一个选区）", state="disabled")

    def _fill_load():
        load.delete(0, "end")
        tab = studio.current()
        names = list(getattr(tab, "saved_sels", {}) or {}) if tab else []
        if not names:
            load.add_command(label="（先存一个选区）", state="disabled")
            return
        for n in names:
            load.add_command(label=n, command=lambda nm=n: load_sel(studio, nm))

    load.configure(postcommand=_fill_load)
    men.add_separator()
    men.add_command(label="新建 3D 选区", state="disabled")
    men._group_titles = ["选区", "图层范围", "色彩", "修改", "存储与变换", "3D"]
    bar.add_cascade(label="选择", menu=men)
    return men


def modify_dialog(studio, op, label, default, lo, hi):
    tab = studio.current()
    if tab is None:
        studio.status("先打开一个文档")
        return
    m = _mask_of(tab)
    if m is None:
        studio.status("先建一个选区")
        return
    val = simpledialog.askinteger(label, label, initialvalue=default, minvalue=lo, maxvalue=hi,
                                  parent=studio)
    if not val:
        return
    if op == "boundary":
        out = _boundary(m, val)
    else:
        out = _morph(m, val, op)
    names = {"boundary": "边界", "smooth": "平滑", "expand": "扩展",
             "contract": "收缩", "feather": "羽化"}[op]
    _set_mask(tab, out, f"{names} {val}px 完成")


def grow_selection(studio, similar):
    tab = studio.current()
    if tab is None:
        return
    m = _mask_of(tab)
    if m is None:
        studio.status("先建一个选区")
        return
    arr = np.asarray(tab.img.convert("RGB")).astype(np.float32)
    ref = arr[m].mean(axis=0) if m.any() else arr.reshape(-1, 3).mean(axis=0)
    d = np.abs(arr - ref).max(axis=2)
    tol = 32.0 if not similar else 45.0
    new = (d <= tol) | m
    _set_mask(tab, new, ("选取相似" if similar else "扩大选取") + " 完成（按颜色相似度）")


def save_sel_dialog(studio):
    tab = studio.current()
    if tab is None:
        return
    m = _mask_of(tab)
    if m is None:
        studio.status("先建一个选区")
        return
    name = simpledialog.askstring("存储选区", "选区名称：", initialvalue="选区 1", parent=studio)
    if not name:
        return
    if not hasattr(tab, "saved_sels"):
        tab.saved_sels = {}
    tab.saved_sels[name] = m.copy()
    studio.status(f"已存选区「{name}」（{int(m.sum())} 像素）")


def load_sel(studio, name):
    tab = studio.current()
    if tab is None:
        return
    m = getattr(tab, "saved_sels", {}).get(name)
    if m is None:
        studio.status("没有这个选区")
        return
    _set_mask(tab, m.copy(), f"已载入选区「{name}」")


class ColorRangeDialog(tk.Toplevel):
    def __init__(self, studio):
        super().__init__(studio)
        self.title("色彩范围")
        self.studio = studio
        self.resizable(False, False)
        self.color = "#808080"
        f = ttk.Frame(self, padding=12)
        f.pack()
        ttk.Label(f, text="取样颜色").grid(row=0, column=0, sticky="w")
        self.sw = tk.Canvas(f, width=36, height=24, bg=self.color, highlightthickness=1,
                            highlightbackground="#888", cursor="hand2")
        self.sw.grid(row=0, column=1, sticky="w")
        self.sw.bind("<Button-1>", lambda e: self._pick())
        ttk.Label(f, text="颜色容差").grid(row=1, column=0, sticky="w", pady=6)
        self.tol = tk.IntVar(value=40)
        ttk.Scale(f, from_=0, to=200, variable=self.tol, orient="horizontal", length=180).grid(
            row=1, column=1, sticky="w")
        btns = ttk.Frame(f)
        btns.grid(row=2, column=0, columnspan=2, sticky="e", pady=(8, 0))
        ttk.Button(btns, text="确定", command=self._ok).pack(side="left", padx=4)
        ttk.Button(btns, text="取消", command=self.destroy).pack(side="left", padx=4)
        self.transient(studio)
        self.grab_set()
        EDU.polish(self)

    def _pick(self):
        rgb, val = colorchooser.askcolor(color=self.color, parent=self)
        if val:
            self.color = val
            self.sw.configure(bg=val)

    def _ok(self):
        tab = self.studio.current()
        if tab is None:
            self.destroy()
            return
        rgb = tuple(int(self.color[i:i + 2], 16) for i in (1, 3, 5))
        arr = np.asarray(tab.img.convert("RGB")).astype(np.float32)
        d = np.abs(arr - np.array(rgb, np.float32)).max(axis=2)
        mask = d <= float(self.tol.get())
        self.destroy()
        _set_mask(tab, mask, f"色彩范围：{self.color} 容差 {self.tol.get()}（{int(mask.sum())} 像素）")


# ---------------------------------------------------------------- 视图

def view_of(tab):
    v = getattr(tab, "view", None)
    if v is None:
        v = {"rulers": False, "grid": False, "snap": False, "guides": [], "show_sel": True,
             "lock_guides": False}
        tab.view = v
    return v


def _canvas_size(tab):
    return max(tab.canvas.winfo_width(), 10), max(tab.canvas.winfo_height(), 10)


def zoom_abs(tab, scale):
    cw, ch = _canvas_size(tab)
    tab.scale = max(0.02, min(32.0, float(scale)))
    w, h = tab.psd.size
    tab.ox = (cw - w * tab.scale) // 2
    tab.oy = (ch - h * tab.scale) // 2
    tab.render()
    tab.studio.status(f"缩放 {tab.scale*100:.0f}%")


def zoom_fit(tab):
    cw, ch = _canvas_size(tab)
    w, h = tab.psd.size
    s = min((cw - 40) / w, (ch - 40) / h)
    zoom_abs(tab, s)


def redraw_overlays(tab):
    c = tab.canvas
    c.delete("ov")
    v = getattr(tab, "view", None)
    if not v or not hasattr(tab, "img"):
        return
    W, H = tab.psd.size
    s, ox, oy = tab.scale, tab.ox, tab.oy
    cw, ch = _canvas_size(tab)
    if v.get("grid"):
        step = 100
        for x in range(0, W + 1, step):
            sx = ox + x * s
            c.create_line(sx, 0, sx, ch, fill="#9fb6c9", dash=(1, 4), tags="ov")
        for y in range(0, H + 1, step):
            sy = oy + y * s
            c.create_line(0, sy, cw, sy, fill="#9fb6c9", dash=(1, 4), tags="ov")
    for (orient, pos) in v.get("guides", []):
        if orient == "h":
            sy = oy + pos * s
            c.create_line(0, sy, cw, sy, fill=GUIDE_COLOR, tags="ov")
        else:
            sx = ox + pos * s
            c.create_line(sx, 0, sx, ch, fill=GUIDE_COLOR, tags="ov")
    if v.get("rulers"):
        c.create_rectangle(0, 0, cw, 18, fill="#efefef", outline="#c8c8c8", tags="ov")
        c.create_rectangle(0, 0, 18, ch, fill="#efefef", outline="#c8c8c8", tags="ov")
        step = 100
        for x in range(0, W + 1, step):
            sx = ox + x * s
            if 18 <= sx <= cw:
                c.create_line(sx, 12, sx, 18, fill="#444", tags="ov")
                c.create_text(sx + 3, 6, text=str(x), font=("", 7), fill="#444", anchor="w", tags="ov")
        for y in range(0, H + 1, step):
            sy = oy + y * s
            if 18 <= sy <= ch:
                c.create_line(12, sy, 18, sy, fill="#444", tags="ov")
                c.create_text(6, sy + 2, text=str(y), font=("", 7), fill="#444", angle=90,
                              anchor="n", tags="ov")
    if not v.get("show_sel"):
        c.delete("selrect")


def build_view_menu(studio, bar):
    men = tk.Menu(bar, tearoff=0)
    men.add_command(label="放大", accelerator="Ctrl++",
                    command=lambda: need_tab(studio, lambda t: t.zoom(1.25)))
    men.add_command(label="缩小", accelerator="Ctrl+-",
                    command=lambda: need_tab(studio, lambda t: t.zoom(0.8)))
    men.add_command(label="按屏幕大小缩放", accelerator="Ctrl+0",
                    command=lambda: need_tab(studio, zoom_fit))
    men.add_command(label="100%", command=lambda: need_tab(studio, lambda t: zoom_abs(t, 1.0)))
    men.add_command(label="200%", command=lambda: need_tab(studio, lambda t: zoom_abs(t, 2.0)))
    men.add_separator()

    disp = tk.Menu(men, tearoff=0)
    men.add_cascade(label="显示", menu=disp)
    var_grid = tk.BooleanVar(value=False)
    var_ruler = tk.BooleanVar(value=False)
    var_sel = tk.BooleanVar(value=True)
    var_snap = tk.BooleanVar(value=False)

    def toggler(tab, key, value):
        v = view_of(tab)
        v[key] = bool(value)
        redraw_overlays(tab)
        if key == "show_sel" and value:
            EDU.redraw_selection(tab)
        tab.studio.status(f"{'显示' if value else '隐藏'} {key}")

    disp.add_checkbutton(label="网格", variable=var_grid,
                         command=lambda: need_tab(studio, lambda t: toggler(t, "grid", var_grid.get())))
    disp.add_checkbutton(label="参考线", state="disabled")
    disp.add_checkbutton(label="选区边缘", variable=var_sel,
                         command=lambda: need_tab(studio, lambda t: toggler(t, "show_sel", var_sel.get())))

    def _toggle_ruler():
        def go(t):
            v = view_of(t)
            v["rulers"] = not v["rulers"]
            var_ruler.set(v["rulers"])
            redraw_overlays(t)
            t.studio.status("显示标尺" if v["rulers"] else "隐藏标尺")
        need_tab(studio, go)

    men.add_command(label="标尺", accelerator="Ctrl+R", command=_toggle_ruler)

    guides = tk.Menu(men, tearoff=0)
    guides.add_command(label="新建参考线…", command=lambda: new_guide(studio))
    guides.add_command(label="清除参考线", command=lambda: need_tab(
        studio, lambda t: (view_of(t).__setitem__("guides", []), redraw_overlays(t))))
    guides.add_checkbutton(label="锁定参考线")
    men.add_cascade(label="参考线", menu=guides)

    gridm = tk.Menu(men, tearoff=0)
    gridm.add_command(label="显示网格", command=lambda: (
        var_grid.set(True), need_tab(studio, lambda t: toggler(t, "grid", True))))
    gridm.add_command(label="隐藏网格", command=lambda: (
        var_grid.set(False), need_tab(studio, lambda t: toggler(t, "grid", False))))
    gridm.add_command(label="对齐", command=lambda: set_snap(studio, True))
    gridm.add_command(label="不对齐", command=lambda: set_snap(studio, False))
    men.add_cascade(label="网格", menu=gridm)

    men.add_checkbutton(label="对齐", variable=var_snap, command=lambda: set_snap(studio, var_snap.get()))
    men.add_separator()
    scr = tk.Menu(men, tearoff=0)
    scr.add_command(label="标准屏幕模式", command=lambda: screen_mode(studio, 0))
    scr.add_command(label="带菜单栏的全屏模式", command=lambda: screen_mode(studio, 1))
    scr.add_command(label="全屏模式", command=lambda: screen_mode(studio, 2))
    men.add_cascade(label="屏幕模式", menu=scr)
    men._group_titles = ["缩放", "显示", "屏幕模式"]
    bar.add_cascade(label="视图", menu=men)
    return men


def set_snap(studio, on):
    def go(t):
        view_of(t)["snap"] = bool(on)
        studio.status("对齐已打开" if on else "对齐已关闭")
    need_tab(studio, go)


def new_guide(studio):
    tab = studio.current()
    if tab is None:
        return
    orient = simpledialog.askstring("新建参考线", "方向（水平 h / 垂直 v）：",
                                    initialvalue="h", parent=studio)
    if not orient:
        return
    orient = orient.strip().lower()
    orient = "h" if orient.startswith("h") else "v"
    span = tab.psd.height if orient == "h" else tab.psd.width
    pos = simpledialog.askinteger("新建参考线", f"位置（0-{span} 像素）：",
                                  initialvalue=span // 2, minvalue=0, maxvalue=span, parent=studio)
    if pos is None:
        return
    v = view_of(tab)
    if v.get("lock_guides"):
        studio.status("参考线已锁定，先解锁")
        return
    v["guides"].append((orient, int(pos)))
    redraw_overlays(tab)
    studio.status(f"新建{'水平' if orient == 'h' else '垂直'}参考线 @ {pos}px")


def screen_mode(studio, mode):
    tb = getattr(studio, "toolbox", None)
    if tb is None:
        return
    tb.screen_mode = mode
    tb._paint_screen()
    studio.status(["标准屏幕模式", "带菜单栏的全屏模式", "全屏模式"][mode])


# ---------------------------------------------------------------- 工具

class ToolOptions(tk.Toplevel):
    def __init__(self, studio):
        super().__init__(studio)
        self.title("工具选项")
        self.resizable(False, False)
        tb = studio.toolbox
        tool = tb.current_tool()
        grp = tb.groups[tb.current_gid]
        f = ttk.Frame(self, padding=14)
        f.pack()
        ttk.Label(f, text=tool["cn"], font=("", 12, "bold")).grid(row=0, column=0, sticky="w")
        ttk.Label(f, text=tool.get("tip", ""), foreground="#666", wraplength=340).grid(
            row=1, column=0, sticky="w", pady=(2, 8))
        ttk.Label(f, text="快捷键：" + (tool.get("key") or "（无）")).grid(row=2, column=0, sticky="w")
        same = "、".join(t["cn"] for t in grp)
        ttk.Label(f, text="同组工具：" + same, wraplength=340, foreground="#444").grid(
            row=3, column=0, sticky="w")
        ttk.Label(f, text="画布状态：" + ("已接" if tool.get("kind") not in (None, "none") else "占位"),
                  foreground="#444").grid(row=4, column=0, sticky="w")
        ttk.Button(f, text="关闭", command=self.destroy).grid(row=5, column=0, sticky="e", pady=(10, 0))
        self.transient(studio)


class PresetsManager(tk.Toplevel):
    def __init__(self, studio):
        super().__init__(studio)
        self.title("预设管理器")
        self.studio = studio
        self.geometry("480x320")
        EDU.polish(self)
        f = ttk.Frame(self, padding=10)
        f.pack(fill="both", expand=True)
        ttk.Label(f, text="预设类型").pack(anchor="w")
        self.kind = ttk.Combobox(f, values=["画笔", "图章图案", "图案"], state="readonly")
        self.kind.set("画笔")
        self.kind.pack(anchor="w", fill="x")
        ttk.Button(f, text="打开该预设对话框…", command=self._open).pack(anchor="w", pady=6)
        self.info = ttk.Label(f, text="", justify="left", foreground="#444")
        self.info.pack(anchor="w", pady=8)
        ttk.Button(f, text="关闭", command=self.destroy).pack(anchor="e")
        self._refresh()

    def _refresh(self):
        s = self.studio
        self.info.configure(text=f"画笔 {len(s.brushes)} 支（当前：{s.current_brush()['name']}）\n"
                                 f"图案 {len(s.patterns)} 个（当前：{s.current_pattern_name()}）\n"
                                 f"文件：~/.psdstudio_brushes.npz")

    def _open(self):
        kind = self.kind.get()
        if kind == "画笔":
            EDU.BrushDialog(self.studio)
        else:
            EDU.PatternDialog(self.studio, stamp=(kind == "图章图案"))
        self.after(600, self._refresh)


def tool_step(studio, step):
    tb = studio.toolbox
    n = len(tb.groups)
    gi = (getattr(tb, "current_gid", 0) + step) % n
    tb._select(gi, 0, notify=True)


def reset_tool(studio):
    studio.default_colors()
    studio.brush_index = 0
    studio.refresh_brush_label()
    studio.status("工具已复位（黑白 + 首支画笔）")


def build_tools_menu(studio, bar):
    men = tk.Menu(bar, tearoff=0)
    men.add_command(label="工具选项…", accelerator="选项栏",
                    command=lambda: OPT.toggle_panel(studio, "选项", True))
    men.add_separator()
    men.add_command(label="预设管理器…", command=lambda: OPT.PresetsManager(studio))
    men.add_command(label="画笔预设…", command=lambda: EDU.BrushDialog(studio))
    men.add_command(label="图章预设…", command=lambda: EDU.PatternDialog(studio, stamp=True))
    men.add_command(label="图案预设…", command=lambda: EDU.PatternDialog(studio, stamp=False))
    men.add_separator()
    men.add_command(label="上一工具", command=lambda: tool_step(studio, -1))
    men.add_command(label="下一工具", command=lambda: tool_step(studio, +1))
    men.add_separator()
    men.add_command(label="复位工具", command=lambda: reset_tool(studio))
    men.add_command(label="切换前景/背景色", accelerator="X", command=studio.swap_colors)
    men._group_titles = ["选项", "预设", "工具切换", "复位"]
    bar.add_cascade(label="工具", menu=men)
    return men


# ---------------------------------------------------------------- 窗口

def cascade_windows(studio, mode):
    wins = [w for w in studio.winfo_children()
            if isinstance(w, tk.Toplevel) and w.winfo_exists() and w.winfo_viewable()]
    if not wins:
        studio.status("没有浮动窗口可排列")
        return
    if mode == "层叠":
        for i, w in enumerate(wins):
            w.geometry(f"+{60 + i * 28}+{50 + i * 28}")
    elif mode == "平铺":
        for i, w in enumerate(wins):
            w.geometry(f"+{40 + i * 200}+{40}")
    studio.status(f"已{mode} {len(wins)} 个窗口")


def refresh_window_docs(studio):
    men = getattr(studio, "_win_doc_menu", None)
    if men is None:
        return
    men.delete(0, "end")
    docs = getattr(studio, "docs", [])
    if not docs:
        men.add_command(label="（没有打开的文档）", state="disabled")
        return
    cur = studio.current()
    for i, tab in enumerate(docs):
        label = f"{i + 1}. {tab.title()}"
        men.add_command(label=("✓ " if tab is cur else "　 ") + label,
                        command=lambda t=tab: studio.nb.select(t))


def panel_entries(studio):
    """当前真正注册到停靠系统里的面板：(显示名, 是否可见)。"""
    out = []
    docks = getattr(studio, "docks", None)
    if docks is None:
        return out
    for p in docks.panels.values():
        out.append((p.full_title or p.key, not p.hidden))
    return out


def refresh_panel_menu(studio):
    """窗口 ▸ 面板：按真实面板重建勾选项（含工具/图层/信息/路径/画笔预设）。"""
    men = getattr(studio, "_panel_menu", None)
    if men is None:
        return
    try:
        men.delete(0, "end")
    except Exception:
        return
    studio._panel_vars = {}
    opts = getattr(studio, "options", None)
    on = True
    try:
        on = bool(opts.winfo_ismapped()) if opts is not None else True
    except Exception:
        on = True
    var = tk.BooleanVar(value=on)
    studio._panel_vars["选项"] = var
    men.add_checkbutton(label="选项", variable=var,
                        command=lambda v=var: OPT.toggle_panel(studio, "选项", v.get()))
    men.add_separator()
    done = {"工具", "图层", "信息"}
    for label, vis in panel_entries(studio):
        done.add(label)
        var = tk.BooleanVar(value=vis)
        studio._panel_vars[label] = var
        men.add_checkbutton(label=label, variable=var,
                            command=lambda n=label, v=var: OPT.toggle_panel(studio, n, v.get()))
    rest = [n for n in OPT.PANELS_STUB if n not in done]
    if rest:
        men.add_separator()
        for name in rest:
            men.add_command(label=name + "（未实现）", state="disabled")


def build_window_menu(studio, bar):
    men = tk.Menu(bar, tearoff=0)
    arr = tk.Menu(men, tearoff=0)
    arr.add_command(label="层叠", command=lambda: OPT.arrange(studio, "层叠"))
    arr.add_command(label="水平平铺", command=lambda: OPT.arrange(studio, "水平平铺"))
    arr.add_command(label="垂直平铺", command=lambda: OPT.arrange(studio, "垂直平铺"))
    arr.add_command(label="在窗口中浮动", command=lambda: OPT.arrange(studio, "浮动"))
    arr.add_command(label="全部合并", command=lambda: studio.status("多文档都已在选项卡里，无需合并"))
    men.add_cascade(label="排列", menu=arr)

    ws = tk.Menu(men, tearoff=0)
    for name in ("基本", "绘画", "摄影", "3D"):
        ws.add_command(label=name, command=lambda n=name: OPT.workspace(studio, n))
    men.add_cascade(label="工作区", menu=ws)
    men.add_separator()

    docs = tk.Menu(men, tearoff=0)
    men.add_cascade(label="文档", menu=docs)
    studio._win_doc_menu = docs
    docs.add_command(label="（没有打开的文档）", state="disabled")

    theme, _tv = OPT.build_tab_theme_menu(studio, men)
    men.add_cascade(label="选项卡主题", menu=theme)

    men.add_separator()
    panels = tk.Menu(men, tearoff=0)
    studio._panel_menu = panels
    studio._panel_vars = {}
    refresh_panel_menu(studio)
    try:                       # 每次拉开菜单都按当时真实注册的面板重建
        panels.configure(postcommand=lambda: refresh_panel_menu(studio))
    except Exception:
        pass
    men.add_cascade(label="面板", menu=panels)
    men._group_titles = ["排列与工作区", "文档与主题", "面板"]
    bar.add_cascade(label="窗口", menu=men)
    return men
