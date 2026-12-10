#!/usr/bin/env python3
"""psdchannelpanel —— 通道面板（Photoshop 的「通道」页签）

列出当前文档的真实通道：复合 / 红 / 绿 / 蓝（有透明时再加 Alpha）。
· 缩略图直接由 tab.img 的像素通道生成，不是画上去的假图
· 勾掉某个颜色通道，预览就按剩下的通道合成（真的过滤像素）
· 单击「复合通道」回到正常显示
底部：载入为选区（取该通道亮部的包围框）/ 全部显示
"""

import tkinter as tk
import numpy as np
from PIL import Image, ImageTk

CH_ROWS = (("rgb", "复合通道", None),
           ("r", "红", 0),
           ("g", "绿", 1),
           ("b", "蓝", 2),
           ("a", "Alpha", 3))

TH = 40          # 缩略图边长
ROW_H = 46


class ChannelsPanel(tk.Frame):
    def __init__(self, master, studio):
        bg = master.cget("bg") or "#2B2B2B"
        super().__init__(master, bg=bg, bd=0, highlightthickness=0)
        self.studio = studio
        self._rows = {}
        self._order = []
        self._sel = None
        self._on = {k: True for k, _n, _i in CH_ROWS}
        self._preview = None
        self._thumbs = {}

        self.inner_host = tk.Frame(self, bg=bg)
        self.inner_host.pack(side="top", fill="both", expand=True)
        tk.Frame(self, bg="#3A3A3A", height=1).pack(side="bottom", fill="x")
        bar = tk.Frame(self, bg=bg)
        bar.pack(side="bottom", fill="x", pady=(3, 3))
        for text, fn in (("载入为选区", self.to_selection), ("全部显示", self.show_all)):
            tk.Button(bar, text=text, bd=0, relief="flat", padx=8, pady=2,
                      bg="#3A3A3A", fg="#E8E8E8", activebackground="#3A6EA5",
                      activeforeground="#FFFFFF", command=fn, font=("", 9),
                      cursor="hand2").pack(side="left", padx=(3, 0))
        self.tip = tk.Label(self, text="", bg=bg, fg="#8A8A8A", font=("", 8),
                            anchor="w", justify="left", wraplength=220)
        self.tip.pack(side="bottom", fill="x", padx=4, pady=(0, 2))
        self.after(150, self.refresh)

    # ---------------- 数据 ----------------
    def _tab(self):
        return self.studio.current()

    def _img(self):
        tab = self._tab()
        if tab is None:
            return None
        img = getattr(tab, "img", None)
        if img is None:
            return None
        return img.convert("RGBA")

    def _composite(self):
        """按当前勾选把通道合成出来（勾掉的就填 0）。"""
        img = self._img()
        if img is None:
            return None
        arr = np.array(img).astype(np.uint8)
        for key, idx in (("r", 0), ("g", 1), ("b", 2), ("a", 3)):
            if not self._on.get(key, True):
                arr[:, :, idx] = 255 if idx == 3 else 0
        return Image.fromarray(arr, "RGBA")

    def _thumb(self, key, idx):
        img = self._img()
        if img is None:
            return None
        cache_key = (id(img), img.size, key, tuple(self._on.get(k) for k, _n, _i in CH_ROWS))
        if cache_key in self._thumbs:
            return self._thumbs[cache_key]
        src = self._composite() if key == "rgb" else img
        if key == "rgb":
            pil = src.convert("RGB")
        else:
            chan = src.split()[idx]
            pil = Image.merge("RGB", (chan, chan, chan))
        pil = pil.resize((TH, TH), Image.LANCZOS)
        ph = ImageTk.PhotoImage(pil)
        if len(self._thumbs) > 60:
            self._thumbs.clear()
        self._thumbs[cache_key] = ph
        return ph

    # ---------------- 列表 ----------------
    def refresh(self):
        tab = self._tab()
        has_alpha = False
        img = self._img()
        if img is not None:
            try:
                has_alpha = img.split()[3].getextrema()[0] < 255
            except Exception:
                has_alpha = False
        keys = [k for k, _n, _i in CH_ROWS if k != "a" or has_alpha]
        if keys == self._order and self._rows:
            cur = self._sel
            self._sel = None
            if cur in self._rows:
                self._hl(cur)
            for k in self._rows:
                self._set_eye(k, self._on.get(k, True))
            return
        for w in self.inner_host.winfo_children():
            w.destroy()
        self._rows = {}
        self._order = keys
        for k in keys:
            self._add_row(k)
        self._hl(self._sel if self._sel in self._rows else ("rgb" if "rgb" in self._rows else None))

    def _add_row(self, key):
        name = dict((k, n) for k, n, _i in CH_ROWS)[key]
        idx = dict((k, i) for k, _n, i in CH_ROWS)[key]
        row = tk.Frame(self.inner_host, bg="#2B2B2B", height=ROW_H)
        row.pack(fill="x")
        row.pack_propagate(False)
        eye = tk.Label(row, text="◉", bg="#2B2B2B", fg="#D4D4D4",
                       width=2, cursor="hand2", font=("", 10))
        eye.pack(side="left", padx=(4, 2))
        edge = tk.Frame(row, bg="#2B2B2B", padx=0, pady=0)
        edge.pack(side="left", padx=(0, 6))
        hole = tk.Label(edge, bg="#1E1E1E", bd=1, relief="flat",
                        highlightthickness=1, highlightbackground="#5A5A5A")
        hole.pack()
        ph = self._thumb(key, idx)
        if ph is not None:
            hole.configure(image=ph)
            hole.image = ph
        hole.configure(width=TH, height=TH)
        name_lb = tk.Label(row, text=name, bg="#2B2B2B", fg="#D4D4D4",
                           anchor="w", font=("", 9))
        name_lb.pack(side="left", fill="x", expand=True, padx=(0, 4))
        self._rows[key] = {"row": row, "eye": eye, "hole": hole, "name": name_lb}
        for w in (row, name_lb, hole, edge):
            w.bind("<Button-1>", lambda e, k=key: self._pick(k))
        eye.bind("<Button-1>", lambda e, k=key: self.toggle(k))
        row.bind("<Enter>", lambda e, k=key: self._hover(k, True), add="+")
        row.bind("<Leave>", lambda e, k=key: self._hover(k, False), add="+")
        self._set_eye(key, self._on.get(key, True))

    def _set_eye(self, key, on):
        r = self._rows.get(key)
        if not r:
            return
        try:
            r["eye"].configure(text="◉" if on else "◌",
                               fg="#D4D4D4" if on else "#6A6A6A")
        except Exception:
            pass

    def _hover(self, key, on):
        r = self._rows.get(key)
        if not r or key == self._sel:
            return
        bg = "#333333" if on else "#2B2B2B"
        for k in ("row", "name"):
            try:
                r[k].configure(bg=bg)
            except Exception:
                pass

    def _hl(self, key):
        self._sel = key
        for k, r in self._rows.items():
            on = (k == key)
            bg = "#3A6EA5" if on else "#2B2B2B"
            fg = "#FFFFFF" if on else "#D4D4D4"
            try:
                r["row"].configure(bg=bg)
                r["name"].configure(bg=bg, fg=fg)
            except Exception:
                pass

    # ---------------- 交互 ----------------
    def _pick(self, key):
        self._hl(key)
        idx = dict((k, i) for k, _n, i in CH_ROWS)[key]
        if key == "rgb":
            self._restore()
            self.studio.status("通道：显示复合通道")
        else:
            self._preview_channel(key, idx)
            self.studio.status("通道：单独预览「%s」" % dict((k, n) for k, n, _i in CH_ROWS)[key])

    def toggle(self, key):
        self._on[key] = not self._on.get(key, True)
        self._set_eye(key, self._on[key])
        self._thumbs.clear()
        self.refresh()
        self._apply()

    def _apply(self):
        tab = self._tab()
        if tab is None:
            return
        self._preview = None
        comp = self._composite()
        if comp is None:
            return
        try:
            tab.img = comp
            tab.arr = np.array(comp)
            tab.render()
        except Exception:
            pass
        self.studio.status("通道勾选：%s" % "、".join(
            n for k, n, _i in CH_ROWS if self._on.get(k, True) and k in dict(
                (kk, 1) for kk in self._order)))

    def _preview_channel(self, key, idx):
        img = self._img()
        if img is None:
            return
        arr = np.array(img)
        chan = arr[:, :, idx]
        rgb = np.stack([chan, chan, chan], axis=2)
        pil = Image.fromarray(rgb.astype(np.uint8), "RGB").convert("RGBA")
        tab = self._tab()
        try:
            tab.img = pil
            tab.arr = np.array(pil)
            tab.render()
        except Exception:
            pass

    def _restore(self):
        tab = self._tab()
        if tab is None:
            return
        img = self._img()
        comp = self._composite()
        if comp is None:
            return
        try:
            tab.img = comp
            tab.arr = np.array(comp)
            tab.render()
        except Exception:
            pass

    def show_all(self):
        for k, _n, _i in CH_ROWS:
            self._on[k] = True
        self._thumbs.clear()
        for k in self._rows:
            self._set_eye(k, True)
        self._restore()
        self.studio.status("通道：全部显示")

    def to_selection(self):
        tab = self._tab()
        img = self._img()
        if tab is None or img is None:
            self.studio.status("先打开一个文档")
            return
        key = self._sel or "rgb"
        idx = dict((k, i) for k, _n, i in CH_ROWS)[key]
        arr = np.array(self._composite() if key == "rgb" else img)
        if key == "rgb":
            lum = arr[:, :, :3].astype(np.float32).mean(axis=2)
        else:
            lum = arr[:, :, idx].astype(np.float32)
        mask = lum > 128
        if not mask.any():
            self.studio.status("这条通道没有亮于 50% 的区域")
            return
        ys, xs = np.where(mask)
        box = (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1)
        try:
            tab.sel = box
            import psdedit_ui as EDU
            EDU.redraw_selection(tab)
        except Exception:
            pass
        self.studio.status("通道「%s」亮部包围框已载入为选区 %s" % (
            dict((k, n) for k, n, _i in CH_ROWS)[key], box))
