"""历史记录面板（可停靠）：状态列表 + 新建快照 / 复制步骤 / 删除。

只做界面，状态本身在 psdhistory.py 里；点一行就直接回到那个状态。
"""

import tkinter as tk

LIGHT = dict(bg="#FFFFFF", fg="#1F1F1F", sub="#6B6B6B", line="#E3E1DF",
             sel="#2B579A", sel_fg="#FFFFFF", future="#9A9A9A", snap="#7A5AF8")
DARK = dict(bg="#252526", fg="#E8E8E8", sub="#9A9A9A", line="#3E3E42",
            sel="#094771", sel_fg="#FFFFFF", future="#7A7A7A", snap="#B39DFF")


class HistoryPanel(tk.Frame):
    def __init__(self, master, studio):
        super().__init__(master, bd=0, highlightthickness=0)
        self.studio = studio
        self.dark = False
        self._sig = None
        self._tab = None
        self._busy = False
        # 状态列表
        self.lb = tk.Listbox(self, bd=0, highlightthickness=0, activestyle="none",
                             font=("Microsoft YaHei UI", 9), selectmode="browse",
                             exportselection=False)
        self.sb = tk.Scrollbar(self, orient="vertical", command=self.lb.yview, width=10,
                               bd=0, relief="flat")
        self.lb.configure(yscrollcommand=self.sb.set)
        self.sb.pack(side="right", fill="y")
        self.lb.pack(side="top", fill="both", expand=True)
        self.lb.bind("<<ListboxSelect>>", self._on_pick)
        self.lb.bind("<MouseWheel>", lambda e: self.lb.yview_scroll(
            -1 if getattr(e, "delta", 0) > 0 else 1, "units"))
        self.lb.bind("<Button-4>", lambda e: self.lb.yview_scroll(-1, "units"))
        self.lb.bind("<Button-5>", lambda e: self.lb.yview_scroll(1, "units"))
        # 底部按钮（PS 的历史记录面板也是底下一排）
        bar = tk.Frame(self, bd=0, highlightthickness=0)
        bar.pack(side="bottom", fill="x", pady=(2, 4), padx=4)
        self.b_snap = self._btn(bar, "创建新快照", self.make_snapshot)
        self.b_dup = self._btn(bar, "复制步骤", self.duplicate)
        self.b_del = self._btn(bar, "删除", self.delete)
        for b in (self.b_snap, self.b_dup, self.b_del):
            b.pack(side="left", padx=(0, 3))
        self._apply_colors()
        self.reload()
        self._poll()

    def _btn(self, master, text, cmd):
        return tk.Button(master, text=text, bd=0, relief="flat", cursor="hand2",
                         font=("Microsoft YaHei UI", 8), padx=5, pady=1, command=cmd)

    # ---------- 配色 ----------
    def _pal(self):
        return DARK if self.dark else LIGHT

    def set_dark(self, dark):
        self.dark = bool(dark)
        self._apply_colors()
        self._sig = None
        self.reload()

    def _apply_colors(self):
        p = self._pal()
        try:
            self.configure(bg=p["bg"])
            self.lb.configure(bg=p["bg"], fg=p["fg"], selectbackground=p["sel"],
                              selectforeground=p["sel_fg"], highlightthickness=0)
            self.sb.configure(bg=p["bg"], troughcolor=p["bg"], activebackground=p["bg"],
                              highlightthickness=0)
            bar = self.b_snap.master
            bar.configure(bg=p["bg"])
            for b in (self.b_snap, self.b_dup, self.b_del):
                b.configure(bg=p["bg"], fg=p["fg"], activebackground=p["bg"],
                            activeforeground=p["fg"])
        except Exception:
            pass

    # ---------- 刷新 ----------
    def _poll(self):
        try:
            self._tick()
        finally:
            try:
                self.after(700, self._poll)
            except Exception:
                pass

    def _tick(self):
        tab = None
        try:
            tab = self.studio.current()
        except Exception:
            tab = None
        if tab is None:
            if self._sig != ("none",):
                self.lb.delete(0, "end")
                self.lb.insert("end", "（没有打开的文档）")
                self._sig = ("none",)
                self._tab = None
            return
        try:
            import psdhistory as H
            rs = H.rows(tab)
        except Exception:
            return
        sig = (id(tab), tab.hpos, len(tab.hist),
               tuple(e.get("name") for e in tab.hist),
               tuple(e.get("kind") for e in tab.hist))
        if sig == self._sig:
            return
        self._sig = sig
        self._tab = tab
        self.lb.delete(0, "end")
        for i, name, cur, snap, future in rs:
            mark = "◈ " if snap else "　"
            pre = "● " if cur else "　 "
            self.lb.insert("end", "%s%s%s" % (pre, mark, name))
            if future:
                self.lb.itemconfig("end", foreground=self._pal()["future"])
            elif snap:
                self.lb.itemconfig("end", foreground=self._pal()["snap"])
        try:
            self.lb.see(tab.hpos)
            self._busy = True
            self.lb.selection_clear(0, "end")
            self.lb.selection_set(tab.hpos)
            self._busy = False
        except Exception:
            self._busy = False

    def reload(self):
        self._sig = None
        self._tick()

    # ---------- 操作 ----------
    def _sel(self):
        try:
            s = self.lb.curselection()
            return int(s[0]) if s else None
        except Exception:
            return None

    def _on_pick(self, _e=None):
        if self._busy:
            return
        i = self._sel()
        tab = self._tab
        if i is None or tab is None:
            return
        try:
            import psdhistory as H
            e = H.jump(tab, i)
            if e is not None:
                self.studio.status("回到历史状态：%s（第 %d 步）" % (e.get("name"), i))
                self._sig = None
                self._tick()
        except Exception as ex:
            self.studio.status("跳转历史失败：%s" % ex)

    def make_snapshot(self):
        tab = self._tab
        if tab is None:
            return
        try:
            import psdhistory as H
            e = H.new_snapshot(tab)
            self.studio.status("已创建%s" % e.get("name"))
            self._sig = None
            self._tick()
        except Exception as ex:
            self.studio.status("创建快照失败：%s" % ex)

    def duplicate(self):
        tab = self._tab
        i = self._sel()
        if tab is None or i is None:
            return
        try:
            import psdhistory as H
            e = H.duplicate(tab, i)
            self.studio.status("已复制步骤：%s" % e.get("name"))
            self._sig = None
            self._tick()
        except Exception as ex:
            self.studio.status("复制步骤失败：%s" % ex)

    def delete(self):
        tab = self._tab
        i = self._sel()
        if tab is None or i is None:
            return
        if i <= 0:
            self.studio.status("基准状态（打开/新建）不能删除")
            return
        try:
            import psdhistory as H
            if H.delete(tab, i):
                self.studio.status("已删除第 %d 步及其之后的历史" % i)
            self._sig = None
            self._tick()
        except Exception as ex:
            self.studio.status("删除历史失败：%s" % ex)
