#!/usr/bin/env python3
"""psdpathpanel —— 路径面板（Photoshop 的“路径”页签）

列出当前文档里的每条路径：点名、锚点数、开放/闭合、当前选中。
· Shift 可多选
· 把行拖到底部图标上立刻执行：删除 / 复制 / 新建
底部一排：选区 / 填充 / 描边 / 删除 / 复制 / 新建 / 改名
"""

import copy
import tkinter as tk
from tkinter import simpledialog

import psdtoolkit as TK


ICON_BG = "#3A3A3A"
ICON_HI = "#3A6EA5"


def _icon(parent, kind, cmd, tip=""):
    """底部图标按钮：22×22 的 Canvas，用线条画出 PS 那套小图标。"""
    n = 22
    cv = tk.Canvas(parent, width=n, height=n, bg=ICON_BG, bd=0,
                   highlightthickness=0, cursor="hand2")
    fg = "#E8E8E8"

    def draw():
        cv.delete("all")
        if kind == "fill":                     # 填充路径：实心圆
            cv.create_oval(5, 5, 17, 17, fill=fg, outline=fg)
        elif kind == "stroke":                 # 描边路径：粗圈
            cv.create_oval(5, 5, 17, 17, outline=fg, width=2)
        elif kind == "sel":                    # 路径→选区：虚线圈
            cv.create_oval(4, 4, 18, 18, outline=fg, width=1, dash=(2, 2))
        elif kind == "tosel":                  # 选区→路径：虚线圈 + 里头的锚点
            cv.create_oval(4, 4, 18, 18, outline=fg, width=1, dash=(2, 2))
            cv.create_rectangle(9, 9, 13, 13, outline=fg, width=1)
        elif kind == "dup":                    # 复制：两个叠方块
            cv.create_rectangle(4, 4, 13, 13, outline=fg, width=1)
            cv.create_rectangle(8, 8, 17, 17, outline=fg, width=1)
        elif kind == "new":                    # 新建：方块 + 加号
            cv.create_rectangle(4, 4, 17, 17, outline=fg, width=1)
            cv.create_line(10, 7, 10, 15, fill=fg)
            cv.create_line(6, 11, 14, 11, fill=fg)
        elif kind == "del":                    # 删除：垃圾桶
            cv.create_rectangle(6, 8, 16, 18, outline=fg, width=1)
            cv.create_line(4, 8, 18, 8, fill=fg)
            cv.create_line(9, 4, 13, 4, fill=fg)
            cv.create_line(9, 10, 9, 16, fill=fg)
            cv.create_line(13, 10, 13, 16, fill=fg)
        elif kind == "ren":                    # 改名：铅笔
            cv.create_line(6, 16, 15, 7, fill=fg, width=2)
            cv.create_line(15, 7, 17, 5, fill=fg, width=2)
            cv.create_line(6, 16, 9, 15, fill=fg)
    draw()
    cv.tip = tip

    def on_click(e):
        cmd()
        return "break"
    cv.bind("<Button-1>", on_click)
    cv.bind("<Enter>", lambda e: cv.configure(bg=ICON_HI))
    cv.bind("<Leave>", lambda e: cv.configure(bg=ICON_BG))
    return cv


def _trace_contour(m):
    """二值掩膜的**外轮廓**（Moore 邻域追踪），返回 [(x, y)] 闭合点列（像素角坐标）。"""
    import numpy as np
    m = np.asarray(m, bool)
    ys, xs = np.where(m)
    if len(xs) == 0:
        return []
    h, w = m.shape
    y0 = int(ys.min())
    x0 = int(xs[ys == y0].min())                # 最上一行里最左的实心像素
    # 从 (x0, y0) 这个像素格子的左上角起走，沿外边界 Moore 追踪
    nbr = [(-1, 0), (-1, -1), (0, -1), (1, -1), (1, 0), (1, 1), (0, 1), (-1, 1)]
    pts = [(x0, y0)]
    cx, cy = x0, y0
    prev = (cx - 1, cy)                         # 假想的“来路”
    for _ in range(4 * int(m.sum()) + 64):
        # 从 prev 方向的下一个邻居开始顺时针找第一个实心邻居
        d0 = nbr.index(((prev[0] - cx), (prev[1] - cy))) if ((prev[0] - cx), (prev[1] - cy)) in nbr else 0
        found = None
        for k in range(1, 9):
            dx, dy = nbr[(d0 + k) % 8]
            nx, ny = cx + dx, cy + dy
            if 0 <= nx < w and 0 <= ny < h and m[ny, nx]:
                found = (nx, ny, (cx + nbr[(d0 + k - 1) % 8][0], cy + nbr[(d0 + k - 1) % 8][1]))
                break
        if found is None:
            break
        cx, cy, prev = found
        pts.append((cx, cy))
        if (cx, cy) == (x0, y0) and len(pts) > 2:
            break
    return pts


