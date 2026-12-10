#!/usr/bin/env python3
"""psdlayerpanel —— Photoshop 风格图层面板（表格版）

改成一张真正的表格，每行 7 个格子，和 PS 的行结构一致：

    缩进 │ 三角 │ 眼睛 │ 链条 │ 图层缩略图 │ 蒙版缩略图 │ 名称 │ 属性

  · 图层缩略图：layer.topil() 缩到 30×24，衬棋盘格（组用 composite）
  · 蒙版缩略图：这一格就是「蒙版」入口。空的是虚线框 + ＋，
    双击任何一行的那一格 → 打开蒙版选择对话框（选类型、羽化、密度、链接、进编辑）
  · 链条格子：有蒙版时点一下就是「链接/取消链接」；没蒙版时是留白
  · 顶部锁定条、底部不透明度滑块 + 混合模式保持原样
对外接口仍与 ttk.Treeview 对齐（selection / selection_set / get_children / see / delete）。
"""
import os
import tkinter as tk
from tkinter import ttk

from PIL import Image

try:
    from PIL import ImageTk
except Exception:                       # 无 Tk 支持的 Pillow：缩略图退化成色块
    ImageTk = None

import psdlayers as L

try:
    import psdicons as ICO
except Exception:                       # 图标模块缺了就退回文字按钮
    ICO = None

ROW_H = 46
CELL_W = 34
SEL_BG = "#3a6ea5"
LOCK_KINDS = ("像素", "位置", "全部")


