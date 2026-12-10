#!/usr/bin/env python3
"""psddock —— Photoshop 式面板自动停靠系统

· 每块面板有自绘标题条（抓手 ⣿ / 标题 / 自动隐藏 / 折叠）
· 拖标题条：靠近窗口左、右、下边缘时高亮吸附区，松手自动停靠
· 拖到窗口外松手：抽成独立浮窗（wm manage），再拖回来自动并回面板区
· 停靠后按「工具 / 图层 / 信息」顺序重排，窗口变窄自动收成竖条（点一下展开）
· 布局（区域 / 顺序 / 折叠 / 自动隐藏）写进设置，下次启动原样恢复
"""
import re
import tkinter as tk
from tkinter import ttk

import psdconfig as CFG


# 停靠区识别带（像素）
BAND_LEFT = 110
BAND_RIGHT = 110
BAND_BOTTOM = 80

# 折叠后的窄条宽度
RAIL = 26

# 面板组标签条高度
TAB_H = 24


class DockPanel(tk.Frame):
    """一块可停靠面板 = 标题条 + 内容区。内容控件由调用方塞进 self.body。"""

    HDR = 22

    def __init__(self, mgr, key, title, width=300, zone="left"):
        super().__init__(mgr.work, bg=mgr.bg, bd=0, highlightthickness=0)
        self.mgr = mgr
        self.key = key
        self.full_title = title
        self.full_width = width
        self.zone = zone
        self.group = 'col_%s' % key
        self.collapsed = False
        self.autohide = False
        self.floating = False
        self.hidden = False
        self.auto_collapsed = False
        self.tabbed = False
        self._transient = False
        self.float_geo = None
        self._drag = None

        self.hdr = tk.Frame(self, bg=mgr.hdr_bg, height=self.HDR, bd=0,
                            highlightthickness=0, cursor="hand2")
        self.hdr.pack(side="top", fill="x")
        self.hdr.pack_propagate(False)
        self.grip = tk.Label(self.hdr, text="⣿", bg=mgr.hdr_bg, fg=mgr.hdr_fg,
                             font=("", 9), cursor="fleur", padx=2)
        self.grip.pack(side="left")
        self.title_lb = tk.Label(self.hdr, text=title, bg=mgr.hdr_bg, fg=mgr.hdr_fg,
                                 font=("", 9, "bold"), anchor="w", cursor="hand2")
        self.title_lb.pack(side="left", padx=(2, 0))
        self.b_menu = tk.Label(self.hdr, text="≡", bg=mgr.hdr_bg, fg=mgr.hdr_fg,
                               font=("", 10), padx=5, cursor="hand2")
        self.b_menu.pack(side="right")
        self.b_menu.bind("<Button-1>", lambda e: self.popup_menu(e.x_root, e.y_root))
        self.b_pin = tk.Label(self.hdr, text="◫", bg=mgr.hdr_bg, fg=mgr.hdr_fg,
                              font=("", 9), padx=4, cursor="hand2")
        self.b_pin.pack(side="right")
        self.b_col = tk.Label(self.hdr, text="▾", bg=mgr.hdr_bg, fg=mgr.hdr_fg,
                              font=("", 9), padx=4, cursor="hand2")
        self.b_col.pack(side="right")
        self.b_pin.bind("<Button-1>", lambda e: self.toggle_autohide())
        self.b_col.bind("<Button-1>", lambda e: self.toggle_collapse())
        for w in (self.hdr, self.grip, self.title_lb):
            w.bind("<ButtonPress-1>", self._press)
            w.bind("<Double-Button-1>", lambda e: self.toggle_collapse())
        self.bind("<Enter>", lambda e: self._hover(True), add="+")
        self.bind("<Leave>", lambda e: self._hover(False), add="+")

        self.body = tk.Frame(self, bg=mgr.bg, bd=0, highlightthickness=0)
        self.body.pack(fill="both", expand=True)

    # ---------- wm 助手（Frame 不是 Toplevel，没有 geometry 方法） ----------
    def wm_geometry(self, spec=None):
        try:
            if spec is None:
                return self.tk.call("wm", "geometry", self._w)
            self.tk.call("wm", "geometry", self._w, spec)
            return spec
        except Exception:
            return None

    # ---------- 外观 ----------
    def set_theme(self, bg, hdr_bg, hdr_fg, line):
        try:
            self.configure(bg=bg)
            self.body.configure(bg=bg)
            for w in (self.hdr, self.grip, self.title_lb, self.b_pin, self.b_col, self.b_menu):
                w.configure(bg=hdr_bg)
            self.grip.configure(fg=line)
            self.title_lb.configure(fg=hdr_fg)
            self.b_pin.configure(fg=hdr_fg)
            self.b_col.configure(fg=hdr_fg)
            self.b_menu.configure(fg=hdr_fg)
        except Exception:
            pass

    def _hover(self, on):
        if not self.autohide:
            return
        if on and self.collapsed:
            self.expand(transient=True)
        elif (not on) and self._transient and not self.collapsed:
            self._transient = False
            self.collapsed = True
            self.apply_layout()
            self.mgr.relayout()

    # ---------- 折叠 / 自动隐藏 ----------
    def toggle_collapse(self):
        self._transient = False
        self.collapsed = not self.collapsed
        self.auto_collapsed = False
        self.apply_layout()
        self.mgr.relayout()
        self.mgr.save_layout()

    def toggle_autohide(self):
        self.autohide = not self.autohide
        self.b_pin.configure(fg=self.mgr.accent if self.autohide else self.mgr.hdr_fg)
        if self.autohide and not self.collapsed:
            self.collapsed = True
            self.apply_layout()
            self.mgr.relayout()
        self.mgr.save_layout()

    def expand(self, transient=False):
        self._transient = bool(transient)
        self.collapsed = False
        self.apply_layout(transient=transient)
        self.mgr.relayout()

    def apply_layout(self, transient=False):
        side = self.zone in ("left", "right")
        if self.collapsed:
            self.body.pack_forget()
            self.hdr.pack_forget()
            self.hdr.pack(fill="both", expand=True)
            self.title_lb.configure(text="\n".join(self.full_title), anchor="center", padx=0)
            self.grip.pack_forget()
            self.b_pin.pack_forget()
            self.b_col.pack_forget()
            self.b_menu.pack_forget()
            self.title_lb.pack(fill="both", expand=True)
            if not self.autohide:
                self.b_col.pack(side="bottom")
                self.b_pin.pack(side="bottom")
                self.b_menu.pack(side="bottom")
        else:
            self.title_lb.pack_forget()
            self.grip.pack_forget()
            self.body.pack_forget()
            self.hdr.pack_forget()
            self.hdr.pack(side="top", fill="x")
            self.grip.pack(side="left")
            self.title_lb.pack(side="left", padx=(2, 0))
            self.title_lb.configure(text=self.full_title, anchor="w", padx=0)
            self.b_pin.pack(side="right")
            self.b_col.pack(side="right")
            self.b_menu.pack(side="right")
            self.body.pack(fill="both", expand=True)
            if side:
                pass
        self.b_col.configure(text="▸" if self.collapsed else "▾")
        if getattr(self, "tabbed", False):
            self.hdr.pack_forget()          # 并进标签组后标题交给组标签条

    # ---------- 面板上下文菜单 ----------
    def _menu_style(self):
        dark = self.mgr.dark
        return dict(tearoff=0, bd=0, relief="flat",
                    bg="#2D2D2D" if dark else "#FFFFFF",
                    fg="#D4D4D4" if dark else "#1F1F1F",
                    activebackground=self.mgr.accent, activeforeground="#FFFFFF",
                    selectcolor="#2D2D2D" if dark else "#FFFFFF")

    def popup_menu(self, x, y):
        m = self._build_menu()
        try:
            m.tk_popup(x, y)
        finally:
            try:
                m.grab_release()
            except Exception:
                pass
        self._menu = m

    def _build_menu(self):
        st = self.studio if hasattr(self, "studio") else self.mgr.studio
        m = tk.Menu(self, **self._menu_style())
        m.add_command(label="浮动面板", command=lambda: self.mgr.float_panel(self))
        sub = tk.Menu(m, **self._menu_style())
        for cap, z in (("停靠到左侧", "left"), ("停靠到右侧", "right"), ("停靠到底部", "bottom")):
            sub.add_command(label=cap, command=lambda zz=z: self.mgr.dock(self, zz))
        m.add_cascade(label="停靠到", menu=sub)
        m.add_separator()
        m.add_command(label="展开面板" if self.collapsed else "折叠为图标条",
                      command=self.toggle_collapse)
        m.add_command(label=("取消自动隐藏" if self.autohide else "自动隐藏（钉成竖条）"),
                      command=self.toggle_autohide)
        m.add_command(label="复位到默认（左侧）", command=self._reset)
        self._panel_menu_items(m, st)
        m.add_separator()
        m.add_command(label="关闭面板", command=self._hide)
        return m

    def _reset(self):
        self.autohide = False
        self._transient = False
        self.collapsed = False
        self.hidden = False
        self.b_pin.configure(fg=self.mgr.hdr_fg)
        self.mgr.dock(self, "left")
        self.apply_layout()

    def _hide(self):
        self.hidden = True
        self.mgr.relayout()
        self.mgr.studio.status("「%s」已收起，从「视图」菜单里能再打开" % self.full_title)

    def _panel_menu_items(self, m, st):
        """每块面板自己的那几项，学着 PS 面板菜单来。"""
        if self.key == "tools":
            m.add_separator()
            m.add_command(label="复位工具箱", command=self._reset_tools)
            m.add_command(label="刷新选项栏", command=lambda: getattr(st, "refresh_options", lambda: None)())
        elif self.key == "layers":
            m.add_separator()
            m.add_command(label="展开全部组", command=lambda: self._groups(True))
            m.add_command(label="折叠全部组", command=lambda: self._groups(False))
            m.add_command(label="刷新图层", command=self._refresh_layers)
        elif self.key == "info":
            m.add_separator()
            sub = tk.Menu(m, **self._menu_style())
            for u in ("像素", "英寸", "厘米", "毫米"):
                sub.add_command(label=u, command=lambda uu=u: self._set_unit(uu))
            m.add_cascade(label="标尺单位", menu=sub)
            m.add_command(label="显示十六进制色值", command=self._toggle_hex)
            m.add_command(label="立即刷新", command=lambda: getattr(st, "info_panel", None) and st.info_panel.refresh())

    def _reset_tools(self):
        try:
            self.mgr.studio.toolbox._select(0, 0)
            self.mgr.studio.status("工具箱已复位到第一个工具")
        except Exception as e:
            self.mgr.studio.status("复位失败：%s" % e)

    def _groups(self, expand):
        lp = getattr(self.mgr.studio, "layer_panel", None)
        if lp is None:
            return
        try:
            lp.collapsed.clear() if expand else lp.collapse_all()
            tab = getattr(lp, "tab", None)
            if tab is not None:
                tab.refresh()
            self.mgr.studio.status("图层组已%s" % ("全部展开" if expand else "全部折叠"))
        except Exception as e:
            self.mgr.studio.status("操作失败：%s" % e)

    def _refresh_layers(self):
        tab = getattr(self.mgr.studio, "_active_tab", lambda: None)()
        if tab is None:
            return
        tab.refresh()
        self.mgr.studio.status("图层面板已刷新")

    def _set_unit(self, unit):
        st = self.mgr.studio
        st._unit = unit
        try:
            st.status("标尺单位：%s" % unit)
            if st.info_panel:
                st.info_panel.refresh()
        except Exception:
            pass

    def _toggle_hex(self):
        st = self.mgr.studio
        st._status_hex = not getattr(st, "_status_hex", True)
        st.status("状态栏十六进制色值：%s" % ("开" if st._status_hex else "关"))

    # ---------- 拖拽 ----------
    def _press(self, e):
        if e.num == 1:
            self._drag = {"sx": e.x_root, "sy": e.y_root, "moved": False,
                          "wx": self.winfo_rootx(), "wy": self.winfo_rooty()}
            if self.floating:
                self._drag["fx"] = self.winfo_x()
                self._drag["fy"] = self.winfo_y()
                self._drag["fw"] = self.winfo_width()
                self._drag["fh"] = self.winfo_height()
            self.mgr.begin_drag(self)
        return "break"

    def _motion(self, e):
        d = self._drag
        if not d:
            return
        dx, dy = e.x_root - d["sx"], e.y_root - d["sy"]
        if not d["moved"] and abs(dx) + abs(dy) > 10:
            d["moved"] = True
        if not d["moved"]:
            return
        if self.floating:
            if getattr(self.mgr, "FLOAT_INWIN", False):
                self.place(x=d["fx"] + dx, y=d["fy"] + dy,
                           width=self.winfo_width(), height=self.winfo_height())
                try:
                    self.lift()
                except Exception:
                    pass
            else:
                self.wm_geometry("+%d+%d" % (d["fx"] + dx, d["fy"] + dy))
        else:
            self.mgr.drag_hint(e.x_root, e.y_root)

    def _release(self, e):
        d, self._drag = self._drag, None
        self.mgr.end_drag(e.x_root, e.y_root, dragged=bool(d and d["moved"]))