def _dp(pts, eps):
    """Douglas–Peucker 折线简化（开放折线）。"""
    import math
    if len(pts) < 3:
        return list(pts)
    keep = [False] * len(pts)
    keep[0] = keep[-1] = True
    stack = [(0, len(pts) - 1)]
    while stack:
        i, j = stack.pop()
        if j <= i + 1:
            continue
        ax, ay = pts[i]
        bx, by = pts[j]
        dx, dy = bx - ax, by - ay
        norm = math.hypot(dx, dy) or 1e-9
        best, bi = -1.0, -1
        for k in range(i + 1, j):
            px, py = pts[k]
            d = abs(dy * (px - ax) - dx * (py - ay)) / norm
            if d > best:
                best, bi = d, k
        if best > eps and bi > 0:
            keep[bi] = True
            stack.append((i, bi))
            stack.append((bi, j))
    return [p for p, k in zip(pts, keep) if k]


def _simplify_ring(pts, eps=1.6):
    """闭合环简化：环上取最远的两点劈成两条折线各自 DP。"""
    if len(pts) < 4:
        return pts
    a = 0
    import math
    best, bi = -1.0, 0
    ax, ay = pts[0]
    for k, (px, py) in enumerate(pts):
        d = (px - ax) ** 2 + (py - ay) ** 2
        if d > best:
            best, bi = d, k
    seg1 = _dp(pts[:bi + 1], eps)
    seg2 = _dp(pts[bi:] + [pts[0]], eps)
    return seg1[:-1] + seg2[:-1]


