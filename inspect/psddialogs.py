# -*- coding: utf-8 -*-
"""自绘对话框（主窗内的浮动块，不新开窗口）。

安卓(Termux:X11) 上主窗是无边框 override-redirect 窗口：
- Tk 原生 filedialog / messagebox 是受管窗口，会被主窗压住；为了露头就把主窗压低，
  表现就是「主窗消失、关掉才回来」；
- 做成独立 Toplevel 也不干净：它一关，下面那块区域要被 X 重新曝光、重绘一次，
  看起来就是关窗时闪一下。

所以这里不开窗口：对话框是主窗里的一个 Frame，place 浮在正中央，主窗全程既不动
也不重画，开关都一样。接口保持 tkinter.filedialog / messagebox 的同名函数，可直接替换。
"""

import os
import fnmatch
import tkinter as tk

BG = "#3c3f41"
BG2 = "#2b2b2b"
FG = "#e8e8e8"
DIM = "#9a9a9a"
ACC = "#3d6ea5"
F_UI = ("Noto Sans CJK SC", 12)
F_UI_B = ("Noto Sans CJK SC", 13, "bold")
F_LIST = ("Noto Sans Mono CJK SC", 13)


class _Dlg(object):
    """主窗内的浮动面板：place 居中、grab 独占，Esc / ✕ / 按钮都能关。"""

    def __init__(self, master, title, w, h):
        self.top = (master or tk._default_root).winfo_toplevel()
        self.result = None
        self._var = tk.IntVar(self.top, 0)
        self._dx = self._dy = 0
        self._w, self._h = int(w), int(h)
        self._wmin, self._hmin = min(360, self._w), min(180, self._h)
        self.box = tk.Frame(self.top, bg=BG, width=w, height=h,
                            highlightthickness=1, highlightbackground="#222426")
        self.box.pack_propagate(False)
        self._titlebar(title)
        self._build()
        self._place_center()
        self.box.lift()
        self._add_grip()
        try:
            self.top.grab_set()
        except Exception:
            pass
        self.top.bind_all("<Escape>", self._on_esc, add="+")

    # -- 骨架
    def _titlebar(self, title):
        tb = tk.Frame(self.box, bg="#333638", height=34)
        tb.pack(fill="x", side="top")
        tb.pack_propagate(False)
        tk.Label(tb, text=title, bg="#333638", fg=FG, font=F_UI_B).pack(side="left", padx=12)
        x = tk.Label(tb, text="✕", bg="#333638", fg="#dddddd",
                     font=("Noto Sans CJK SC", 14), cursor="hand2")
        x.pack(side="right", padx=12)
        x.bind("<Button-1>", lambda e: self._cancel())
        for wgt in (tb,) + tuple(tb.winfo_children()):
            wgt.bind("<Button-1>", self._drag_start)
            wgt.bind("<B1-Motion>", self._drag_move)

    def _drag_start(self, e):
        self._dx = e.x_root - self.box.winfo_rootx()
        self._dy = e.y_root - self.box.winfo_rooty()

    def _drag_move(self, e):
        try:
            x = max(0, e.x_root - self._dx - self.top.winfo_rootx())
            y = max(0, e.y_root - self._dy - self.top.winfo_rooty())
            self.box.place(x=x, y=y, anchor="nw")
        except Exception:
            pass

    # -- 位置：首次居中，之后以左上角为原点（放大只往右下长，不动左上角）
    def _place_center(self):
        tw = max(self.top.winfo_width(), 2)
        th = max(self.top.winfo_height(), 2)
        self._x = max((tw - self._w) // 2, 0)
        self._y = max((th - self._h) // 3, 0)          # 略偏上，接近 Adobe 习惯
        self._apply_geo()

    def _apply_geo(self):
        self.box.place(x=self._x, y=self._y, anchor="nw",
                       width=self._w, height=self._h)

    # -- 可自定义大小：右边缘 / 下边缘 / 右下角三个拖拽区，左上角固定
    def _add_grip(self):
        def strip(x, y, anchor, relw, relh, w, h, cursor, axis):
            f = tk.Frame(self.box, bg="#3b3f41", cursor=cursor, bd=0,
                         highlightthickness=0)
            kw = {"x" if isinstance(x, int) else "relx": x,
                  "y" if isinstance(y, int) else "rely": y,
                  "anchor": anchor}
            if w:
                kw["width"] = w
            if h:
                kw["height"] = h
            if relw:
                kw["relwidth"] = relw
            if relh:
                kw["relheight"] = relh
            f.place(**kw)
            f.bind("<Button-1>", lambda e, ax=axis: self._rz_start(e, ax))
            f.bind("<B1-Motion>", lambda e, ax=axis: self._rz_move(e, ax))
            f.lift()
            return f

        self._rz_e = strip(1.0, 0.0, "ne", 0, 1.0, 7, 0, "sb_h_double_arrow", "x")
        self._rz_s = strip(0.0, 1.0, "sw", 1.0, 0, 0, 7, "sb_v_double_arrow", "y")
        self.grip = tk.Label(self.box, text="◢", bg="#2f3234", fg="#d8d8d8",
                             font=("Noto Sans CJK SC", 10),
                             cursor="bottom_right_corner")
        self.grip.place(relx=1.0, rely=1.0, anchor="se", width=18, height=18)
        self.grip.bind("<Button-1>", lambda e: self._rz_start(e, "xy"))
        self.grip.bind("<B1-Motion>", lambda e: self._rz_move(e, "xy"))
        self.grip.lift()

    def _rz_start(self, e, axis):
        self._rz_axis = axis
        self._zw, self._zh = self._w, self._h
        self._zx, self._zy = e.x_root, e.y_root

    def _rz_move(self, e):
        axis = getattr(self, "_rz_axis", "xy")
        try:
            aw, ah = self.top.winfo_width(), self.top.winfo_height()
            maxw = max(aw - self._x - 4, self._wmin)
            maxh = max(ah - self._y - 4, self._hmin)
            nw, nh = self._w, self._h
            if "x" in axis:
                nw = max(self._wmin, min(self._zw + (e.x_root - self._zx), maxw))
            if "y" in axis:
                nh = max(self._hmin, min(self._zh + (e.y_root - self._zy), maxh))
            if nw == self._w and nh == self._h:
                return
            self._w, self._h = nw, nh
            self._apply_geo()
        except Exception:
            pass

    def _build(self):
        raise NotImplementedError

    def _on_esc(self, _e=None):
        self._cancel()

    def _ok(self):
        self._close()

    def _cancel(self):
        self.result = None
        self._close()

    def _close(self):
        try:
            self.top.unbind_all("<Escape>")
        except Exception:
            pass
        try:
            self.top.grab_release()
        except Exception:
            pass
        try:
            self.box.place_forget()
            self.box.destroy()
        except Exception:
            pass
        # 关键：焦点必须交还主窗。否则 focus 落回桌面，Esc/后续按键会被桌面面板吃掉
        # （Whisker 菜单弹出来盖住全屏），看起来就像关对话框时闪了一下桌面。
        try:
            self.top.lift()
        except Exception:
            pass
        try:
            self.top.after(15, self._return_focus)
        except Exception:
            pass
        try:
            self._var.set(1)
        except Exception:
            pass

    def _return_focus(self):
        if os.environ.get("PHOTOFORGE_NO_REFOCUS") == "1":
            return
        """关掉后把 X 输入焦点强行拉回主窗（否则焦点落桌面，Esc 会把桌面菜单弹出来）。"""
        try:
            self.top.focus_force()
        except Exception:
            pass
        for name in ("_x_focus", "grab_focus"):
            fn = getattr(self.top, name, None)
            if callable(fn):
                try:
                    fn()
                except Exception:
                    pass
                break

    def wait(self):
        try:
            self.top.wait_variable(self._var)
        except Exception:
            pass
        return self.result


def _btn(parent, text, cmd, width=8, acc=False):
    return tk.Button(parent, text=text, command=cmd, width=width,
                     bg=(ACC if acc else "#4a4d4f"), fg=FG, activebackground="#5b6f8e",
                     activeforeground="#ffffff", relief="flat", bd=0, font=F_UI,
                     highlightthickness=0, cursor="hand2", padx=8, pady=6)


# ---------------- 文件选择 ----------------

class FileDialog(_Dlg):
    def __init__(self, master, title, mode="open", filetypes=None,
                 initialdir=None, initialfile=""):
        self.mode = mode
        self.ft = list(filetypes or [("全部", "*")])
        self.dir = os.path.abspath(initialdir or os.path.expanduser("~"))
        self.name0 = initialfile or ""
        super().__init__(master, title, 780, 520)

    def _build(self):
        top = tk.Frame(self.box, bg=BG)
        top.pack(fill="x", padx=12, pady=(12, 4))
        tk.Label(top, text="位置", bg=BG, fg=DIM, font=F_UI).pack(side="left")
        self.ent_dir = tk.Entry(top, bg=BG2, fg=FG, insertbackground=FG,
                                relief="flat", font=F_UI)
        self.ent_dir.pack(side="left", fill="x", expand=True, padx=8, ipady=5)
        self.ent_dir.bind("<Return>", lambda e: self._enter_path())
        _btn(top, "上级", self._up, 5).pack(side="left")

        mid = tk.Frame(self.box, bg=BG)
        mid.pack(fill="both", expand=True, padx=12, pady=4)
        self.lst = tk.Listbox(mid, bg=BG2, fg=FG, selectbackground=ACC,
                              selectforeground="#ffffff", relief="flat",
                              font=F_LIST, activestyle="none", highlightthickness=0,
                              exportselection=False)
        self.lst.pack(side="left", fill="both", expand=True)
        sb = tk.Scrollbar(mid, command=self.lst.yview, width=16)
        sb.pack(side="right", fill="y")
        self.lst.configure(yscrollcommand=sb.set)
        self.lst.bind("<Double-Button-1>", self._dbl)
        self.lst.bind("<Return>", self._dbl)

        mid2 = tk.Frame(self.box, bg=BG)
        mid2.pack(fill="x", padx=12, pady=6)
        tk.Label(mid2, text="文件名", bg=BG, fg=DIM, font=F_UI).pack(side="left")
        self.ent_name = tk.Entry(mid2, bg=BG2, fg=FG, insertbackground=FG,
                                 relief="flat", font=F_UI)
        self.ent_name.pack(side="left", fill="x", expand=True, padx=8, ipady=5)
        self.ent_name.bind("<Return>", lambda e: self._ok())
        if self.name0:
            self.ent_name.insert(0, self.name0)

        foot = tk.Frame(self.box, bg=BG)
        foot.pack(fill="x", padx=12, pady=(0, 12))
        self.hint = tk.Label(foot, text="", bg=BG, fg="#d9a05b", font=F_UI)
        self.hint.pack(side="left")
        _btn(foot, "取消", self._cancel, 7).pack(side="right")
        _btn(foot, "打开" if self.mode == "open" else "保存", self._ok, 7, acc=True)\
            .pack(side="right", padx=8)
        self._fill()
        self.box.after(30, self._grab_keys)

    def _grab_keys(self):
        try:
            self.top.focus_force()
            self.ent_name.focus_set()
        except Exception:
            pass

    # -- 列表
    def _patterns(self):
        pats = []
        for _lbl, pat in self.ft:
            pats.extend(str(pat).split())
        return pats

    def _fill(self):
        self.ent_dir.delete(0, "end")
        self.ent_dir.insert(0, self.dir)
        self.lst.delete(0, "end")
        pats = self._patterns()
        try:
            names = sorted(os.listdir(self.dir))
        except Exception as e:
            self.hint.configure(text="读不了这个目录：%s" % e)
            return
        dirs, files = [], []
        for n in names:
            if n.startswith("."):
                continue
            full = os.path.join(self.dir, n)
            if os.path.isdir(full):
                dirs.append(n)
            elif "*" in pats or any(fnmatch.fnmatch(n.lower(), p.lower()) for p in pats):
                files.append(n)
        for n in dirs:
            self.lst.insert("end", "/ " + n)
            self.lst.itemconfigure("end", foreground="#8fc7ff")
        for n in files:
            self.lst.insert("end", "  " + n)
        self.hint.configure(text="%d 个目录 / %d 个文件" % (len(dirs), len(files)))

    def _sel_name(self):
        sel = self.lst.curselection()
        if not sel:
            return None
        txt = self.lst.get(sel[0])
        return txt[2:] if txt[:2] in ("/ ", "  ") else txt.strip()

    def _dbl(self, e=None):
        n = self._sel_name()
        if not n:
            return
        full = os.path.join(self.dir, n)
        if os.path.isdir(full):
            self.dir = full
            self._fill()
            self.ent_name.delete(0, "end")
        else:
            self.ent_name.delete(0, "end")
            self.ent_name.insert(0, n)
            self._ok()

    def _up(self):
        self.dir = os.path.dirname(self.dir) or "/"
        self._fill()

    def _enter_path(self):
        p = self.ent_dir.get().strip()
        if p and os.path.isdir(os.path.expanduser(p)):
            self.dir = os.path.abspath(os.path.expanduser(p))
            self._fill()

    def _ok(self):
        name = self.ent_name.get().strip()
        if not name:
            self.hint.configure(text="先选一个文件，或填个文件名")
            return
        path = name if os.path.isabs(name) else os.path.join(self.dir, name)
        path = os.path.expanduser(path)
        if self.mode == "open" and not os.path.exists(path):
            self.hint.configure(text="这个文件不存在")
            return
        if self.mode == "save":
            ext = ""
            for _lbl, pat in self.ft:
                for p in str(pat).split():
                    if p.startswith("*.") and "." in p:
                        ext = p[1:]
                        break
                if ext:
                    break
            if ext and not os.path.splitext(path)[1]:
                path += ext
        self.result = path
        self._close()


def ask_path(master, title, mode="open", filetypes=None, initialdir=None, initialfile=""):
    return FileDialog(master, title, mode, filetypes, initialdir, initialfile).wait()


def askopenfilename(parent=None, title="打开", filetypes=None, initialdir=None,
                    initialfile="", **kw):
    return ask_path(parent, title, "open", filetypes, initialdir, initialfile)


def asksaveasfilename(parent=None, title="另存为", filetypes=None, initialdir=None,
                      initialfile="", defaultextension="", **kw):
    return ask_path(parent, title, "save", filetypes, initialdir, initialfile)


# ---------------- 消息框 ----------------

class MessageDialog(_Dlg):
    def __init__(self, master, title, text, kind="info"):
        self.text = text
        self.kind = kind
        self.result = True
        super().__init__(master, title or "提示", 660, 320)

    def _build(self):
        head = tk.Frame(self.box, bg=BG)
        head.pack(fill="both", expand=True, padx=14, pady=(14, 4))
        icon = {"error": "⛔", "warning": "⚠", "info": "ℹ"}.get(self.kind, "ℹ")
        tk.Label(head, text=icon, bg=BG,
                 fg="#d96a6a" if self.kind == "error" else "#d9b05b",
                 font=("Noto Sans CJK SC", 18)).pack(side="left", padx=(0, 10), anchor="n")
        self.tx = tk.Text(head, bg=BG, fg=FG, relief="flat", font=F_UI, wrap="word",
                          height=6, bd=0, highlightthickness=0)
        self.tx.pack(side="left", fill="both", expand=True)
        self.tx.insert("1.0", self.text)
        self.tx.configure(state="disabled")
        foot = tk.Frame(self.box, bg=BG)
        foot.pack(fill="x", padx=14, pady=12)
        _btn(foot, "确定", self._ok, 8, acc=True).pack(side="right")


def _msg(parent, title, message, kind):
    MessageDialog(parent, title, message, kind).wait()
    return "ok"


def showerror(title, message, parent=None, **kw):
    return _msg(parent, title, message, "error")


def showwarning(title, message, parent=None, **kw):
    return _msg(parent, title, message, "warning")


def showinfo(title, message, parent=None, **kw):
    return _msg(parent, title, message, "info")


# ---------------- 确认框 / 输入框 ----------------

class AskDialog(_Dlg):
    """是/否确认：buttons 是 [(文字, 返回值, 是否高亮), ...]，靠右排。"""

    def __init__(self, master, title, text, buttons):
        self.text = text
        self.buttons = buttons
        super().__init__(master, title or "确认", 620, 280)

    def _build(self):
        head = tk.Frame(self.box, bg=BG)
        head.pack(fill="both", expand=True, padx=14, pady=(14, 4))
        tk.Label(head, text="❓", bg=BG, fg="#d9b05b",
                 font=("Noto Sans CJK SC", 18)).pack(side="left", padx=(0, 10), anchor="n")
        self.tx = tk.Text(head, bg=BG, fg=FG, relief="flat", font=F_UI, wrap="word",
                          height=5, bd=0, highlightthickness=0)
        self.tx.pack(side="left", fill="both", expand=True)
        self.tx.insert("1.0", self.text)
        self.tx.configure(state="disabled")
        foot = tk.Frame(self.box, bg=BG)
        foot.pack(fill="x", padx=14, pady=12)
        for text, val, acc in reversed(list(self.buttons)):
            _btn(foot, text, lambda v=val: self._done(v), 8, acc=acc).pack(side="right", padx=4)
        self.box.bind("<Return>", lambda e: self._done(self.buttons[-1][1]))

    def _done(self, val):
        self.result = val
        self._close()


def _ask(parent, title, message, buttons):
    d = AskDialog(parent, title, message, buttons)
    d.wait()
    return d.result


def askyesno(title, message, parent=None, **kw):
    return _ask(parent, title, message,
                [("是", True, True), ("否", False, False)]) is True


def askokcancel(title, message, parent=None, **kw):
    return _ask(parent, title, message,
                [("确定", True, True), ("取消", None, False)])


def askretrycancel(title, message, parent=None, **kw):
    return _ask(parent, title, message,
                [("重试", True, True), ("取消", None, False)])


def askyesnocancel(title, message, parent=None, **kw):
    return _ask(parent, title, message,
                [("是", True, True), ("否", False, False), ("取消", None, False)])


class InputDialog(_Dlg):
    """单行文本输入（替掉 simpledialog.askstring —— 原生那个在安卓上弹不出来）。"""

    def __init__(self, master, title, prompt, initial=""):
        self.prompt = prompt
        self.result = None
        self._init = initial
        super().__init__(master, title or "输入", 560, 240)

    def _build(self):
        body = tk.Frame(self.box, bg=BG)
        body.pack(fill="both", expand=True, padx=16, pady=(16, 6))
        tk.Label(body, text=self.prompt, bg=BG, fg=FG, font=F_UI,
                 anchor="w").pack(fill="x")
        self.var = tk.StringVar(value=self._init)
        ent = tk.Entry(body, textvariable=self.var, bg=BG2, fg=FG, insertbackground=FG,
                       relief="flat", font=F_UI, bd=0, highlightthickness=1,
                       highlightbackground="#55595c", highlightcolor=ACC)
        ent.pack(fill="x", pady=(8, 0), ipady=6)
        ent.focus_force()
        ent.bind("<Return>", lambda e: self._ok())
        ent.icursor("end")
        self._ent = ent
        foot = tk.Frame(self.box, bg=BG)
        foot.pack(fill="x", padx=16, pady=12)
        _btn(foot, "取消", self._cancel, 7).pack(side="right", padx=4)
        _btn(foot, "确定", self._ok, 7, acc=True).pack(side="right", padx=4)

    def _ok(self):
        self.result = self.var.get()
        self._close()


def askstring(title, prompt, initialvalue="", parent=None, **kw):
    d = InputDialog(parent, title, prompt, initialvalue)
    d.wait()
    return d.result