class InfoPanel(tk.Frame):
    """信息面板：文档尺寸 / 缩放 / 光标坐标 / 图层数 / 选区。宽时横排三列，窄时竖排。"""

    ROWS = (("doc", "文档"), ("size", "画布"), ("zoom", "缩放"),
            ("cursor", "光标"), ("layers", "图层"), ("sel", "选区"))

    def __init__(self, master, studio):
        super().__init__(master, bd=0, highlightthickness=0)
        self.studio = studio
        self.vars = {}
        self._caps = {}
        self._vals = {}
        self._bg = None
        self._cols = 1
        for k, cap in self.ROWS:
            self._caps[k] = tk.Label(self, text=cap, anchor="w", font=("", 9))
            v = tk.StringVar(value="—")
            self.vars[k] = v
            self._vals[k] = tk.Label(self, textvariable=v, anchor="w", font=("", 9))
        self.bind("<Configure>", self._on_resize, add="+")
        self._apply_bg(self.master.cget("bg"))
        self._layout(1)
        self._job = None
        self.poll()

    def _on_resize(self, e=None):
        cols = 3 if self.winfo_width() >= 620 else 1
        if cols != self._cols:
            self._layout(cols)

    def _layout(self, cols):
        self._cols = cols
        for i, (k, _cap) in enumerate(self.ROWS):
            r, c = divmod(i, cols)
            self._caps[k].grid(row=r, column=c * 2, sticky="w", padx=(10, 3), pady=(3 if c == 0 else 1))
            self._vals[k].grid(row=r, column=c * 2 + 1, sticky="we", padx=(0, 14), pady=(3 if c == 0 else 1))
        for c in range(cols):
            self.columnconfigure(c * 2 + 1, weight=1)

    def set_bg(self, bg, fg=None):
        self._apply_bg(bg, fg)

    def _apply_bg(self, bg, fg=None):
        self._bg = bg
        self.configure(bg=bg)
        for w in list(self._caps.values()) + list(self._vals.values()):
            w.configure(bg=bg)
            if fg:
                w.configure(fg=fg)

    def poll(self):
        try:
            self.refresh()
        except Exception:
            pass
        try:
            self._job = self.after(800, self.poll)
        except Exception:
            self._job = None

    def stop(self):
        if self._job:
            try:
                self.after_cancel(self._job)
            except Exception:
                pass
            self._job = None

    def refresh(self):
        try:                                  # 面板底色变了（深色模式）就跟着刷
            bg = self.master.cget("bg")
            if bg != self._bg:
                self._apply_bg(bg)
        except Exception:
            pass
        st = self.studio
        tab = getattr(st, "_active_tab", lambda: None)()
        if tab is None:
            for k in self.vars:
                self.vars[k].set("—")
            return
        name = getattr(tab, "title", lambda: "")() or ""
        self.vars["doc"].set(name)
        try:
            self.vars["size"].set("%d × %d" % (tab.psd.width, tab.psd.height))
        except Exception:
            self.vars["size"].set("—")
        self.vars["zoom"].set("%d%%" % round(getattr(tab, "scale", 1.0) * 100))
        cur = getattr(tab, "_last_cursor", None)
        unit = getattr(st, "_unit", "像素")
        k = {"像素": 1.0, "英寸": 1 / 96.0, "厘米": 2.54 / 96.0, "毫米": 25.4 / 96.0}.get(unit, 1.0)
        if cur:
            if unit == "像素":
                self.vars["cursor"].set("%d, %d" % cur)
            else:
                self.vars["cursor"].set("%.2f, %.2f %s" % (cur[0] * k, cur[1] * k, unit))
        else:
            self.vars["cursor"].set("—")
        try:
            self.vars["layers"].set(str(len(tab.psd)))
        except Exception:
            self.vars["layers"].set("—")
        sel = getattr(tab, "sel", None)
        if sel:
            x0, y0, x1, y1 = sel
            self.vars["sel"].set("%d,%d – %d,%d  (%d×%d)" %
                                 (x0, y0, x1, y1, abs(x1 - x0), abs(y1 - y0)))
        else:
            self.vars["sel"].set("无")


