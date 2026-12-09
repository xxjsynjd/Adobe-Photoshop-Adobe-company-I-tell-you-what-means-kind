#!/usr/bin/env python3
"""psdlayerpanel —— Photoshop 风格图层面板

把原来藏在菜单/对话框里的开关全部摆到面板上：
  · 每行一个可见性复选框（眼睛）
  · 顶部锁定条：像素 / 位置 / 全部
  · 底部常驻：不透明度滑块 + 混合模式下拉
  · 组可折叠，行内显示 31% / 正片 / fx / 锁像素 等属性
对外接口与 ttk.Treeview 对齐（selection / selection_set / get_children / see / delete），
老代码（psdedit_ui、psdlayers_ui）不用改。
"""
import tkinter as tk
from tkinter import ttk

import psdlayers as L

ROW_H = 25
SEL_BG = "#3a6ea5"
LOCK_KINDS = ("像素", "位置", "全部")


class LayerPanel(ttk.Frame):
    def __init__(self, master, tab, width=320):
        super().__init__(master, width=width)
        self.tab = tab
        self.nodes = {}          # iid -> layer
        self.collapsed = set()   # 折叠的组 iid
        self._sel = None
        self._rows = {}          # iid -> (row, name_lbl, meta_lbl, chk)
        self._order = []
        self._build_bar()
        self._build_list()
        self._build_footer()

    # ---------------- 顶部：锁定条 ----------------
    def _build_bar(self):
        bar = ttk.Frame(self)
        bar.pack(fill="x", padx=6, pady=(4, 0))
        ttk.Label(bar, text="锁定：").pack(side="left")
        self.lock_vars = {k: tk.BooleanVar(value=False) for k in LOCK_KINDS}
        self.lock_chks = {}
        for k in LOCK_KINDS:
            cb = tk.Checkbutton(bar, text=k, variable=self.lock_vars[k], bg="#f0f0f0",
                                activebackground="#f0f0f0", bd=0, highlightthickness=0,
                                padx=1, pady=0, cursor="hand2",
                                command=lambda k=k: self.on_lock(k))
            cb.pack(side="left", padx=(6, 0))
            self.lock_chks[k] = cb

    # ---------------- 中部：图层行 ----------------
    def _build_list(self):
        wrap = ttk.Frame(self)
        wrap.pack(fill="both", expand=True, padx=6, pady=(4, 0))
        self.canvas = tk.Canvas(wrap, bg="#ffffff", highlightthickness=1,
                                highlightbackground="#9a9a9a", width=300, height=260)
        sb = ttk.Scrollbar(wrap, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.inner = tk.Frame(self.canvas, bg="#ffffff")
        self._win = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.inner.bind("<Configure>",
                        lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>",
                         lambda e: self.canvas.itemconfigure(self._win, width=e.width))
        self.canvas.bind("<Button-4>", lambda e: self.canvas.yview_scroll(-2, "units"))
        self.canvas.bind("<Button-5>", lambda e: self.canvas.yview_scroll(2, "units"))

    # ---------------- 底部：不透明度 + 混合模式 ----------------
    def _build_footer(self):
        f = ttk.Frame(self)
        f.pack(fill="x", padx=6, pady=(4, 6))
        f.columnconfigure(1, weight=1)
        ttk.Label(f, text="不透明度").grid(row=0, column=0, sticky="w")
        self.op_var = tk.DoubleVar(value=100.0)
        self.op_scale = ttk.Scale(f, from_=0, to=100, variable=self.op_var,
                                  command=self._on_op_drag)
        self.op_scale.grid(row=0, column=1, sticky="we", padx=4)
        self.op_lbl = ttk.Label(f, text="100%", width=5, anchor="e")
        self.op_lbl.grid(row=0, column=2, sticky="e")
        ttk.Label(f, text="混合模式").grid(row=1, column=0, sticky="w", pady=(4, 0))
        self.blend_var = tk.StringVar(value="正常")
        self.blend_box = ttk.Combobox(f, textvariable=self.blend_var,
                                      values=list(L.BLEND_NAMES), state="readonly", width=14)
        self.blend_box.grid(row=1, column=1, columnspan=2, sticky="we", padx=4, pady=(4, 0))
        self.op_scale.bind("<ButtonRelease-1>", lambda e: self.apply_opacity())
        self.blend_box.bind("<<ComboboxSelected>>", lambda e: self.apply_blend())

    # ---------------- 重建 ----------------
    def collapse_all(self):
        """右键菜单用：把所有图层组折起来。"""
        for iid, layer in self.nodes.items():
            if layer is not None and getattr(layer, "is_group", lambda: False)():
                self.collapsed.add(iid)

    def rebuild(self, psd, paths, styles, locks, nodes):
        prev = self._sel
        for w in self.inner.winfo_children():
            w.destroy()
        self._rows.clear()
        self._order = []
        self._rows_path = {}
        nodes.clear()
        self._add_row("__doc__", None, "◉ 全图（合成）", "", 0)
        nodes["__doc__"] = None

        def walk(layers, prefix, depth):
            for i in reversed(range(len(layers))):     # 上层显示在上
                layer = layers[i]
                p = prefix + (i,)
                iid = f"L{id(layer)}"
                badges, name, meta = L.describe_parts(layer, styles.get(p), locks.get(p))
                self._add_row(iid, layer, name, " ".join(badges + meta), depth)
                nodes[iid] = layer
                self._rows_path[iid] = p
                if layer.is_group() and iid not in self.collapsed:
                    walk(layer, p, depth + 1)

        walk(psd, (), 0)
        if prev in self._rows:
            self.select(prev)
        else:
            keep = None
            if getattr(self, "_sel_path", None) is not None:      # 图层对象换了（id 变了），按路径找回
                for iid, pth in self._rows_path.items():
                    if pth == self._sel_path:
                        keep = iid
                        break
            if keep is not None:
                self.select(keep)
            else:
                self._sel = None
                self._sync_controls(None)

    def _add_row(self, iid, layer, name, meta, depth):
        row = tk.Frame(self.inner, bg="#ffffff", height=ROW_H)
        row.pack(fill="x")
        row.pack_propagate(False)
        row.grid_columnconfigure(3, weight=1)
        self._rows[iid] = [row, None, None, None]
        self._order.append(iid)

        tk.Frame(row, width=depth * 12, bg="#ffffff").grid(row=0, column=0, sticky="ns")

        if layer is not None and layer.is_group():
            arrow = tk.Label(row, text="▾" if iid not in self.collapsed else "▸",
                             bg="#ffffff", width=1, cursor="hand2", fg="#444444")
            arrow.grid(row=0, column=1, sticky="w")
            arrow.bind("<Button-1>", lambda e, i=iid: self.toggle_group(i))
        else:
            tk.Label(row, text=" ", bg="#ffffff", width=1).grid(row=0, column=1)

        chk = None
        if layer is not None:
            var = tk.BooleanVar(value=layer.is_visible())
            chk = tk.Checkbutton(row, variable=var, bg="#ffffff", activebackground="#ffffff",
                                 bd=0, highlightthickness=0, padx=0, pady=0, cursor="hand2",
                                 command=lambda l=layer, v=var: self.on_visible(l, v))
            chk.grid(row=0, column=2, sticky="w")
            chk.var = var
        else:
            tk.Label(row, text=" ", bg="#ffffff", width=1).grid(row=0, column=2)

        name_lbl = tk.Label(row, text=name, bg="#ffffff", anchor="w", fg="#1b1b1b")
        name_lbl.grid(row=0, column=3, sticky="we", padx=(2, 2))
        meta_lbl = tk.Label(row, text=meta, bg="#ffffff", fg="#666666", anchor="e")
        meta_lbl.grid(row=0, column=4, sticky="e", padx=(0, 4))

        self._rows[iid][1] = name_lbl
        self._rows[iid][2] = meta_lbl
        self._rows[iid][3] = chk

        for w in (row, name_lbl, meta_lbl):
            w.bind("<Button-1>", lambda e, i=iid: self.select(i))
            w.bind("<Double-1>", lambda e: self.tab.on_double())

    # ---------------- 选中 ----------------
    def select(self, iid):
        self._sel = iid
        self._sel_path = getattr(self, "_rows_path", {}).get(iid)
        for k, (row, nm, mt, chk) in self._rows.items():
            on = (k == iid)
            bg = SEL_BG if on else "#ffffff"
            fg = "#ffffff" if on else "#1b1b1b"
            mtfg = "#dfe6f0" if on else "#666666"
            row.configure(bg=bg)
            nm.configure(bg=bg, fg=fg)
            mt.configure(bg=bg, fg=mtfg)
            if chk is not None:
                chk.configure(bg=bg, activebackground=bg)
                for child in chk.winfo_children():
                    child.configure(bg=bg) if "bg" in child.keys() else None
        self._sync_controls(self.nodes.get(iid))
        # 移动工具的变换控件要跟着新图层重算包围盒
        tab = getattr(self, "tab", None)
        if tab is not None:
            try:
                import psdedit_ui as _EDU
                tab.after(60, lambda: tab.winfo_exists() and _EDU.refresh_transform_widget(tab))
            except Exception:
                pass

    def _sync_controls(self, layer):
        if layer is None and self._sel:
            nodes = getattr(self.tab, "nodes", None) or self.nodes
            layer = nodes.get(self._sel)
        locks = set()
        if layer is not None:
            p = L.layer_paths(self.tab.psd).get(id(layer))
            locks = self.tab.locks.get(p, set()) if p else set()
        self._syncing = True
        for k in LOCK_KINDS:
            self.lock_vars[k].set(k in locks)
        self._syncing = False
        usable = layer is not None
        st = "normal" if usable else "normal"
        self.op_scale.configure(state=st)
        self.blend_box.configure(state="readonly" if usable else "disabled")
        if layer is not None:
            op = int(getattr(layer, "opacity", 255))
            self.op_var.set(op / 255.0 * 100)
            self.op_lbl.configure(text=f"{op/255*100:.0f}%")
            bm = str(getattr(layer, "blend_mode", "NORMAL")).split(".")[-1]
            cn = {v: k for k, v in L._PSD_ENUM.items()}.get(bm, "正常")
            self.blend_var.set(cn if cn in L.BLEND_NAMES else "正常")
        else:
            self.op_var.set(100)
            self.op_lbl.configure(text="—")
            self.blend_var.set("正常")

    # ---------------- 交互 ----------------
    def toggle_group(self, iid):
        if iid in self.collapsed:
            self.collapsed.discard(iid)
        else:
            self.collapsed.add(iid)
        self.select(iid)
        self.tab.refresh()

    def on_visible(self, layer, var):
        try:
            layer.visible = bool(var.get())
        except Exception as e:
            self.tab.studio.status(f"切换可见性失败：{e}")
            self.tab.refresh()
            return
        self.tab.mark_dirty()
        self.tab.refresh()
        self.tab.studio.status(f"「{layer.name}」{'显示' if layer.is_visible() else '隐藏'}")

    def on_lock(self, kind):
        if getattr(self, "_syncing", False):
            return
        layer = self.active()
        if layer is None:
            for k in LOCK_KINDS:
                self.lock_vars[k].set(False)
            self.tab.studio.status("请先选中一个图层")
            return
        p = L.layer_paths(self.tab.psd).get(id(layer))
        cur = self.tab.locks.setdefault(p, set())
        on = bool(self.lock_vars[kind].get())
        if kind == "全部":
            cur.clear()
            if on:
                cur.add("全部")
        else:
            cur.discard("全部")
            if on:
                cur.add(kind)
            else:
                cur.discard(kind)
        self.tab.mark_dirty()
        self.tab.refresh()
        self.tab.studio.status(
            f"「{layer.name}」锁定 → {('/'.join(sorted(cur)) if cur else '无')}")

    def _on_op_drag(self, _=None):
        self.op_lbl.configure(text=f"{self.op_var.get():.0f}%")

    def apply_opacity(self):
        layer = self.active()
        if layer is None:
            return
        pct = int(round(self.op_var.get()))
        try:
            layer.opacity = int(round(pct / 100 * 255))
        except Exception as e:
            self.tab.studio.status(f"设置不透明度失败：{e}")
            return
        self.tab.mark_dirty()
        self.tab.refresh()
        self.tab.studio.status(f"「{layer.name}」不透明度 → {pct}%")

    def apply_blend(self):
        layer = self.active()
        if layer is None:
            return
        name = self.blend_var.get()
        try:
            from psd_tools.constants import BlendMode
            layer.blend_mode = getattr(BlendMode, L._PSD_ENUM.get(name, "NORMAL"))
        except Exception as e:
            self.tab.studio.status(f"设置混合模式失败：{e}")
            return
        try:
            self.blend_box.selection_clear()
        except Exception:
            pass
        self.tab.mark_dirty()
        self.tab.refresh()
        self.tab.studio.status(f"「{layer.name}」混合模式 → {name}")

    def active(self):
        nodes = getattr(self.tab, "nodes", None) or self.nodes
        lay = nodes.get(self._sel)
        if lay is None or lay.is_group():
            return None
        return lay

    # ---------------- Treeview 兼容层 ----------------
    def selection(self):
        return (self._sel,) if self._sel else ()

    def selection_set(self, iid):
        if iid in self._rows:
            self.select(iid)

    def get_children(self):
        return list(self._order)

    def see(self, iid):
        row = self._rows.get(iid, [None])[0]
        if row is None:
            return
        total = max(self.inner.winfo_height(), 1)
        y = row.winfo_y()
        self.canvas.yview_moveto(max(0.0, (y - ROW_H * 3) / total))

    def delete(self, *a):
        """保留接口：真正的重建走 rebuild()。"""
        pass
