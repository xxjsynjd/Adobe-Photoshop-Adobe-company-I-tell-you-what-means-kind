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


class PathsPanel(tk.Frame):
    def __init__(self, master, studio):
        bg = master.cget("bg") or "#2B2B2B"
        super().__init__(master, bg=bg, bd=0, highlightthickness=0)
        self.studio = studio
        self._rows = []
        self._drag_src = None
        self.lb = tk.Listbox(self, activestyle="none", exportselection=False,
                             selectmode="extended",
                             bd=0, highlightthickness=0,
                             bg=bg, fg="#D4D4D4", selectbackground="#3A6EA5",
                             selectforeground="#FFFFFF", font=("", 9))
        self.lb.pack(side="top", fill="both", expand=True, padx=(2, 0), pady=(2, 0))
        sb = tk.Scrollbar(self, orient="vertical", command=self.lb.yview)
        sb.pack(side="right", fill="y")
        self.lb.configure(yscrollcommand=sb.set)
        tk.Frame(self, bg="#3A3A3A", height=1).pack(side="bottom", fill="x")
        self.bar = tk.Frame(self, bg=bg)
        self.bar.pack(side="bottom", fill="x", pady=(3, 3))
        self.btns = {}
        for key, text, fn in (("sel", "选区", self.to_sel),
                              ("fill", "填充", self.fill),
                              ("stroke", "描边", self.stroke),
                              ("del", "删除", self.delete),
                              ("dup", "复制", self.duplicate),
                              ("new", "新建", self.new_path),
                              ("ren", "改名", self.rename)):
            b = tk.Button(self.bar, text=text, bd=0, relief="flat", padx=4, pady=2,
                          bg="#3A3A3A", fg="#E8E8E8", activebackground="#3A6EA5",
                          activeforeground="#FFFFFF", command=fn,
                          font=("", 9), cursor="hand2")
            b.pack(side="left", padx=(3, 0))
            self.btns[key] = b
        self.lb.bind("<<ListboxSelect>>", self._on_pick)
        self.lb.bind("<Double-Button-1>", lambda e: self.rename())
        self.lb.bind("<Delete>", lambda e: (self.delete(), "break")[1])
        self.lb.bind("<ButtonPress-1>", self._row_press)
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

    def refresh(self):
        tab = self._tab()
        paths = self._paths(tab)
        cur = self._sel(tab) if tab is not None else None
        self.lb.delete(0, "end")
        self._rows = []
        for i, p in enumerate(paths):
            n = len(p.get("anchors") or [])
            state = "闭合" if p.get("closed") else "开放"
            name = p.get("name") or ("工作路径" if i == len(paths) - 1 else "路径 %d" % (i + 1))
            self.lb.insert("end", "%s   %d 点 · %s" % (name, n, state))
            self._rows.append(i)
        if cur is not None and 0 <= cur < len(paths):
            self.lb.selection_clear(0, "end")
            self.lb.selection_set(cur)
            self.lb.see(cur)
        if not paths:
            self.lb.insert("end", "（还没有路径：用钢笔或自由钢笔勾一条）")
            self.lb.itemconfigure(0, foreground="#7A7A7A")

    def _picked(self, tab=None):
        """当前多选的路径下标（升序）。"""
        tab = tab or self._tab()
        if tab is None:
            return []
        n = len(self._paths(tab))
        sel = [int(i) for i in self.lb.curselection() if int(i) < n]
        if sel:
            return sel
        cur = self._sel(tab)
        return [cur] if isinstance(cur, int) and cur < n else []

    def _on_pick(self, event=None):
        tab = self._tab()
        if tab is None:
            return
        sel = self.lb.curselection()
        if not sel or not self._paths(tab):
            return
        i = int(sel[0])
        if i >= len(self._paths(tab)):
            return
        tab._path_sel = i
        TK._st(tab).pop("pen_drag", None)
        TK._draw_paths(tab)
        self.studio.status("选中路径 %d（%d 个锚点，%s）" % (
            i + 1, len(TK._paths(tab)[i]["anchors"]),
            "闭合" if TK._paths(tab)[i].get("closed") else "开放"))

    # ---------- 拖行到图标 ----------
    DRAG_ICONS = ("del", "dup", "new")

    def _row_press(self, e):
        try:
            idx = self.lb.nearest(e.y)
        except Exception:
            return
        if idx is None or idx < 0 or idx >= len(self._rows):
            self._drag_src = None
            return
        self._drag_src = {"idx": idx, "x": e.x_root, "y": e.y_root,
                          "arm": False, "hot": None}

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
            w.configure(bg=("#3A6EA5" if on else "#3A3A3A"))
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