def _checker(w, h, step=6):
    im = Image.new("RGB", (w, h), "#ffffff")
    px = im.load()
    for y in range(h):
        for x in range(w):
            if ((x // step) + (y // step)) % 2:
                px[x, y] = (204, 204, 204)
    return im


_CHECKER_CACHE = {}


def _checker_bg(w, h):
    key = (w, h)
    if key not in _CHECKER_CACHE:
        _CHECKER_CACHE[key] = _checker(w, h)
    return _CHECKER_CACHE[key]


def _cell(master, w=CELL_W, h=CELL_W, border="#cfcfcf", thick=1, bg="#ffffff"):
    """固定像素尺寸的格子：外层 Frame 控尺寸，内层 Label 放图或字。"""
    box = tk.Frame(master, width=w, height=h, bg=bg, highlightthickness=thick,
                   highlightbackground=border, bd=0)
    box.pack_propagate(False)
    lab = tk.Label(box, bg=bg, bd=0, highlightthickness=0)
    lab.pack(fill="both", expand=True)
    return box, lab


def _thumb_cell(master, w=CELL_W, h=CELL_W, border="#b9b9b9", photo=None, glyph=""):
    """缩略图格子：内层用 Canvas，方便在图片边上画一圈虚线（载入选区热区提示）。"""
    box = tk.Frame(master, width=w, height=h, bg="#ffffff", highlightthickness=1,
                   highlightbackground=border, bd=0, cursor="hand2")
    box.pack_propagate(False)
    cv = tk.Canvas(box, width=w - 2, height=h - 2, bg="#ffffff", bd=0,
                   highlightthickness=0, cursor="hand2")
    cv.pack(fill="both", expand=True)
    if photo is not None:
        cv.create_image((w - 2) // 2, (h - 2) // 2, image=photo, tags="img")
        cv.image = photo
    elif glyph:
        cv.create_text((w - 2) // 2, (h - 2) // 2, text=glyph, fill="#8a8a8a", tags="img")
    cv.box = box
    box.canvas = cv
    return box, cv


def _photo_for(img, w, h):
    """把 PIL 图缩进 w×h 的棋盘格子里，返回 PhotoImage（失败返回 None）。"""
    if ImageTk is None or img is None:
        return None
    try:
        im = img.convert("RGBA")
        im.thumbnail((w, h), Image.LANCZOS)
        bg = _checker_bg(w, h).copy()
        bg.paste(im, ((w - im.width) // 2, (h - im.height) // 2), im)
        return ImageTk.PhotoImage(bg)
    except Exception:
        return None


class LayerPanel(ttk.Frame):
    def __init__(self, master, tab, width=340):
        super().__init__(master, width=width)
        self.tab = tab
        self.nodes = {}          # iid -> layer
        self.collapsed = set()   # 折叠的组 iid
        self._sel = None
        self._sel_set = []      # Shift 多选：按点击顺序存 iid
        self._drag_src = None   # 拖行到图标的状态
        self._hover_thumb = None  # 指针停在哪个缩略图格子上
        self._rows = {}          # iid -> dict(row, name, meta, chk, lthumb, mthumb, chain, maskcell)
        self._order = []
        # 图层列表要四行起步才像 PS：给底部条带一个够用的默认高度
        self.dock_height = 360
        self._build_bar()
        self._build_footer()      # 先占住底部，免得面板被拉长时按钮条跑出屏幕外
        self._build_tools()
        self._build_list()        # 最后放列表：它吃掉中间剩下的高度
        try:                      # 拖行到图标：全局跟踪指针，跟面板拖拽互不打扰
            self.bind_all("<B1-Motion>", self._drag_move, add="+")
            self.bind_all("<ButtonRelease-1>", self._drag_drop, add="+")
        except Exception:
            pass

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

    # ---------------- 中部：图层表格 ----------------
    def _build_list(self):
        wrap = ttk.Frame(self)
        wrap.pack(fill="both", expand=True, padx=6, pady=(4, 0))
        self.canvas = tk.Canvas(wrap, bg="#ffffff", highlightthickness=1,
                                highlightbackground="#9a9a9a", width=320, height=260)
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

    # ---------------- 表格下面：图标按钮条 ----------------
    def _build_tools(self):
        """PS 图层面板底下那一排：删除 / 新建图层 / 新建组 / 填充·调整 / 蒙版。"""
        if ICO is None:
            return
        bar = tk.Frame(self, bg="#f0f0f0")
        bar.pack(side="bottom", fill="x", padx=6, pady=(3, 2))
        self.tools = {}
        spec = (("trash", "删除图层", self.on_delete),
                ("newlayer", "新建图层", self.on_new_layer),
                ("newgroup", "创建图层组", self.on_new_group),
                ("filladj", "创建新的填充或调整图层", self.on_fill_adjust),
                ("mask", "创建图层蒙版", self.on_mask))
        for kind, tip, cmd in spec:
            img = ICO.icon_kind(kind, 26, "#f0f0f0")
            b = tk.Label(bar, bg="#f0f0f0", bd=0, image=img, cursor="hand2",
                         padx=3, pady=2)
            b.pack(side="left", padx=(0, 2))
            b.bind("<Button-1>", lambda e, c=cmd: c())
            b.bind("<Enter>", lambda e, t=tip, w=b: self._tool_tip(w, t))
            b.bind("<Leave>", lambda e, w=b: self._tool_tip(w, None))
            self.tools[kind] = b

    def _tool_tip(self, widget, text):
        """悬停提示：走状态栏，省得再起一个小 Tip 窗口挡住面板。"""
        tip = getattr(self, "_tip_win", None)
        if tip is not None:
            try:
                tip.destroy()
            except Exception:
                pass
            self._tip_win = None
        if not text:
            return
        try:
            tip = tk.Toplevel(self)
            tip.overrideredirect(True)
            tip.attributes("-topmost", True)
            tk.Label(tip, text=text, bg="#ffffe1", fg="#1b1b1b", bd=1,
                     relief="solid", padx=6, pady=2).pack()
            tip.geometry("+%d+%d" % (widget.winfo_rootx(),
                                     widget.winfo_rooty() - 26))
            self._tip_win = tip
        except Exception:
            self._tip_win = None

    # ---- 按钮动作：都转给 psdlayers_ui，面板只负责「谁被点了」
    def _tab_or_status(self):
        tab = getattr(self, "tab", None)
        if tab is None:
            return None
        return tab

    def _multi(self):
        try:
            return len(self.selected_layers()) > 1
        except Exception:
            return False

    def on_delete(self):
        tab = self._tab_or_status()
        if tab is None:
            return
        if self._multi():                 # 多选时按钮跟拖拽一样，一次处理全部选中层
            lays = self.selected_layers()
            from tkinter import messagebox as _mb
            if not _mb.askyesno("删除图层", "删除选中的 %d 个图层？" % len(lays), parent=self):
                return
            self._delete_many(tab, lays)
            return
        import psdlayers_ui as U
        U.delete_selected(tab)

    def on_new_layer(self):
        tab = self._tab_or_status()
        if tab is None:
            return
        if self._multi():
            self._dup_many(tab, self.selected_layers())
            return
        import psdlayers_ui as U
        U.new_layer_quick(tab)

    def on_new_group(self):
        tab = self._tab_or_status()
        if tab is None:
            return
        if self._multi():
            self._group_many(tab, self.selected_layers())
            return
        import psdlayers_ui as U
        U.new_group(tab)

    def on_fill_adjust(self):
        tab = self._tab_or_status()
        if tab is None:
            return
        import psdlayers_ui as U
        U.open_fill_adjust(tab, self.tools.get("filladj"))

    def on_row_double(self, layer):
        """双击图层名：锁定背景→新建图层顶替；调整图层→改参数。"""
        tab = self._tab_or_status()
        if tab is None or layer is None:
            return
        try:
            import psdlayers_ui as U
            if U.is_background(tab, layer):
                U.background_to_layer(tab, layer)
                return
            import psdfilladj as FA
            if FA.spec_of(layer) is not None:
                U.edit_adjust(tab, layer)
        except Exception:
            pass

    def on_mask(self):
        tab = self._tab_or_status()
        if tab is None:
            return
        layer = None
        try:
            sel = self.selection()
            layer = self.nodes.get(sel[0]) if sel else None
        except Exception:
            layer = None
        if layer is None or layer.is_group():
            import psdlayers_ui as U
            layer = U.active_layer(tab)
        self.open_mask(layer)

    # ---------------- 底部：不透明度 + 混合模式 ----------------
    def _build_footer(self):
        f = ttk.Frame(self)
        f.pack(side="bottom", fill="x", padx=6, pady=(4, 6))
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
        for iid, layer in self.nodes.items():
            if layer is not None and getattr(layer, "is_group", lambda: False)():
                self.collapsed.add(iid)

    def rebuild(self, psd, paths, styles, locks, nodes):
        prev = self._sel
        self._hover_thumb = None
        for w in self.inner.winfo_children():
            w.destroy()
        self._rows.clear()
        self._order = []
        self._rows_path = {}
        self.nodes = nodes
        nodes.clear()
        self._add_row("__doc__", None, "◉ 全图（合成）", "", 0)
        nodes["__doc__"] = None

        def walk(layers, prefix, depth):
            layers = list(layers)          # PSDImage/Group 的 __len__ 不可靠，先物化
            for i in reversed(range(len(layers))):
                layer = layers[i]
                p = prefix + (i,)
                iid = f"L{id(layer)}"
                badges, name, meta = L.describe_parts(layer, styles.get(p), locks.get(p))
                mask = (getattr(self.tab, "masks", None) or {}).get(p)
                if mask is not None:
                    badges = list(badges) + ([mask.label()] if mask.kind == "剪贴蒙版" else [])
                self._add_row(iid, layer, name, " ".join(badges + meta), depth,
                              path=p, mask=mask)
                nodes[iid] = layer
                self._rows_path[iid] = p
                if layer.is_group() and iid not in self.collapsed:
                    walk(layer, p, depth + 1)

        try:
            walk(psd, (), 0)
        except Exception:
            import traceback, sys
            print("[PF] rebuild walk 失败: %r" % (psd,), file=sys.stderr)
            traceback.print_exc()
        prev_set = [k for k in (getattr(self, "_sel_set", None)
                                or ([self._sel] if self._sel else []))
                    if k in self._rows]
        if prev_set:
            # 刷新（改不透明度、删除等）后保持整批选中，别塌成只有一行
            self._sel_set = prev_set
            self._sel = self._sel if self._sel in prev_set else prev_set[-1]
            self._sel_path = self._rows_path.get(self._sel)
            self._paint_sel()
            self._sync_controls(self.nodes.get(self._sel))
        elif prev in self._rows:
            self.select(prev)
        else:
            keep = None
            if getattr(self, "_sel_path", None) is not None:
                for iid, pth in self._rows_path.items():
                    if pth == self._sel_path:
                        keep = iid
                        break
            if keep is not None:
                self.select(keep)
            else:
                self._sel = None
                self._sync_controls(None)

    # ---- 缩略图 ----
    def _layer_photo(self, layer):
        if layer is None:
            return None
        tab = self.tab
        gen = getattr(tab, "_pix_gen", 0)
        cache = tab.__dict__.setdefault("_thumb_cache", {})
        key = ("L", id(layer), gen)
        if key in cache:
            return cache[key]
        try:
            img = layer.composite() if layer.is_group() else layer.topil()
        except Exception:
            img = None
        ph = _photo_for(img, CELL_W, CELL_W)
        if len(cache) > 240:
            cache.clear()
        cache[key] = ph
        return ph

    def _doc_photo(self):
        """「全图（合成）」行的缩略图用画布当前的合成图。"""
        tab = self.tab
        img = getattr(tab, "img", None)
        if img is None:
            return None
        cache = tab.__dict__.setdefault("_thumb_cache", {})
        key = ("D", id(img), img.size)
        if key in cache:
            return cache[key]
        ph = _photo_for(img, CELL_W, CELL_W)
        cache[key] = ph
        return ph

    def _mask_photo(self, mask):
        if mask is None:
            return None
        tab = self.tab
        cache = tab.__dict__.setdefault("_thumb_cache", {})
        key = ("M", id(mask), mask.ver)
        if key in cache:
            return cache[key]
        ph = None
        if mask.kind != "剪贴蒙版":
            try:
                ph = _photo_for(mask.thumb(CELL_W, CELL_W), CELL_W, CELL_W)
            except Exception:
                ph = None
        if len(cache) > 240:
            cache.clear()
        cache[key] = ph
        return ph

    # ---- 链条小图 ----
    def _chain_cell(self, row, mask):
        cv = tk.Canvas(row, width=16, height=ROW_H, bg="#ffffff", highlightthickness=0)
        if mask is not None and mask.kind != "剪贴蒙版":
            ink = "#1f6fb8" if mask.linked else "#9a9a9a"
            cv.create_oval(2, 9, 8, 16, outline=ink, width=1)
            cv.create_oval(7, 9, 13, 16, outline=ink, width=1)
            cv.bind("<Button-1>", lambda e: self.on_link(mask))
            cv.configure(cursor="hand2")
        return cv

    def refresh_mask_cell(self, path):
        """只重画某一层的蒙版缩略图（涂蒙版时用，别整表重建）。"""
        for iid, pth in getattr(self, "_rows_path", {}).items():
            if pth != path:
                continue
            cell = (self._rows.get(iid) or {}).get("mthumb")
            lab = getattr(cell, "label", None)
            if lab is None:
                return
            m = (getattr(self.tab, "masks", None) or {}).get(path)
            ph = self._mask_photo(m)
            try:
                if ph is not None:
                    lab.configure(image=ph)
                    lab.image = ph
                else:
                    lab.configure(image="")
            except Exception:
                pass
            return

    # ---- 蒙版格子 ----
    def _mask_cell(self, row, layer, mask, path):
        editing = (getattr(self.tab, "mask_edit", None) is not None
                   and path is not None
                   and getattr(self.tab, "mask_edit", None) == path)
        border = "#2f7fd0" if editing else "#cfcfcf"
        thick = 2 if editing else 1
        if layer is None:                     # 合成行没有蒙版，画个无边框的空白格占位
            border, thick = "#ffffff", 0
        cell, lab = _cell(row, CELL_W, CELL_W, border=border, thick=thick)
        lab.configure(cursor="hand2")
        ph = self._mask_photo(mask)
        if ph is not None:
            lab.configure(image=ph)
            lab.image = ph
        elif mask is not None and mask.kind == "剪贴蒙版":
            lab.configure(text="⤓", fg="#1f6fb8")
        elif mask is not None:
            lab.configure(text="▧", fg="#7a7a7a")
        elif layer is None:
            lab.configure(text=" ", fg="#c9c9c9")
        else:
            lab.configure(text="＋", fg="#c9c9c9")
        cell.label = lab
        if layer is not None and path is not None:
            for w in (cell, lab):
                w.bind("<Button-1>", lambda e: (self.select(f"L{id(layer)}"), "break")[1])
                w.bind("<Double-1>", lambda e: (self.open_mask(layer), "break")[1])
                w.bind("<Button-3>", lambda e: self.mask_menu(e, layer, mask))
        return cell

    def _add_row(self, iid, layer, name, meta, depth, path=None, mask=None):
        row = tk.Frame(self.inner, bg="#ffffff", height=ROW_H)
        row.pack(fill="x")
        row.pack_propagate(False)
        row.grid_columnconfigure(6, weight=1)
        self._rows[iid] = {}
        self._order.append(iid)

        tk.Frame(row, width=depth * 12, bg="#ffffff").grid(row=0, column=0, sticky="ns")

        if layer is not None and layer.is_group():
            arrow = tk.Label(row, text="▾" if iid not in self.collapsed else "▸",
                             bg="#ffffff", width=1, cursor="hand2", fg="#444444")
            arrow.grid(row=0, column=1, sticky="w")
            arrow.bind("<Button-1>", lambda e, i=iid: self.toggle_group(i))
        else:
            tk.Label(row, text=" ", bg="#ffffff", width=1).grid(row=0, column=1)

        var = tk.BooleanVar(value=bool(layer.is_visible()) if layer is not None else False)
        chk = tk.Checkbutton(row, variable=var, bg="#ffffff", activebackground="#ffffff",
                             bd=0, highlightthickness=0, padx=0, pady=0, cursor="hand2",
                             state=("normal" if layer is not None else "disabled"),
                             command=(lambda l=layer, v=var: self.on_visible(l, v)) if layer is not None else None)
        chk.grid(row=0, column=2, sticky="w")
        chk.var = var                      # 合成行也放一个等宽复选框，保证各列对齐

        chain = self._chain_cell(row, mask)
        chain.grid(row=0, column=3, sticky="w")

        lph = self._layer_photo(layer) if layer is not None else self._doc_photo()
        lthumb, lhole = _thumb_cell(row, CELL_W, CELL_W, border="#b9b9b9", photo=lph,
                                    glyph="" if lph is not None or layer is None else "▣")
        lthumb.grid(row=0, column=4, padx=(2, 3))

        maskcell = self._mask_cell(row, layer, mask, path)
        maskcell.grid(row=0, column=5, padx=(0, 4))

        name_lbl = tk.Label(row, text=name, bg="#ffffff", anchor="w", fg="#1b1b1b")
        name_lbl.bind("<Double-Button-1>", lambda e, l=layer: self.on_row_double(l))
        name_lbl.grid(row=0, column=6, sticky="we", padx=(2, 2))
        meta_lbl = tk.Label(row, text=meta, bg="#ffffff", fg="#666666", anchor="e")
        meta_lbl.grid(row=0, column=7, sticky="e", padx=(0, 4))

        r = self._rows[iid]
        r.update({"layer": layer,
                  "row": row, "name": name_lbl, "meta": meta_lbl, "chk": chk,
                  "lthumb": lthumb, "mthumb": maskcell, "chain": chain, "mask": mask})

        for w in (row, name_lbl, meta_lbl, lthumb, lhole):
            # 缩略图那个格子内层是 Canvas，不一起绑的话点图片本身不会选中图层
            w.bind("<ButtonPress-1>", lambda e, i=iid: self._row_press(e, i))
            w.bind("<Double-1>", lambda e: self.tab.on_double())
        for w in (lthumb, lhole):          # Ctrl+点缩略图：载入该层轮廓为选区
            # Ctrl = 新建选区；Ctrl+Shift = 加进现有选区；Ctrl+Alt = 从选区减去；Ctrl+Shift+Alt = 取交集
            w.bind("<Control-Button-1>", lambda e, i=iid: self._thumb_ctrl(e, i, "new"))
            w.bind("<Control-Shift-Button-1>", lambda e, i=iid: self._thumb_ctrl(e, i, "add"))
            w.bind("<Control-Alt-Button-1>", lambda e, i=iid: self._thumb_ctrl(e, i, "sub"))
            w.bind("<Control-Shift-Alt-Button-1>", lambda e, i=iid: self._thumb_ctrl(e, i, "int"))
            # 悬停：指针变小手 + 格子内缘画虚线框，提示这块能点着载入选区
            w.bind("<Enter>", lambda e, i=iid: self._thumb_hover(i, True, e))
            w.bind("<Motion>", lambda e, i=iid: self._thumb_hover(i, True, e))
            w.bind("<Leave>", lambda e, i=iid: self._thumb_hover(i, False, e))

    # ---------------- 选中 ----------------
    def select(self, iid, shift=False):
        cur = list(getattr(self, "_sel_set", []) or ([self._sel] if self._sel else []))
        if shift and cur:
            if iid in cur:
                cur = [k for k in cur if k != iid] or [iid]
            else:
                cur.append(iid)
        else:
            cur = [iid]
        self._sel_set = cur
        self._sel = iid if iid in cur else cur[-1]
        self._sel_path = getattr(self, "_rows_path", {}).get(self._sel)
        self._paint_sel()
        self._sync_controls(self.nodes.get(iid))
        tab = getattr(self, "tab", None)
        if tab is not None:
            try:
                import psdedit_ui as _EDU
                tab.after(60, lambda: tab.winfo_exists() and _EDU.refresh_transform_widget(tab))
            except Exception:
                pass

    def _paint_sel(self):
        for k, r in self._rows.items():
            on = (k in self._sel_set)
            bg = SEL_BG if on else "#ffffff"
            fg = "#ffffff" if on else "#1b1b1b"
            mtfg = "#dfe6f0" if on else "#666666"
            for key in ("row", "name", "meta", "lthumb", "chain", "mthumb"):
                w = r.get(key)
                if w is None:
                    continue
                try:
                    w.configure(bg=bg)
                except Exception:
                    pass
                lab = getattr(w, "label", None)
                if lab is not None:
                    try:
                        lab.configure(bg=bg)
                    except Exception:
                        pass
                cv = getattr(w, "canvas", None)
                if cv is not None:                     # 缩略图换成了 Canvas
                    try:
                        cv.configure(bg=bg)
                    except Exception:
                        pass
            r["name"].configure(fg=fg)
            r["meta"].configure(fg=mtfg)
            chk = r.get("chk")
            if chk is not None:
                chk.configure(bg=bg, activebackground=bg)
                for child in chk.winfo_children():
                    child.configure(bg=bg) if "bg" in child.keys() else None
        self._thumb_dash()

    # ---------------- 拖行到图标 ----------------
    DRAG_ICONS = ("trash", "newlayer", "newgroup")

    def _row_press(self, e, iid):
        self._badge_hide()
        self.select(iid, shift=bool(e.state & 0x0001))
        alt = bool(e.state & (0x0008 | 0x20000))     # X11 Mod1 / Tk AltMask
        self._ghost_clear()
        self._drag_src = {"iid": iid, "x": e.x_root, "y": e.y_root,
                          "arm": False, "hot": None, "alt": alt}

    def _icon_at(self, xr, yr):
        for kind in self.DRAG_ICONS:
            w = getattr(self, "tools", {}).get(kind)
            if w is None:
                continue
            try:
                x0, y0 = w.winfo_rootx(), w.winfo_rooty()
                if x0 <= xr < x0 + w.winfo_width() and y0 <= yr < y0 + w.winfo_height():
                    return kind
            except Exception:
                continue
        return None

    def _hl_icon(self, kind, on):
        w = getattr(self, "tools", {}).get(kind)
        if w is None:
            return
        try:
            w.configure(bg=(self.mgr.accent if on else "#f0f0f0"))
        except Exception:
            pass

    def _drag_move(self, e):
        d = getattr(self, "_drag_src", None)
        if not d:
            return
        if not d.get("arm"):
            if abs(e.x_root - d["x"]) < 8 and abs(e.y_root - d["y"]) < 8:
                return
            d["arm"] = True
        if d.get("alt"):                  # Alt：拖到画布上松手 = 复制到指针处
            self._ghost_draw(d["iid"], e.x_root, e.y_root)
            return
        hot = self._icon_at(e.x_root, e.y_root)
        if hot != d.get("hot"):
            self._hl_icon(d.get("hot"), False)
            d["hot"] = hot
            self._hl_icon(hot, True)

    def _drag_drop(self, e):
        d = getattr(self, "_drag_src", None)
        if not d:
            return
        self._drag_src = None
        if d.get("alt"):
            self._ghost_clear()
            if d.get("arm"):
                self._alt_dup_to(e, d)
            return
        hot = d.get("hot")
        self._hl_icon(hot, False)
        if not d.get("arm") or not hot:
            return
        self._drop_icon(hot)

    # ---------------- 缩略图悬停：小手 + 手右下角的小虚线框 ----------------
    BADGE = 16          # 小提示框边长
    BADGE_DX = 11       # 相对指针往右下让出的距离（贴着手形光标右下角）
    BADGE_DY = 11

    def _sel_sym(self, mods):
        ck = bool(mods & 0x0004)
        sk = bool(mods & 0x0001)
        ak = bool(mods & (0x0008 | 0x20000))
        if ck and sk and ak:
            return "\u00d7"      # 交集
        if ck and sk:
            return "\u002b"      # 加进选区
        if ck and ak:
            return "\u2212"      # 从选区减去
        return ""

    def _thumb_hover(self, iid, on, e=None):
        if on:
            self._hover_thumb = iid
            if e is not None:
                self._hover_mods = int(getattr(e, "state", 0) or 0)
                self._badge_show(e.x_root, e.y_root, self._sel_sym(self._hover_mods))
        elif self._hover_thumb == iid:
            self._hover_thumb = None
            self._badge_hide()
        self._thumb_dash()

    def _badge_make(self):
        if getattr(self, "_badge_win", None) is not None:
            return
        win = tk.Toplevel(self)
        win.overrideredirect(True)
        try:
            win.attributes("-topmost", True)
        except Exception:
            pass
        n = self.BADGE
        cv = tk.Canvas(win, width=n, height=n, bg="#FFFFFF", bd=0, highlightthickness=0)
        cv.pack()
        cv.create_rectangle(0, 0, n - 1, n - 1, outline="#1B1B1B", dash=(2, 2), width=1)
        txt = cv.create_text(n // 2, n // 2, text="", fill="#1B1B1B",
                             font=("DejaVu Sans", 9, "bold"))
        win.withdraw()
        self._badge_win, self._badge_cv, self._badge_txt = win, cv, txt

    def _badge_show(self, xr, yr, sym):
        try:
            self._badge_make()
            self._badge_cv.itemconfigure(self._badge_txt, text=sym)
            n = self.BADGE
            x = xr + self.BADGE_DX
            y = yr + self.BADGE_DY
            sw, sh = self._badge_win.winfo_screenwidth(), self._badge_win.winfo_screenheight()
            if x + n > sw:
                x = xr - self.BADGE_DX - n      # 靠右边界时翻到左侧
            if y + n > sh:
                y = yr - self.BADGE_DY - n
            self._badge_win.geometry("+%d+%d" % (int(x), int(y)))
            self._badge_win.deiconify()
            self._badge_win.lift()
        except Exception:
            pass

    def _badge_hide(self):
        win = getattr(self, "_badge_win", None)
        if win is not None:
            try:
                win.withdraw()
            except Exception:
                pass

    def _thumb_dash(self):
        # 小提示框已经挪到独立的浮窗上（缩略图格子只有 32px，框放进去会被手形光标挡住）
        for k, r in self._rows.items():
            cell = r.get("lthumb")
            cv = getattr(cell, "canvas", None) if cell is not None else None
            if cv is not None:
                try:
                    cv.delete("dash")
                except Exception:
                    pass

    # ---------------- Ctrl+点缩略图：载入轮廓选区 ----------------
    def _thumb_ctrl(self, e, iid, mode="new"):
        import numpy as np
        import psdedit as E
        tab = self._doc_tab()
        lay = (self._rows.get(iid) or {}).get("layer")
        if tab is None or lay is None:
            return "break"                     # 合成行没有图层，直接吞掉事件
        src, left, top = E.layer_pixels(lay)
        if src is None:
            tab.studio.status("「%s」是组，没有像素轮廓" % getattr(lay, "name", "?"))
            return "break"
        a = np.array(src.split()[-1])          # alpha = 图层轮廓
        h, w = a.shape
        m = np.zeros((tab.psd.height, tab.psd.width), bool)
        x0, y0 = max(0, left), max(0, top)
        x1, y1 = min(tab.psd.width, left + w), min(tab.psd.height, top + h)
        if x1 > x0 and y1 > y0:
            m[y0:y1, x0:x1] = a[y0 - top:y1 - top, x0 - left:x1 - left] > 0
        if not m.any():
            tab.studio.status("「%s」的轮廓为空" % lay.name)
            return "break"
        import psdmenus as M
        cur = getattr(tab, "selarr", None)
        cur = None if cur is None else np.asarray(cur, bool)
        if mode == "add":                 # Ctrl+Shift：并集
            out = m if cur is None else (cur | m)
            note = "已把图层「%s」轮廓加进现有选区（共 %d px）" % (lay.name, int(out.sum()))
        elif mode == "sub":               # Ctrl+Alt：差集
            out = (np.ones_like(m) if cur is None else cur) & (~m)
            note = "已从现有选区中减去图层「%s」轮廓（剩 %d px）" % (lay.name, int(out.sum()))
        elif mode == "int":               # Ctrl+Shift+Alt：交集
            out = m if cur is None else (cur & m)
            note = "已与图层「%s」轮廓取交集（共 %d px）" % (lay.name, int(out.sum()))
        else:                             # Ctrl：新建
            out = m
            note = "已载入图层「%s」轮廓为选区（%d px）" % (lay.name, int(out.sum()))
        M._set_mask(tab, out, note)
        return "break"

    # ---------------- Alt 拖动：复制到指针处 ----------------
    GHOST = "pfdrag_ghost"

    def _doc_tab(self):
        tab = getattr(self, "tab", None)
        return tab if (tab is not None and hasattr(tab, "canvas")) else None

    def _canvas_hit(self, tab, xr, yr):
        """屏幕坐标 -> 文档坐标；不在画布范围内返回 None。"""
        try:
            cv = tab.canvas
            cx = xr - cv.winfo_rootx()
            cy = yr - cv.winfo_rooty()
            if not (0 <= cx < cv.winfo_width() and 0 <= cy < cv.winfo_height()):
                return None
            return (int((cx - tab.ox) / tab.scale), int((cy - tab.oy) / tab.scale))
        except Exception:
            return None

    def _ghost_clear(self, tab=None):
        tab = tab or self._doc_tab()
        if tab is None:
            return
        try:
            tab.canvas.delete(self.GHOST)
        except Exception:
            pass

    def _ghost_draw(self, iid, xr, yr):
        import psdedit as E
        tab = self._doc_tab()
        if tab is None:
            return
        self._ghost_clear(tab)
        lay = (self._rows.get(iid) or {}).get("layer")
        if lay is None:
            return
        src, left, top = E.layer_pixels(lay)
        if src is None:
            return
        pt = self._canvas_hit(tab, xr, yr)
        if pt is None:
            return
        w, h = src.size
        nx, ny = self._place(left, top, w, h, pt[0], pt[1], tab.psd.width, tab.psd.height)
        x0 = tab.ox + nx * tab.scale
        y0 = tab.oy + ny * tab.scale
        x1 = x0 + w * tab.scale
        y1 = y0 + h * tab.scale
        for dx, dy, col in ((0, 0, "#000000"), (1, 1, "#FFFFFF")):
            tab.canvas.create_rectangle(x0 + dx, y0 + dy, x1 - dx, y1 - dy,
                                        outline=col, dash=(4, 3), width=1,
                                        tags=self.GHOST)

    @staticmethod
    def _place(left, top, w, h, ix, iy, cw, ch):
        """把 w×h 的块居中摆到指针 (ix,iy)，再夹进画布内。"""
        nx = int(ix - w // 2)
        ny = int(iy - h // 2)
        nx = 0 if cw <= w else max(0, min(nx, cw - w))
        ny = 0 if ch <= h else max(0, min(ny, ch - h))
        return nx, ny

    def _alt_dup_to(self, e, d):
        import psdedit as E
        import psdlayers_ui as U
        from psd_tools.api.layers import PixelLayer
        tab = self._doc_tab()
        if tab is None:
            return
        pt = self._canvas_hit(tab, e.x_root, e.y_root)
        if pt is None:
            tab.studio.status("Alt 拖动：要把图层拖到画布上再松手")
            return
        lays = self.selected_layers()
        if not lays:
            return
        # 以按下那一行为基准算整体位移，多选时整批保持相对位置
        base = (self._rows.get(d["iid"]) or {}).get("layer") or lays[0]
        src0, l0, t0 = E.layer_pixels(base)
        if src0 is None:
            src0, l0, t0 = E.layer_pixels(lays[0])
            if src0 is None:
                tab.studio.status("选中的图层没有像素，复制不了")
                return
        dx = pt[0] - (l0 + src0.width // 2)
        dy = pt[1] - (t0 + src0.height // 2)
        made = []
        for lay in lays:
            if lay.is_group():
                continue
            try:
                src, left, top = E.layer_pixels(lay)
                if src is None:
                    continue
                w, h = src.size
                nx, ny = self._place(left, top, w, h, left + dx + w // 2,
                                     top + dy + h // 2, tab.psd.width, tab.psd.height)
                dup = PixelLayer.frompil(src.copy(), tab.psd, "tmp", top=ny, left=nx)
                try:                       # RGB 文档里 frompil 会把 alpha 拍平，补回来
                    E._keep_alpha(dup, src.copy())
                except Exception:
                    pass
                dup.name = f"{lay.name} 副本"
                j, cur = self._root_entry(tab, lay)
                # psd 的根列表是「底 -> 顶」，插到 +1 才是叠在源层上面
                tab.psd.insert((len(list(tab.psd)) if j is None else j) + 1, dup)
                made.append(dup)
            except Exception:
                pass
        if not made:
            tab.studio.status("选中的图层没有像素，复制不了")
            return
        U.after_layer_change(tab, "Alt 拖动复制了 %d 个图层到 (%d, %d)"
                             % (len(made), pt[0], pt[1]), reselect=made[-1])

    def selected_layers(self):
        ids = list(getattr(self, "_sel_set", []) or ([self._sel] if self._sel else []))
        out = []
        for i in ids:
            lay = (self._rows.get(i) or {}).get("layer")
            if lay is None:
                lay = self.nodes.get(i)
            if lay is None:
                lay = (getattr(self.tab, "nodes", None) or {}).get(i)
            if lay is not None:
                out.append(lay)
        return out

    def _drop_icon(self, kind):
        tab = self._tab_or_status()
        lays = self.selected_layers()
        if tab is None or not lays:
            return
        if kind == "trash":
            self._delete_many(tab, lays)
        elif kind == "newlayer":
            self._dup_many(tab, lays)
        elif kind == "newgroup":
            self._group_many(tab, lays)

    def _delete_many(self, tab, lays):
        import psdlayers_ui as U
        names = []
        for lay in lays:
            if U.is_background(tab, lay):
                continue
            parent = getattr(lay, "parent", None)
            try:
                if parent is not None and parent.is_group():
                    parent.remove(lay)
                else:
                    j, cur = self._root_entry(tab, lay)
                    if cur is not None:
                        tab.psd.remove(cur)
                names.append(lay.name)
            except Exception:
                pass
        if not names:
            tab.studio.status("选中的是锁定背景，不能直接删")
            return
        U.after_layer_change(tab, "已删除 %d 个图层：%s" % (len(names), "、".join(names)))

    def _dup_many(self, tab, lays):
        import psdedit as E
        from psd_tools.api.layers import PixelLayer
        made = []
        for lay in lays:
            if lay.is_group():
                continue
            try:
                src, left, top = E.layer_pixels(lay)
                if src is None:
                    continue
                dup = PixelLayer.frompil(src.copy(), tab.psd, "tmp", top=top, left=left)
                dup.name = f"{lay.name} 副本"
                tab.psd.insert(list(tab.psd).index(lay), dup)
                made.append(dup)
            except Exception:
                pass
        import psdlayers_ui as U
        if not made:
            tab.studio.status("组没有像素可复制，先选像素图层")
            return
        U.after_layer_change(tab, "已复制 %d 个图层" % len(made), reselect=made[-1])

    @staticmethod
    def _root_entry(tab, lay):
        """在 psd 根列表里按「同一对象/同一 record」找到当前这一份对象，
        返回 (index, 该列表里的对象)。psd_tools 每次迭代可能给出新包装对象，
        直接 remove 旧对象会找不到。"""
        rec = getattr(lay, "_record", None)
        for i, l in enumerate(list(tab.psd)):
            if l is lay:
                return i, l
            if rec is not None and getattr(l, "_record", None) is rec:
                return i, l
        return None, None

    def _group_many(self, tab, lays):
        import psdlayers_ui as U
        from psd_tools.api.layers import Group
        try:
            entries = []
            for lay in lays:
                i, fresh = self._root_entry(tab, lay)
                if fresh is not None:
                    entries.append((i, fresh))
                else:
                    parent = getattr(lay, "parent", None)
                    if parent is not None and parent.is_group():
                        entries.append((None, lay))
            if not entries:
                tab.studio.status("建组失败：找不到要移动的图层")
                return
            anchor = max((i for i, _ in entries if i is not None), default=len(list(tab.psd)) - 1)
            # Group.new 直接把中文名写进 psd 记录，psd_tools 存盘时 macroman 编不出来会崩；
            # 先用 ASCII 建，再走 .name 属性（会自动进 luni 并留安全占位名）。
            grp = Group.new(name="Group")
            grp.name = U._next_name(tab, "组")
            tab.psd.insert(min(anchor + 1, len(list(tab.psd))), grp)
            moved = 0
            for i, fresh in entries:
                parent = getattr(fresh, "parent", None)
                if parent is not None and parent.is_group():
                    parent.remove(fresh)
                else:
                    j, cur = self._root_entry(tab, fresh)
                    if cur is not None:
                        tab.psd.remove(cur)
                grp.append(fresh)
                moved += 1
            U.after_layer_change(tab, "已建组「%s」，放进 %d 个图层" % (grp.name, moved),
                                 reselect=grp)
        except Exception as ex:
            tab.studio.status("建组失败：%s" % ex)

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
        self.op_scale.configure(state="normal")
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

    def on_link(self, mask):
        mask.linked = not mask.linked
        self.tab.mark_dirty()
        self.tab.refresh()
        self.tab.studio.status(
            f"蒙版{'已链接到图层（跟图层一起动）' if mask.linked else '已取消链接（图层动、蒙版不动）'}")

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

    # ---- 蒙版入口 ----
    def open_mask(self, layer):
        try:
            import psdlayers_ui as LUI
            LUI.open_mask_dialog(self.tab, layer)
        except Exception as e:
            self.tab.studio.status(f"打开蒙版对话框失败：{type(e).__name__}: {e}")

    def mask_menu(self, event, layer, mask):
        import psdlayers_ui as LUI
        LUI.mask_context_menu(self.tab, layer, event)

    def _on_op_drag(self, _=None):
        self.op_lbl.configure(text=f"{self.op_var.get():.0f}%")

    def _targets(self):
        """当前操作对象：多选就整批，单选就那一个。"""
        lays = self.selected_layers()
        if lays:
            return lays
        layer = self.active()
        return [layer] if layer is not None else []

    def apply_opacity(self):
        lays = self._targets()
        if not lays:
            return
        pct = int(round(self.op_var.get()))
        try:
            for layer in lays:
                layer.opacity = int(round(pct / 100 * 255))
        except Exception as e:
            self.tab.studio.status(f"设置不透明度失败：{e}")
            return
        self.tab.mark_dirty()
        self.tab.refresh()
        who = ("「%s」" % lays[0].name) if len(lays) == 1 else ("%d 个图层" % len(lays))
        self.tab.studio.status(f"{who}不透明度 → {pct}%")

    def apply_blend(self):
        lays = self._targets()
        if not lays:
            return
        name = self.blend_var.get()
        try:
            from psd_tools.constants import BlendMode
            for layer in lays:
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
        who = ("「%s」" % lays[0].name) if len(lays) == 1 else ("%d 个图层" % len(lays))
        self.tab.studio.status(f"{who}混合模式 → {name}")

    def active(self):
        nodes = getattr(self.tab, "nodes", None) or self.nodes
        lay = nodes.get(self._sel)
        if lay is None or lay.is_group():
            return None
        return lay

    # ---------------- Treeview 兼容层 ----------------
    def selection(self):
        if getattr(self, "_sel_set", None):
            return tuple(self._sel_set)
        return (self._sel,) if self._sel else ()

    def selection_set(self, iid):
        if iid in self._rows:
            self.select(iid)

    def get_children(self):
        return list(self._order)

    def see(self, iid):
        row = self._rows.get(iid, {}).get("row")
        if row is None:
            return
        total = max(self.inner.winfo_height(), 1)
        y = row.winfo_y()
        self.canvas.yview_moveto(max(0.0, (y - ROW_H * 3) / total))

    def delete(self, *a):
        pass