class PathsPanel(tk.Frame):
    def __init__(self, master, studio):
        bg = master.cget("bg") or "#2B2B2B"
        super().__init__(master, bg=bg, bd=0, highlightthickness=0)
        self.studio = studio
        self._rows = []
        self._drag_src = None
        self._sel_set = []          # 多选的路径下标（升序）
        self._hover = False
        self._holder = tk.Frame(self, bg=bg)
        self._holder.pack(side="top", fill="both", expand=True, padx=(2, 0), pady=(2, 0))
        self._sc = tk.Canvas(self._holder, bg="#F3F3F3", bd=0, highlightthickness=0)
        self._sb = tk.Scrollbar(self._holder, orient="vertical", command=self._sc.yview)
        self._sc.configure(yscrollcommand=self._sb.set)
        self._sc.pack(side="left", fill="both", expand=True)
        self._sb.pack(side="right", fill="y")
        self._inner = tk.Frame(self._sc, bg="#F3F3F3")
        self._win = self._sc.create_window((0, 0), window=self._inner, anchor="nw")
        self._inner.bind("<Configure>",
                         lambda e: self._sc.configure(scrollregion=self._sc.bbox("all")))
        self._sc.bind("<Configure>",
                      lambda e: self._sc.itemconfigure(self._win, width=e.width))
        self.bind("<Enter>", lambda e: setattr(self, "_hover", True))
        self.bind("<Leave>", lambda e: setattr(self, "_hover", False))
        tk.Frame(self, bg="#3A3A3A", height=1).pack(side="bottom", fill="x")
        self.bar = tk.Frame(self, bg=bg)
        self.bar.pack(side="bottom", fill="x", pady=(3, 3))
        self.btns = {}
        for key, kind, fn in (("fill", "fill", self.fill),
                              ("stroke", "stroke", self.stroke),
                              ("sel", "sel", self.to_sel),
                              ("tosel", "tosel", self.to_path),
                              ("new", "new", self.new_path),
                              ("del", "del", self.delete),
                              ("dup", "dup", self.duplicate),
                              ("ren", "ren", self.rename)):
            b = _icon(self.bar, kind, fn)
            b.pack(side="left", padx=(2, 0), pady=1)
            self.btns[key] = b
        # Delete 只在指针停在列表上时生效（否则会抢全应用的删除键）
        self._holder.bind_all("<Delete>", self._on_delete_key, add="+")
        try:                      # 拖行到图标：全局跟踪指针
            self.bind_all("<B1-Motion>", self._drag_move, add="+")
            self.bind_all("<ButtonRelease-1>", self._drag_drop, add="+")
        except Exception:
            pass
        self.after(120, self.refresh)

    # ---------- 数据 ----------
    def _tab(self):
        return self.studio.current()

    def _paths(self, tab):
        if tab is None:
            return []
        try:
            return TK._paths(tab)
        except Exception:
            return []

    def _sel(self, tab):
        idx = getattr(tab, "_path_sel", None)
        if idx is None:
            idx = TK._st(tab).get("pen_cur")
        return idx

    ROW_BG = "#F3F3F3"
    SEL_BG = "#3A6EA5"

    def refresh(self):
        tab = self._tab()
        paths = self._paths(tab)
        cur = self._sel(tab) if tab is not None else None
        for w in list(self._inner.winfo_children()):
            w.destroy()
        self._rows = list(range(len(paths)))
        keep = [i for i in getattr(self, "_sel_set", []) if i < len(paths)]
        if not keep and isinstance(cur, int) and 0 <= cur < len(paths):
            keep = [cur]
        self._sel_set = keep
        for i, p in enumerate(paths):
            self._mk_row(i, p, paths)
        if not paths:
            tk.Label(self._inner, text="（还没有路径：用钢笔或自由钢笔勾一条）",
                     bg=self.ROW_BG, fg="#7A7A7A", anchor="w",
                     font=("", 9)).pack(fill="x")
        try:
            self._inner.update_idletasks()
            self._sc.configure(scrollregion=self._sc.bbox("all"))
        except Exception:
            pass

    def _mk_row(self, i, p, paths):
        """一行：左边路径预览缩略图，右边名称/点数/开闭。"""
        n = len(p.get("anchors") or [])
        name = p.get("name") or ("工作路径" if i == len(paths) - 1 else "路径 %d" % (i + 1))
        state = "闭合" if p.get("closed") else "开放"
        sel = i in self._sel_set
        bg = self.SEL_BG if sel else self.ROW_BG
        fg = "#FFFFFF" if sel else "#1B1B1B"
        row = tk.Frame(self._inner, bg=bg)
        row.pack(fill="x", pady=(0, 1))
        cell = tk.Frame(row, width=36, height=36, bg=bg)
        cell.pack(side="left", padx=(4, 6), pady=1)
        cell.pack_propagate(False)
        cv = tk.Canvas(cell, width=32, height=32, bg="#FFFFFF", bd=0,
                       highlightthickness=1, highlightbackground="#C8C8C8",
                       cursor="hand2")
        cv.pack()
        self._draw_prev(cv, p, "#3A6EA5")
        lbl = tk.Label(row, text="%s   %d 点 · %s" % (name, n, state), bg=bg, fg=fg,
                       anchor="w", font=("", 9), cursor="hand2")
        lbl.pack(side="left", fill="x", expand=True, padx=(0, 4))
        for w in (row, cell, cv, lbl):
            w.bind("<ButtonPress-1>", lambda e, k=i: self._row_click(e, k))
            w.bind("<Double-Button-1>", lambda e, k=i: self._rename_idx(k))

    def _draw_prev(self, cv, p, col="#3A6EA5"):
        """把一条路径按包围盒等比缩进 32×32 的格子里画出来。"""
        anchors = p.get("anchors") or []
        if not anchors:
            return
        xs = [a["x"] for a in anchors]
        ys = [a["y"] for a in anchors]
        w = max(1.0, max(xs) - min(xs))
        h = max(1.0, max(ys) - min(ys))
        pad = 4
        s = min((32 - 2 * pad) / w, (32 - 2 * pad) / h)
        cx = (min(xs) + max(xs)) / 2.0
        cy = (min(ys) + max(ys)) / 2.0

        def px(x):
            return 16 + (x - cx) * s

        def py(y):
            return 16 + (y - cy) * s
        pts = []
        for x, y in ((a["x"], a["y"]) for a in anchors):
            pts.extend([px(x), py(y)])
        if len(pts) >= 6 and p.get("closed"):
            pts.extend([pts[0], pts[1]])
        if len(pts) >= 4:
            cv.create_line(pts, fill=col, width=1)
        else:
            cv.create_oval(px(xs[0]) - 1, py(ys[0]) - 1, px(xs[0]) + 1, py(ys[0]) + 1,
                           outline=col)

    def _row_click(self, e, i):
        tab = self._tab()
        if tab is None:
            return
        if bool(e.state & 0x0001) and self._sel_set:        # Shift：加/减选
            if i in self._sel_set:
                self._sel_set = [k for k in self._sel_set if k != i] or [i]
            else:
                self._sel_set = sorted(self._sel_set + [i])
        else:
            self._sel_set = [i]
        tab._path_sel = i
        TK._st(tab).pop("pen_drag", None)
        TK._draw_paths(tab)
        self.refresh()
        paths = self._paths(tab)
        if 0 <= i < len(paths):
            self.studio.status("选中路径 %d（%d 个锚点，%s）" % (
                i + 1, len(paths[i]["anchors"]),
                "闭合" if paths[i].get("closed") else "开放"))
        self._drag_src = {"idx": i, "x": e.x_root, "y": e.y_root,
                          "arm": False, "hot": None}

    def _rename_idx(self, i):
        tab = self._tab()
        paths = self._paths(tab) if tab is not None else []
        if not (0 <= i < len(paths)):
            return
        self._sel_set = [i]
        try:
            tab._path_sel = i
        except Exception:
            pass
        self.rename()

    def _on_delete_key(self, e=None):
        if not getattr(self, "_hover", False):
            return None
        self.delete()
        return "break"

    def _picked(self, tab=None):
        """当前多选的路径下标（升序）。"""
        tab = tab or self._tab()
        if tab is None:
            return []
        n = len(self._paths(tab))
        sel = [int(i) for i in getattr(self, "_sel_set", []) if int(i) < n]
        if sel:
            return sorted(set(sel))
        cur = self._sel(tab)
        return [cur] if isinstance(cur, int) and cur < n else []

    # ---------- 拖行到图标 ----------
    DRAG_ICONS = ("del", "dup", "new")

    def _icon_at(self, xr, yr):
        for kind in self.DRAG_ICONS:
            w = self.btns.get(kind)
            if w is None:
                continue
            try:
                x0, y0 = w.winfo_rootx(), w.winfo_rooty()
                if x0 <= xr < x0 + w.winfo_width() and y0 <= yr < y0 + w.winfo_height():
                    return kind
            except Exception:
                continue
        return None

    def _hl(self, kind, on):
        w = self.btns.get(kind)
        if w is None:
            return
        try:
            w.configure(bg=(ICON_HI if on else ICON_BG))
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
        hot = self._icon_at(e.x_root, e.y_root)
        if hot != d.get("hot"):
            self._hl(d.get("hot"), False)
            d["hot"] = hot
            self._hl(hot, True)

    def _drag_drop(self, e):
        d = getattr(self, "_drag_src", None)
        if not d:
            return
        self._drag_src = None
        hot = d.get("hot")
        self._hl(hot, False)
        if not d.get("arm") or not hot:
            return
        tab = self._tab()
        if tab is None:
            return
        if hot == "new":
            self.new_path()
            return
        idxs = self._picked(tab)
        if not idxs:
            return
        if hot == "del":
            self._delete_idxs(tab, idxs)
        elif hot == "dup":
            self._dup_idxs(tab, idxs)

    # ---------- 动作 ----------
    def _act(self, how):
        tab = self._tab()
        if tab is None:
            self.studio.status("先打开一个文档")
            return
        idx = self._sel(tab)
        if idx is None:
            self.studio.status("先在列表里选一条路径")
            return
        tab._path_sel = idx
        TK._pen_method(tab, how)
        self.refresh()

    def to_sel(self):
        self._act("sel")

    def fill(self):
        self._act("fill")

    def stroke(self):
        self._act("stroke")

    def to_path(self):
        """把当前选区（真轮廓掩膜）转成一条闭合路径。"""
        tab = self._tab()
        if tab is None:
            self.studio.status("先打开一个文档")
            return
        mask = getattr(tab, "selarr", None)
        if mask is None:
            self.studio.status("先在画布上做一个选区，再转成路径")
            return
        try:
            pts = _trace_contour(mask)
        except Exception as ex:
            self.studio.status("轮廓追踪失败：%s" % ex)
            return
        if len(pts) < 4:
            self.studio.status("选区太小，转不成路径")
            return
        pts = _simplify_ring(pts, 1.6)
        anchors = [{"x": float(x), "y": float(y),
                    "hin": (float(x), float(y)), "hout": (float(x), float(y))}
                   for x, y in pts]
        paths = TK._paths(tab)
        paths.append({"anchors": anchors, "closed": True,
                      "name": "路径 %d" % (len(paths) + 1)})
        tab._path_sel = len(paths) - 1
        TK._draw_paths(tab)
        self.refresh()
        self.studio.status("已把选区转换成路径（%d 个锚点）" % len(anchors))

    def _delete_idxs(self, tab, idxs):
        paths = self._paths(tab)
        names = []
        for i in sorted(set(idxs), reverse=True):
            if 0 <= i < len(paths):
                p = paths.pop(i)
                names.append(p.get("name") or "路径 %d" % (i + 1))
        try:
            tab._path_sel = None
        except Exception:
            pass
        TK._draw_paths(tab)
        self.refresh()
        self.studio.status("已删除 %d 条路径：%s" % (len(names), "、".join(names)))

    def _dup_idxs(self, tab, idxs):
        paths = self._paths(tab)
        made = 0
        for i in sorted(set(idxs)):
            if not (0 <= i < len(paths)):
                continue
            src = paths[i]
            dup = copy.deepcopy(src)
            base = src.get("name") or "路径 %d" % (i + 1)
            dup["name"] = "%s 副本" % base
            paths.insert(i + 1, dup)
            made += 1
        TK._draw_paths(tab)
        self.refresh()
        self.studio.status("已复制 %d 条路径" % made)

    def delete(self):
        tab = self._tab()
        if tab is None:
            return
        idxs = self._picked(tab)
        if not idxs:
            self.studio.status("先在列表里选一条路径")
            return
        self._delete_idxs(tab, idxs)

    def duplicate(self):
        tab = self._tab()
        if tab is None:
            return
        idxs = self._picked(tab)
        if not idxs:
            self.studio.status("先在列表里选一条路径")
            return
        self._dup_idxs(tab, idxs)

    def new_path(self):
        tab = self._tab()
        if tab is None:
            return
        paths = self._paths(tab)
        paths.append({"anchors": [], "closed": False,
                      "name": "路径 %d" % (len(paths) + 1)})
        tab._path_sel = len(paths) - 1
        TK._draw_paths(tab)
        self.refresh()
        self.studio.status("已新建空路径，用钢笔点几下就能成形")

    def rename(self):
        tab = self._tab()
        if tab is None:
            return
        idx = self._sel(tab)
        paths = self._paths(tab)
        if idx is None or idx >= len(paths):
            self.studio.status("先在列表里选一条路径")
            return
        old = paths[idx].get("name") or "路径 %d" % (idx + 1)
        name = simpledialog.askstring("路径改名", "路径名称：", initialvalue=old, parent=self)
        if not name:
            return
        paths[idx]["name"] = name.strip()
        self.refresh()
        self.studio.status("路径已改名为「%s」" % paths[idx]["name"])