class DockManager:
    """面板停靠：按鼠标落点命中面板/面板组，决定插到哪一列、哪一行；同组共享一列竖向堆叠。"""

    HDR_H = 22

    def __init__(self, studio, work=None):
        self.studio = studio
        self.work = work or studio
        self.panels = {}
        self.order = {"left": [], "right": [], "bottom": []}
        self.drag_panel = None
        self._gb = False
        self._line = None
        self.TAB_H = TAB_H
        self.active = {}          # 组 -> 当前显示的面板 key
        self._cells = {}          # (zone, group) -> 组矩形
        self._tab_frames = {}
        self._tab_sig = {}
        self._tab_labels = {}
        self._cfg_ready = False
        self.accent = "#3B82F6"
        self.dark = False
        self.bg = "#F3F3F3"
        self.hdr_bg = "#E8E8E8"
        self.hdr_fg = "#1F1F1F"
        self.line = "#8A8A8A"
        self._splits = {}
        self._sp = None
        self._auto_job = None
        self._save_job = None
        self._relayout_job = None
        try:
            self.work.bind("<Configure>", self._on_work_configure, add="+")
        except Exception:
            pass

    # ---------- 面板创建 ----------
    def _bind_global(self):
        """全局鼠标绑定只挂一次；每块面板各挂一遍会让右键被响应 N 次（看起来像连点）。"""
        if getattr(self, "_gb", False):
            return
        self._gb = True
        self.studio.bind_all("<Button-3>", self._on_context, add="+")
        self.studio.bind_all("<B1-Motion>", self._on_motion, add="+")
        self.studio.bind_all("<ButtonRelease-1>", self._on_release, add="+")

    def add_panel(self, key, title, width=300, zone="left", order=None, compact=False):
        p = DockPanel(self, key, title, width=width, zone=zone)
        if compact:
            p.title_lb.configure(text="")
            p.full_title = title
        self._bind_global()
        self.panels[key] = p
        self.order.setdefault(zone, [])
        if order is None or order >= len(self.order[zone]):
            self.order[zone].append(p)
        else:
            self.order[zone].insert(order, p)
        return p

    def body_for(self, key):
        return self.panels[key].body

    def _on_context(self, e):
        w = ""
        try:
            w = str(e.widget)
        except Exception:
            return
        for p in self.panels.values():
            base = str(p)
            if w == base or w.startswith(base + "."):
                p.popup_menu(e.x_root, e.y_root)
                return "break"

    def _on_motion(self, e):
        for p in self.panels.values():
            if p._drag:
                p._motion(e)

    def _on_release(self, e):
        for p in self.panels.values():
            if p._drag:
                p._release(e)

    # ---------- 排版 ----------
    def _visible(self, zone):
        # 同一块面板只允许出现在自己 zone 的列表里；顺手纠正历史配置留下的重复挂载
        for z, seq in self.order.items():
            for p in list(seq):
                if z != p.zone and p in seq:
                    seq.remove(p)
        return [p for p in self.order.get(zone, []) if not p.floating and not p.hidden]

    def _order_columns(self, zone, seen=None):
        """按 order 原始顺序出列：同 group 合成一列（标签页），跨区重复的丢掉。"""
        cols, idx = [], {}
        for p in self.order.get(zone, []):
            if p.floating or p.hidden:
                continue
            if seen is not None:
                if p.key in seen:
                    continue
                seen.add(p.key)
            g = p.group or p.key
            if g not in idx:
                idx[g] = len(cols)
                cols.append((g, []))
            cols[idx[g]][1].append(p)
        return cols

    def _columns(self, zone):
        seq = self._visible(zone)
        cols, idx = [], {}
        for p in seq:
            g = p.group or p.key
            if g not in idx:
                idx[g] = len(cols)
                cols.append((g, []))
            cols[idx[g]][1].append(p)
        return cols

    def _col_width(self, members):
        vis = [p for p in members if not p.collapsed]
        if not vis:
            return RAIL
        return max(RAIL, max(int(getattr(p, "full_width", 300)) for p in vis))

    def relayout(self):
        try:
            self.work.update_idletasks()
        except Exception:
            pass
        W, H = self.work.winfo_width(), self.work.winfo_height()
        if W <= 2 or H <= 2:
            try:
                self.studio.after(40, self.relayout)
            except Exception:
                pass
            return
        self._cells = {}
        bottom = self._visible("bottom")
        band = max([getattr(p, "dock_height", 190) for p in bottom] or [0])
        band = min(band, max(int(H * 0.62), 40)) if band else 0
        self._dbg = (W, H, band, [(p.key, getattr(p, "dock_height", None)) for p in bottom])
        Hh = max(H - band, 40)

        # 按 order 里的真实顺序排，拖动改顺序/并组才生效；本区列宽按面板 full_width 走
        seen = set()
        left_cols = self._order_columns("left", seen)
        right_cols = self._order_columns("right", seen)
        x = 0
        left_w = 0
        for g, ms in left_cols:
            w = self._col_width(ms)
            self._place_group("left", g, ms, x, 0, w, H)
            x += w
            left_w = x
        total_r = sum(self._col_width(ms) for _g, ms in right_cols)
        x = max(W - total_r, 0)
        for g, ms in right_cols:
            w = self._col_width(ms)
            self._place_group("right", g, ms, x, 0, w, Hh)
            x += w
        right_w = total_r
        nb = getattr(self.studio, "nb", None)
        if nb is not None:
            nb.place(x=left_w, y=0, width=max(W - left_w - right_w, 1), height=Hh)
        if bottom:
            cols = self._order_columns("bottom", seen)
            y = max(H - band, 0)
            gap = 0
            for g, ms in cols:
                w = sum(1 for _ in ms) and (W - gap) if len(cols) == 1 else (W // max(len(cols), 1))
                self._place_group("bottom", g, ms, gap, y, max(w, 40), band)
                gap += w
        for gid in list(self._tab_frames):
            if not any(k[1] == gid for k in self._cells):
                self._hide_tabs(gid)
        for p in self.panels.values():
            if p.hidden:
                try:
                    p.place_forget()
                except Exception:
                    pass
                continue
            if p.floating:
                if self.FLOAT_INWIN and p.float_geo:
                    self._place_float(p, *self._geo_tuple(p.float_geo))
                else:
                    try:
                        p.place_forget()
                    except Exception:
                        pass
        self._place_splitters(W, H, band, left_w, right_w)

    # ---------- 面板尺寸拖拽（Adobe 那样直接拖面板边改变大小） ----------
    def _last_key(self, zone):
        cols = self._columns(zone)
        if not cols:
            return None
        g, members = cols[-1] if zone != "bottom" else cols[0]
        act = self._active_panel(g, members)
        return act.key

    def _splitter(self, name, x, y, w, h, zone):
        key = self._last_key(zone)
        if key is None:
            fr = self._splits.get(name)
            if fr is not None:
                fr.place_forget()
            return
        fr = self._splits.get(name)
        if fr is None:
            fr = tk.Frame(self.work, bg=self.bg, bd=0, highlightthickness=0)
            self._splits[name] = fr
            fr.bind("<Button-1>", lambda e, z=zone: self._split_start(e, z))
            fr.bind("<B1-Motion>", self._split_move)
        fr.configure(cursor=("sb_v_double_arrow" if zone == "bottom" else "sb_h_double_arrow"))
        fr.place(x=max(x, 0), y=max(y, 0), width=max(w, 2), height=max(h, 2))
        try:
            fr.lift()
        except Exception:
            pass

    def _place_splitters(self, W, H, band, left_w, right_w):
        if left_w > 0:
            key = self._last_key("left")
            if key:
                h = H if self.panels[key].zone == "left" else H
                self._splitter("left", left_w - 1, 0, 3, H, "left")
        if right_w > 0:
            self._splitter("right", W - right_w - 1, 0, 3, max(H - band, 40), "right")
        if band > 0:
            self._splitter("bottom", left_w, H - band - 1,
                           max(W - left_w - right_w, 10), 3, "bottom")

    def _split_start(self, e, zone):
        key = self._last_key(zone)
        if key is None:
            self._sp = None
            return
        p = self.panels[key]
        base = int(getattr(p, "dock_height" if zone == "bottom" else "full_width", 300))
        self._sp = (zone, key, e.x_root, e.y_root, base)

    def _split_move(self, e):
        sp = getattr(self, "_sp", None)
        if not sp:
            return
        zone, key, x0, y0, base = sp
        p = self.panels.get(key)
        if p is None:
            return
        if zone == "left":
            p.full_width = max(120, min(int(base + (e.x_root - x0)), 600))
        elif zone == "right":
            p.full_width = max(120, min(int(base - (e.x_root - x0)), 600))
        else:
            p.dock_height = max(80, min(int(base - (e.y_root - y0)), 500))
        self.relayout()

    def _layout_zone(self, zone, W, H, band):
        cols = self._columns(zone)
        total = sum(self._col_width(m) for _g, m in cols)
        x = 0 if zone == "left" else max(W - total, 0)
        try:
            H = max(self.work.winfo_height(), 40)
        except Exception:
            pass
        hmax = max(H - band, 40)
        for g, members in cols:
            w = self._col_width(members)
            hh = H if (zone == "left" and g == "col_tools") else hmax
            self._place_group(zone, g, members, x, 0, w, hh)
            x += w
        return total

    def _col_width(self, members):
        vis = [p for p in members if not p.collapsed]
        if not vis:
            return RAIL
        return max(RAIL, max(int(getattr(p, "full_width", 300)) for p in vis))

    def _active_panel(self, gid, members):
        key = self.active.get(gid)
        for p in members:
            if p.key == key and not p.hidden:
                return p
        for p in members:
            if not p.hidden:
                self.active[gid] = p.key
                return p
        return members[0]

    def _place_group(self, zone, gid, members, x, y, w, h):
        """一个面板组：1 块 = 普通面板；多块 = 顶部标签条 + 只显示当前页。"""
        act = self._active_panel(gid, members)
        vis = [p for p in members if not p.hidden]
        tabbed = len(vis) > 1 and not act.collapsed
        self._cells[(zone, gid)] = (x, y, w, h)
        for p in members:
            if p is act:
                continue
            p.tabbed = False
            try:
                p.place_forget()
            except Exception:
                pass
        act.zone = zone
        act.tabbed = bool(tabbed)
        if act.collapsed:
            act.place(x=x, y=y, width=min(w, RAIL), height=h)
            act.apply_layout()
            self._hide_tabs(gid)
            return
        if tabbed:
            act.place(x=x, y=y + self.TAB_H, width=w, height=max(h - self.TAB_H, 40))
            act.apply_layout()
            self._place_tabs(gid, vis, x, y, w)
        else:
            act.place(x=x, y=y, width=w, height=h)
            act.apply_layout()
            self._hide_tabs(gid)

    def _hide_tabs(self, gid):
        fr = self._tab_frames.get(gid)
        if fr is not None:
            try:
                fr.place_forget()
            except Exception:
                pass

    def _place_tabs(self, gid, members, x, y, w):
        fr = self._tab_frames.get(gid)
        if fr is None:
            fr = tk.Frame(self.work, bd=0, highlightthickness=0)
            self._tab_frames[gid] = fr
            self._tab_sig[gid] = None
        try:
            fr.configure(bg=self.hdr_bg)
            fr.place(x=x, y=y, width=w, height=self.TAB_H)
        except Exception:
            return
        sig = tuple(p.key for p in members)
        if self._tab_sig.get(gid) != sig:
            for ch in fr.winfo_children():
                try:
                    ch.destroy()
                except Exception:
                    pass
            for k in [k for k in self._tab_labels if k[0] == gid]:
                self._tab_labels.pop(k, None)
            for p in members:
                lb = tk.Label(fr, text=p.full_title, font=("", 9, "bold"),
                              padx=10, anchor="w", cursor="hand2", bd=0)
                lb.pack(side="left", fill="y")
                lb.bind("<ButtonPress-1>", lambda e, pp=p, gg=gid: self._tab_press(e, pp, gg))
                lb.bind("<Button-3>", lambda e, pp=p: pp.popup_menu(e.x_root, e.y_root))
                self._tab_labels[(gid, p.key)] = lb
            self._tab_sig[gid] = sig
        for p in members:
            lb = self._tab_labels.get((gid, p.key))
            if lb is None:
                continue
            on = (p.key == self.active.get(gid))
            try:
                lb.configure(bg=(self.bg if on else self.hdr_bg),
                             fg=(self.hdr_fg if on else self.line),
                             highlightthickness=0 if not on else 1,
                             highlightbackground=self.accent)
            except Exception:
                pass
        try:
            fr.lift()
        except Exception:
            pass

    def _tab_press(self, e, panel, gid):
        try:
            self.active[gid] = panel.key
        except Exception:
            pass
        panel._press(e)                     # 复用面板的拖拽手势
        self.relayout()
        self.save_layout()

    def _layout_bottom(self, bottom, x0, W, H, band):
        cols = self._columns("bottom")
        if not cols:
            return
        # 以工作区"当前真实高度"为准，保证底边严丝合缝（不留一条窗底色）
        try:
            H = max(self.work.winfo_height(), 40)
        except Exception:
            pass
        band = max(min(int(band), H), 40)
        y = max(H - band, 0)
        if len(cols) == 1:
            ws = [W]
        else:
            pref = [self._col_width(m) for _g, m in cols]
            scale = W / max(sum(pref), 1)
            ws = [max(int(v * scale), RAIL) for v in pref]
        W = max(W, 1)
        x = x0
        for (g, members), w in zip(cols, ws):
            self._place_group("bottom", g, members, x, y, w, max(H - y, 40))
            x += w

    # ---------- 停靠 / 浮窗 ----------
    def dock(self, panel, zone="left", group=None, index=None, col=None):
        for _z, seq in self.order.items():
            if panel in seq:
                seq.remove(panel)
        if group is not None:
            # 组只能活在一个区：并进别处的组时，跟着那个组所在的区走，
            # 否则同一个组 id 会在左右/下方各出现一份，标签条和 _cells 全串在一起
            for q in self.panels.values():
                if q is panel:
                    continue
                if (q.group or q.key) == group and q.zone in self.order:
                    zone = q.zone
                    break
        if zone not in self.order:
            zone = "left"
        seq = self.order[zone]
        panel.zone = zone
        if panel.floating:
            self._unfloat(panel)
        panel.float_geo = None
        if group is None:
            base = 'col_%s' % panel.key
            gid, n = base, 1
            while any((q.group or q.key) == gid
                      for seq in self.order.values() for q in seq if q is not panel):
                n += 1
                gid = '%s#%d' % (base, n)
            panel.group = gid
            self.active[panel.group] = panel.key
            if col is None:
                seq.append(panel)
            else:
                cols = []
                for q in seq:
                    g = q.group or q.key
                    if not cols or cols[-1][0] != g:
                        cols.append((g, []))
                    cols[-1][1].append(q)
                if col >= len(cols):
                    seq.append(panel)
                else:
                    seq.insert(seq.index(cols[col][1][0]), panel)
        else:
            panel.group = group
            members = [q for q in seq if (q.group or q.key) == group]
            if index is not None and 0 <= index < len(members):
                seq.insert(seq.index(members[index]), panel)   # 按落点插进组内顺序
            else:
                seq.append(panel)           # 组里按标签顺序追加
            self.active[group] = panel.key  # 新并进来的这页成为当前页
        panel.collapsed = panel.autohide
        self.relayout()
        self.panel_placed(panel)
        self.save_layout()

    def panel_placed(self, panel):
        if getattr(panel, "key", "") == "layers":
            try:
                self.studio.layer_panel.rebuild
            except Exception:
                pass

    def _geo_tuple(self, geo):
        m = re.match(r"(\d+)x(\d+)([+-]\d+)([+-]\d+)", str(geo or ""))
        if not m:
            return None
        g = m.groups()
        return int(g[2]), int(g[3]), int(g[0]), int(g[1])

    def _clamp_float(self, x, y, w, h):
        """浮窗不许跑出工作区：先夹尺寸，再夹位置。"""
        try:
            wx, wy = self.work.winfo_rootx(), self.work.winfo_rooty()
            ww, wh = self.work.winfo_width(), self.work.winfo_height()
        except Exception:
            return x, y, w, h
        w = max(min(w, max(ww - 8, 120)), 120)
        h = max(min(h, max(wh - 8, 120)), 120)
        x = max(wx, min(x, wx + max(ww - w, 0)))
        y = max(wy, min(y, wy + max(wh - h, 0)))
        return x, y, w, h

    FLOAT_INWIN = True   # 主窗是 override-redirect 全屏窗，OS 级浮窗永远被压在它下面，
                         # 所以浮窗改成主窗内的浮层：看得见、能拖、能改大小、松手还能并回。

    def _place_float(self, panel, x, y, w, h):
        try:
            wx, wy = self.work.winfo_rootx(), self.work.winfo_rooty()
            panel.place(x=int(x) - wx, y=int(y) - wy, width=int(w), height=int(h))
            panel.lift()
        except Exception:
            pass

    def float_panel(self, panel, x=None, y=None, w=None, h=380):
        try:
            try:
                panel.place_forget()
            except Exception:
                pass
            panel.floating = True
            panel.tabbed = False
            x = x if x is not None else self.studio.winfo_pointerx() - 40
            y = y if y is not None else self.studio.winfo_pointery() - 10
            if w is None:
                w = int(getattr(panel, "full_width", 300) or 300)
            x, y, w, h = self._clamp_float(int(x), int(y), int(w), int(h))
            panel.float_geo = "%dx%d+%d+%d" % (w, h, x, y)
            panel.apply_layout()            # 标题条回来，浮窗才有把手
            try:
                panel.configure(highlightthickness=1, highlightbackground=self.accent)
            except Exception:
                pass
            for _z, seq in self.order.items():
                if panel in seq:
                    seq.remove(panel)
            self.relayout()
            self._place_float(panel, x, y, w, h)
            self.save_layout()
            return True
        except Exception as e:
            self.studio.status("浮窗失败：%s" % e)
            return False

    def _unfloat(self, panel):
        try:
            self.studio.tk.call("wm", "forget", panel._w)
        except Exception:
            pass
        panel.floating = False
        panel.float_geo = None
        try:
            panel.configure(highlightthickness=0)
        except Exception:
            pass
        try:
            self.studio.tk.call("wm", "overrideredirect", panel._w, False)
        except Exception:
            pass

    # ---------- 命中测试（按鼠标位置算停靠线和插入点） ----------
    def _rect(self, p):
        try:
            if not p.winfo_ismapped():
                return None
            return (p.winfo_x(), p.winfo_y(), p.winfo_width(), p.winfo_height())
        except Exception:
            return None

    def hit_test(self, xr, yr):
        try:
            x0, y0 = self.work.winfo_rootx(), self.work.winfo_rooty()
            W, H = self.work.winfo_width(), self.work.winfo_height()
            x, y = xr - x0, yr - y0
        except Exception:
            return None
        if not (-30 <= x <= W + 30 and -30 <= y <= H + 30):
            return None
        EDGE = 44

        # 1) 压在某个面板组上：整组框出来，松手就是并进这组，成为一页标签
        for (zone, gid), (cx, cy, cw, ch) in list(self._cells.items()):
            if cx <= x <= cx + cw and cy <= y <= cy + ch:
                if zone != "bottom":
                    if x <= EDGE:
                        return {"zone": "left", "group": None, "index": None, "col": 0,
                                "line": (0, 0, 2, max(H, 1))}
                    if x >= W - EDGE:
                        return {"zone": "right", "group": None, "index": None,
                                "col": len(self._col_bounds("right")),
                                "line": (W - 2, 0, 2, max(H, 1))}
                return {"zone": zone, "group": gid, "index": None, "col": None,
                        "box": (cx, cy, cw, ch)}

        # 2) 空白处：靠边新起一列
        bottom = self._visible("bottom")
        band = min(max([getattr(p, "dock_height", 190) for p in bottom] or [0]),
                   max(int(H * 0.62), 40)) if bottom else 0
        if y >= H - EDGE:
            bh = max(band, BAND_BOTTOM)
            cols = self._col_bounds("bottom")
            col = self._x_index(cols, x)
            xline = cols[col][0] if col < len(cols) else x
            return {"zone": "bottom", "group": None, "index": None, "col": col,
                    "line": (max(xline - 1, 0), H - bh, 2, bh)}
        left_total = 0
        for p in self._visible("left"):
            r = self._rect(p)
            if r:
                left_total = max(left_total, r[0] + r[2])
        right_x = W
        for p in self._visible("right"):
            r = self._rect(p)
            if r:
                right_x = min(right_x, r[0])
        cols_left = self._col_bounds("left")
        cols_right = self._col_bounds("right")
        if x <= left_total + 30 or x <= BAND_LEFT:
            col = self._x_index(cols_left, x)
            if cols_left:
                xline = cols_left[min(col, len(cols_left)) - 1][0] if col < len(cols_left) else (cols_left[-1][0] + cols_left[-1][1])
            else:
                xline = 0
            return {"zone": "left", "group": None, "index": None, "col": col,
                    "line": (max(xline - 1, 0), 0, 2, max(H - band, 1))}
        if x >= right_x - 30 or x >= W - BAND_RIGHT:
            col = self._x_index(cols_right, x)
            if cols_right:
                xline = cols_right[min(col, len(cols_right)) - 1][0] if col < len(cols_right) else (cols_right[-1][0] + cols_right[-1][1])
            else:
                xline = W
            return {"zone": "right", "group": None, "index": None, "col": max(col, 0),
                    "line": (min(max(xline, 0), W - 2), 0, 2, max(H - band, 1))}
        return None

    def _col_bounds(self, zone):
        out = [((cx, cw)) for (z, _g), (cx, cy, cw, ch) in self._cells.items() if z == zone]
        out.sort()
        return out

    def _x_index(self, bounds, x):
        i = 0
        for bx, bw in bounds:
            if x > bx + bw / 2:
                i += 1
        return i

    # ---------- 拖拽提示 ----------
    def begin_drag(self, panel):
        self.drag_panel = panel
        self._show_line(None)

    def _hide_edges(self):
        for f in getattr(self, "_edges", []):
            try:
                f.place_forget()
            except Exception:
                pass

    def _show_box(self, box):
        """把整组用 3px 蓝框圈出来：松手就是并进这一组。"""
        if not hasattr(self, "_edges"):
            self._edges = []
        if len(self._edges) < 4:
            self._edges = [tk.Frame(self.work, bg=self.accent, bd=0, highlightthickness=0)
                           for _ in range(4)]
        x, y, w, h = [int(v) for v in box]
        T = 3
        for f, (fx, fy, fw, fh) in zip(self._edges, (
                (x, y, w, T), (x, y + h - T, w, T),
                (x, y, T, h), (x + w - T, y, T, h))):
            f.place(x=fx, y=fy, width=max(fw, 1), height=max(fh, 1))
            f.lift()

    def _show_line(self, box):
        self._hide_edges()
        if box is None:
            if self._line is not None:
                try:
                    self._line.place_forget()
                except Exception:
                    pass
            return
        try:
            if self._line is None:
                self._line = tk.Frame(self.work, bg=self.accent, bd=0, highlightthickness=0)
            x, y, w, h = [int(v) for v in box]
            self._line.place(x=x, y=y, width=max(w, 2), height=max(h, 2))
            self._line.lift()
        except Exception:
            pass

    def _hide_line(self):
        self._show_line(None)
        self._hide_edges()

    def drag_hint(self, xr, yr):
        hit = self.hit_test(xr, yr)
        if not hit:
            self._show_line(None)
            self.studio.status("松手会变成浮窗")
            return
        if hit.get("box"):
            self._show_box(hit["box"])
            try:
                self._line.place_forget()
            except Exception:
                pass
            self.studio.status("并入面板组：%s" % self._group_name(hit))
        else:
            self._show_line(hit.get("line"))
            where = {"left": "左侧", "right": "右侧", "bottom": "底部"}[hit["zone"]]
            self.studio.status("停靠到%s" % where)

    def _group_name(self, hit):
        g = hit.get("group")
        for q in self.order.get(hit["zone"], []):
            if (q.group or q.key) == g:
                return q.full_title
        return g or "新列"

    def end_drag(self, xr, yr, dragged=False):
        p = self.drag_panel
        self.drag_panel = None
        self._hide_line()
        if p is None or not dragged:
            return
        hit = self.hit_test(xr, yr)
        if p.floating:
            if self.FLOAT_INWIN:
                try:
                    p.float_geo = "%dx%d+%d+%d" % (p.winfo_width(), p.winfo_height(),
                                                  p.winfo_rootx(), p.winfo_rooty())
                except Exception:
                    pass
            else:
                try:
                    p.float_geo = p.wm_geometry()
                except Exception:
                    pass
            if hit:
                self.dock(p, hit["zone"], hit.get("group"), hit.get("index"), hit.get("col"))
            self.save_layout()
            return
        if not hit:
            if self.float_panel(p):
                self.studio.status("「%s」已抽成浮窗，拖回来还能并回同一个面板组" % p.full_title)
            return
        group = hit.get("group")
        self.dock(p, hit["zone"], group, hit.get("index"), hit.get("col"))
        where = {"left": "左侧", "right": "右侧", "bottom": "底部"}[hit["zone"]]
        if group:
            same = "（并入面板组 %s，成为一页标签）" % self._group_name(hit)
        else:
            same = "（新起一列）"
        self.studio.status("「%s」停靠到%s%s" % (p.full_title, where, same))

    # ---------- 窗口变窄自动收 ----------
    def check_auto(self):
        st = self.studio
        w = st.winfo_width()
        side = [p for p in self.order.get("left", []) + self.order.get("right", [])
                if p.key != "tools" and not p.floating]
        changed = False
        if w < 1080:
            for p in side:
                if not p.collapsed:
                    p.auto_collapsed = True
                    p.collapsed = True
                    p.apply_layout()
                    changed = True
        elif w > 1180:
            for p in side:
                if p.auto_collapsed and p.collapsed:
                    p.collapsed = False
                    p.auto_collapsed = False
                    p.apply_layout()
                    changed = True
        if changed:
            self.relayout()

    def on_studio_configure(self, e=None):
        if e is not None and e.widget is not self.studio:
            return
        try:
            self.studio.after_cancel(self._auto_job)
        except Exception:
            pass
        self._auto_job = self.studio.after(150, self.check_auto)

    def _on_work_configure(self, e=None):
        try:
            self.studio.after_cancel(self._relayout_job)
        except Exception:
            pass
        self._relayout_job = self.studio.after(60, self.relayout)

    # ---------- 主题 ----------
    def apply_theme(self, dark=None):
        import psdoptions as OPT
        if dark is None:
            dark = CFG.get(None, "interface.brightness", "浅色") != "浅色"
        self.dark = bool(dark)
        if dark:
            self.bg, self.hdr_bg, self.hdr_fg, self.line = "#252526", "#333337", "#D4D4D4", "#8A8A8A"
        else:
            base = OPT.TAB_THEMES.get(OPT.DEFAULT_TAB_THEME) or {}
            self.bg = "#F3F3F3"
            self.hdr_bg = base.get("tab_bg", "#E8E8E8")
            self.hdr_fg = "#1F1F1F"
            self.line = "#8A8A8A"
        try:
            self.work.configure(bg="#1E1E1E" if self.dark else "#9A9A9A")
        except Exception:
            pass
        for p in self.panels.values():
            p.set_theme(self.bg, self.hdr_bg, self.hdr_fg, self.line)
        for gid, fr in self._tab_frames.items():
            try:
                fr.configure(bg=self.hdr_bg)
            except Exception:
                pass
        try:
            self.relayout()
        except Exception:
            pass
        try:
            info = self.panels["info"].body.winfo_children()[0]
            info.set_bg(self.bg, "#D4D4D4" if self.dark else "#1F1F1F")
        except Exception:
            pass

    # ---------- 持久化 ----------
    def save_layout(self, note=False):
        if not self._cfg_ready:
            return
        try:
            try:
                self.studio.after_cancel(self._save_job)
            except Exception:
                pass
            self._save_job = self.studio.after(400, lambda: self._write(note))
        except Exception:
            self._write(note)

    def _write(self, note=False):
        cfg = getattr(self.studio, "cfg", None)
        if cfg is None:
            return
        data = {}
        for k, p in self.panels.items():
            data[k] = {"hidden": bool(p.hidden), "zone": p.zone, "collapsed": bool(p.collapsed),
                       "autohide": bool(p.autohide), "auto": bool(p.auto_collapsed),
                       "group": p.group or k,
                       "float": (p.float_geo if p.floating else None)}
        order = {z: [p.key for p in seq if not p.floating] for z, seq in self.order.items()}
        try:
            CFG.set(cfg, "ui.dock.panels", data)
            CFG.set(cfg, "ui.dock.order", order)
            CFG.set(cfg, "ui.dock.active", dict(self.active))
            CFG.save(cfg)
        except Exception:
            pass

    def restore(self):
        cfg = getattr(self.studio, "cfg", None)
        if cfg is None:
            return
        data = CFG.get(cfg, "ui.dock.panels", None) or {}
        order = CFG.get(cfg, "ui.dock.order", None) or {}
        for k, info in data.items():
            p = self.panels.get(k)
            if p is None or not isinstance(info, dict):
                continue
            p.zone = info.get("zone", p.zone) or p.zone
            p.hidden = bool(info.get("hidden", False))
            p.collapsed = bool(info.get("collapsed", False))
            p.autohide = bool(info.get("autohide", False))
            p.auto_collapsed = bool(info.get("auto", False))
            p.group = info.get("group") or ("col_%s" % k)
            p.float_geo = None
            p.b_pin.configure(fg=self.accent if p.autohide else self.hdr_fg)
        # 同一组归到一个区：优先跟"组的主人"（col_<key> 对应的那块面板）走
        groups = {p.group or p.key for p in self.panels.values()}
        for g in groups:
            owner = self.panels.get(g[4:]) if str(g).startswith("col_") else None
            if owner is not None and owner.zone in ("left", "right", "bottom"):
                z = owner.zone
            else:
                z = max(("left", "right", "bottom"),
                        key=lambda zz: sum(1 for p in self.panels.values()
                                           if (p.group or p.key) == g and p.zone == zz))
            for p in self.panels.values():
                if (p.group or p.key) == g:
                    p.zone = z
        # 组 id 归一：旧配置里可能留着串了区的组名（比如工具条和历史记录共用 col_brushes），
        # 直接沿用它会把两列并成一列、顺序也乱。这里按 (区, 旧组名) 重新编号，保证全局唯一。
        gmap, used = {}, set()
        old_active = dict(self.active or {})
        for p in self.panels.values():
            old = p.group or p.key
            k = (p.zone, old)
            if k not in gmap:
                base = "g_%s_%d" % (p.zone[:1], len(gmap) + 1)
                while base in used:
                    base += "_"
                used.add(base)
                gmap[k] = base
            p.group = gmap[k]
        self.active = {}
        for p in self.panels.values():
            g = p.group
            self.active.setdefault(g, p.key)
            for (z, oldg), newg in gmap.items():
                if newg == g and old_active.get(oldg) == p.key:
                    self.active[g] = p.key
        for z in ("left", "right", "bottom"):
            keys = order.get(z) or []
            seq = [self.panels[k] for k in keys
                   if k in self.panels and not self.panels[k].float_geo]
            for p in self.panels.values():
                if p.zone == z and p not in seq and not p.float_geo:
                    seq.append(p)
            self.order[z] = [p for p in seq if p.zone == z and not p.float_geo]
        self.active = CFG.get(cfg, "ui.dock.active", None) or {}
        self.relayout()
        self._restore_floats()
        self._cfg_ready = True

    def _restore_floats(self):
        """按保存的 float 几何重开浮窗（延迟到控件有尺寸后）。"""
        pend = [(p, p.float_geo) for p in self.panels.values() if getattr(p, "float_geo", None)]
        if not pend:
            return
        def run():
            for p, g in pend:
                try:
                    m = re.match(r"(\d+)x(\d+)\+(-?\d+)\+(-?\d+)", g)
                    if not m:
                        continue
                    gw, gh, gx, gy = (int(v) for v in m.groups())
                    self.float_panel(p, gx, gy, gw, gh)
                except Exception:
                    pass
        try:
            self.studio.after(300, run)
        except Exception:
            pass
