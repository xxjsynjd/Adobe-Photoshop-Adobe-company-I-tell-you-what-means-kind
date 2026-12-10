# -*- coding: utf-8 -*-
"""自绘对话框：替换 tkinter 原生 filedialog / messagebox。

安卓(Termux:X11) 上主窗是无边框 override-redirect 窗口，会压住所有受管窗口，
而 Tk 原生文件框、消息框都是受管窗口，只能靠"把主窗压下去"才能露出来 ——
表现就是主窗消失、关掉才回来。这里整套用 Toplevel 自绘（同样是无边框窗，
新开就叠在主窗上面），主窗全程原地不动、不重绘。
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
F_LIST = ("Noto Sans Mono CJK SC", 13)


def _master(master):
    return master or tk._default_root


class _Dlg(tk.Toplevel):
    def __init__(self, master, title, w, h):
        m = _master(master)
        super().__init__(m)
        self.withdraw()
        self.title(title)
        self.configure(bg=BG)
        self.resizable(False, False)
        self.result = None
        self._titlebar(title)
        self._build()
        self.update_idletasks()
        self._center(m, w, h)
        self.deiconify()
        try:
            self.transient(m)
            self.grab_set()
        except Exception:
            pass
        self.bind("<Escape>", lambda e: self._cancel())
        self.protocol("WM_DELETE_WINDOW", self._cancel)
        self.after(30, self._focus)

    def _focus(self):
        try:
            self.focus_force()
            self.lift()
        except Exception:
            pass

    def _center(self, m, w, h):
        try:
            mx, my = m.winfo_rootx(), m.winfo_rooty()
            mw, mh = m.winfo_width(), m.winfo_height()
        except Exception:
            mx = my = 80
            mw, mh = 1200, 800
        if mw < 200:
            mw, mh = 1200, 800
        x = mx + max(0, (mw - w) // 2)
        y = my + max(0, (mh - h) // 2)
        self.geometry("%dx%d+%d+%d" % (w, h, max(0, x), max(0, y)))

    def _titlebar(self, title):
        """无边框窗没有系统标题条，自己画一条：显示标题 + 可拖动 + 关闭。"""
        tb = tk.Frame(self, bg="#333638", height=34)
        tb.pack(fill="x", side="top")
        tb.pack_propagate(False)
        tk.Label(tb, text=title, bg="#333638", fg=FG, font=F_UI).pack(side="left", padx=12)
        x = tk.Label(tb, text="✕", bg="#333638", fg="#dddddd",
                     font=("Noto Sans CJK SC", 14), cursor="hand2")
        x.pack(side="right", padx=12)
        x.bind("<Button-1>", lambda e: self._cancel())
        for w in (tb,):
            w.bind("<Button-1>", self._drag_start)
            w.bind("<B1-Motion>", self._drag_move)
        for c in tb.winfo_children():
            c.bind("<Button-1>", self._drag_start)
            c.bind("<B1-Motion>", self._drag_move)

    def _drag_start(self, e):
        self._dx, self._dy = e.x_root - self.winfo_rootx(), e.y_root - self.winfo_rooty()

    def _drag_move(self, e):
        try:
            self.geometry("+%d+%d" % (e.x_root - self._dx, e.y_root - self._dy))
        except Exception:
            pass

    def _build(self):
        raise NotImplementedError

    def _ok(self):
        self.destroy()

    def _cancel(self):
        self.result = None
        self.destroy()

    def wait(self):
        self.wait_window(self)
        return self.result


def _btn(parent, text, cmd, width=8, acc=False):
    b = tk.Button(parent, text=text, command=cmd, width=width,
                  bg=(ACC if acc else "#4a4d4f"), fg=FG, activebackground="#5b6f8e",
                  activeforeground="#ffffff", relief="flat", bd=0, font=F_UI,
                  highlightthickness=0, cursor="hand2")
    b.configure(height=1, padx=8, pady=6)
    return b


# ---------------- 文件选择 ----------------

class FileDialog(_Dlg):
    def __init__(self, master, title, mode="open", filetypes=None,
                 initialdir=None, initialfile=""):
        self.mode = mode
        self.ft = list(filetypes or [("全部", "*")])
        self.dir = os.path.abspath(initialdir or os.path.expanduser("~"))
        self.name0 = initialfile or ""
        super().__init__(master, title, 780, 510)

    def _build(self):
        top = tk.Frame(self, bg=BG)
        top.pack(fill="x", padx=12, pady=(12, 4))
        tk.Label(top, text="位置", bg=BG, fg=DIM, font=F_UI).pack(side="left")
        self.ent_dir = tk.Entry(top, bg=BG2, fg=FG, insertbackground=FG,
                                relief="flat", font=F_UI)
        self.ent_dir.pack(side="left", fill="x", expand=True, padx=8, ipady=5)
        self.ent_dir.bind("<Return>", lambda e: self._enter_path())
        _btn(top, "上级", self._up, 5).pack(side="left")

        mid = tk.Frame(self, bg=BG)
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

        mid2 = tk.Frame(self, bg=BG)
        mid2.pack(fill="x", padx=12, pady=6)
        tk.Label(mid2, text="文件名", bg=BG, fg=DIM, font=F_UI).pack(side="left")
        self.ent_name = tk.Entry(mid2, bg=BG2, fg=FG, insertbackground=FG,
                                 relief="flat", font=F_UI)
        self.ent_name.pack(side="left", fill="x", expand=True, padx=8, ipady=5)
        self.ent_name.bind("<Return>", lambda e: self._ok())
        if self.name0:
            self.ent_name.insert(0, self.name0)

        foot = tk.Frame(self, bg=BG)
        foot.pack(fill="x", padx=12, pady=(0, 12))
        self.hint = tk.Label(foot, text="", bg=BG, fg="#d9a05b", font=F_UI)
        self.hint.pack(side="left")
        _btn(foot, "取消", self._cancel, 7).pack(side="right")
        _btn(foot, "打开" if self.mode == "open" else "保存", self._ok, 7, acc=True)\
            .pack(side="right", padx=8)
        self._fill()

    # -- 目录/文件列表
    def _patterns(self):
        pats = []
        for _lbl, pat in self.ft:
            pats.extend(pat.split())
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
        for n in dirs:                     # 目录排前面，跟真文件框一致
            self.lst.insert("end", "/ " + n)
            self.lst.itemconfigure("end", foreground="#8fc7ff")
        for n in files:
            self.lst.insert("end", "  " + n)
        self.hint.configure(text="%d 项" % self.lst.size())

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
                for p in pat.split():
                    if p.startswith("*.") and "." in p:
                        ext = p[1:]
                        break
                if ext:
                    break
            if ext and not os.path.splitext(path)[1]:
                path += ext
        self.result = path
        self.destroy()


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
        super().__init__(master, title or "提示", 640, 300)
        self.result = True

    def _build(self):
        head = tk.Frame(self, bg=BG)
        head.pack(fill="x", padx=14, pady=(14, 4))
        icon = {"error": "⛔", "warning": "⚠", "info": "ℹ"}.get(self.kind, "ℹ")
        tk.Label(head, text=icon, bg=BG, fg="#d96a6a" if self.kind == "error" else "#d9b05b",
                 font=("Noto Sans CJK SC", 18)).pack(side="left", padx=(0, 10))
        self.tx = tk.Text(head, bg=BG, fg=FG, relief="flat", font=F_UI, wrap="word",
                          height=6, bd=0, highlightthickness=0)
        self.tx.pack(side="left", fill="both", expand=True)
        self.tx.insert("1.0", self.text)
        self.tx.configure(state="disabled")
        foot = tk.Frame(self, bg=BG)
        foot.pack(fill="x", padx=14, pady=12)
        _btn(foot, "确定", self._ok, 8, acc=True).pack(side="right")
        self.after(60, self._focus)

    def _focus(self):
        try:
            self.lift()
            self.focus_force()
        except Exception:
            pass


def _msg(parent, title, message, kind):
    MessageDialog(parent, title, message, kind).wait()
    return "ok"


def showerror(title, message, parent=None, **kw):
    return _msg(parent, title, message, "error")


def showwarning(title, message, parent=None, **kw):
    return _msg(parent, title, message, "warning")


def showinfo(title, message, parent=None, **kw):
    return _msg(parent, title, message, "info")
