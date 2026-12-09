#!/usr/bin/env python3
"""psdpathpanel —— 路径面板（Photoshop 的“路径”页签）

列出当前文档里的每条路径：点名、锚点数、开放/闭合、当前选中。
底部一排：转选区 / 填充 / 描边 / 删除；单击行=选中该路径，双击=改名。
"""

import tkinter as tk
from tkinter import simpledialog

import psdtoolkit as TK


class PathsPanel(tk.Frame):
    def __init__(self, master, studio):
        bg = master.cget("bg") or "#2B2B2B"
        super().__init__(master, bg=bg, bd=0, highlightthickness=0)
        self.studio = studio
        self._rows = []
        self.lb = tk.Listbox(self, activestyle="none", exportselection=False,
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
        for text, fn in (("选区", self.to_sel), ("填充", self.fill),
                         ("描边", self.stroke), ("删除", self.delete),
                         ("改名", self.rename)):
            tk.Button(self.bar, text=text, bd=0, relief="flat", padx=7, pady=2,
                      bg="#3A3A3A", fg="#E8E8E8", activebackground="#3A6EA5",
                      activeforeground="#FFFFFF", command=fn,
                      font=("", 9), cursor="hand2").pack(side="left", padx=(3, 0))
        self.lb.bind("<<ListboxSelect>>", self._on_pick)
        self.lb.bind("<Double-Button-1>", lambda e: self.rename())
        self.lb.bind("<Delete>", lambda e: (self.delete(), "break")[1])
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
        self.refresh()
        self.studio.status("选中路径 %d（%d 个锚点，%s）" % (
            i + 1, len(TK._paths(tab)[i]["anchors"]),
            "闭合" if TK._paths(tab)[i].get("closed") else "开放"))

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

    def delete(self):
        tab = self._tab()
        if tab is None:
            return
        idx = self._sel(tab)
        if idx is None:
            self.studio.status("先在列表里选一条路径")
            return
        tab._path_sel = idx
        TK._pen_method(tab, "del")
        self.refresh()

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
