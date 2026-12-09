#!/python3
"""psdcolorpicker —— PS 风格拾色器：色相条 + 饱和度/明度方块 + HSB/RGB/十六进制输入。

给「首选项 ▸ 常规 ▸ 颜色选取器 = Adobe（PS 风格）」用；系统模式仍走 tkinter.colorchooser。
"""
import colorsys
import tkinter as tk
from tkinter import ttk

from PIL import Image, ImageTk

SQ_W, SQ_H = 220, 160
HUE_W, HUE_H = 220, 14


def _hex(rgb):
    return "#%02X%02X%02X" % tuple(int(max(0, min(255, v))) for v in rgb[:3])


def _sv_image(h):
    """当前色相的饱和度/明度方块：x = 饱和度，y = 明度。"""
    im = Image.new("RGB", (SQ_W, SQ_H))
    px = im.load()
    for y in range(SQ_H):
        v = 1.0 - y / float(SQ_H - 1)
        for x in range(SQ_W):
            s = x / float(SQ_W - 1)
            r, g, b = colorsys.hsv_to_rgb(h, s, v)
            px[x, y] = (int(r * 255), int(g * 255), int(b * 255))
    return im


def _hue_image():
    im = Image.new("RGB", (HUE_W, HUE_H))
    px = im.load()
    for x in range(HUE_W):
        r, g, b = colorsys.hsv_to_rgb(x / float(HUE_W - 1), 1.0, 1.0)
        for y in range(HUE_H):
            px[x, y] = (int(r * 255), int(g * 255), int(b * 255))
    return im


class ColorPicker(tk.Toplevel):
    def __init__(self, parent, initial="#FF0000", title="拾色器"):
        super().__init__(parent)
        self.title(title)
        self.configure(bg="#F3F2F1")
        self.resizable(False, False)
        self.result = None
        self._img_sv = None
        self._img_hue = None
        rgb = self._parse(initial)
        self.h, self.s, self.v = colorsys.rgb_to_hsv(*[c / 255.0 for c in rgb])
        self.orig = rgb
        self._build()
        self.transient(parent.winfo_toplevel())
        self._place(parent)
        try:
            self.grab_set()
        except Exception:
            pass

    @staticmethod
    def _parse(hx):
        hx = (hx or "").strip().lstrip("#")
        try:
            return tuple(int(hx[i:i + 2], 16) for i in (0, 2, 4))
        except Exception:
            return (255, 0, 0)

    # ---------- 界面 ----------
    def _build(self):
        body = tk.Frame(self, bg="#F3F2F1", padx=10, pady=10)
        body.pack()

        self.cv_sv = tk.Canvas(body, width=SQ_W, height=SQ_H, highlightthickness=1,
                               highlightbackground="#8A8886", cursor="crosshair")
        self.cv_sv.grid(row=0, column=0, columnspan=2)
        self.cv_sv.bind("<Button-1>", self._sv_pick)
        self.cv_sv.bind("<B1-Motion>", self._sv_pick)

        self.cv_hue = tk.Canvas(body, width=HUE_W, height=HUE_H, highlightthickness=1,
                                highlightbackground="#8A8886", cursor="crosshair")
        self.cv_hue.grid(row=1, column=0, columnspan=2, pady=(6, 0))
        self.cv_hue.bind("<Button-1>", self._hue_pick)
        self.cv_hue.bind("<B1-Motion>", self._hue_pick)

        pv = tk.Frame(body, bg="#F3F2F1")
        pv.grid(row=2, column=0, columnspan=2, sticky="w", pady=(8, 0))
        tk.Label(pv, text="原色", bg="#F3F2F1").pack(side="left")
        self.sw_old = tk.Canvas(pv, width=44, height=20, highlightthickness=1,
                                highlightbackground="#8A8886")
        self.sw_old.pack(side="left", padx=(4, 12))
        self.sw_new = tk.Canvas(pv, width=44, height=20, highlightthickness=1,
                                highlightbackground="#8A8886")
        self.sw_new.pack(side="left")
        tk.Label(pv, text="新色", bg="#F3F2F1").pack(side="left", padx=(6, 0))

        self.v_hex = tk.StringVar()
        self.v_rgb = tk.StringVar()
        self.v_hsb = tk.StringVar()
        for i, (lb, var, cb) in enumerate((("十六进制", self.v_hex, self._from_hex),
                                           ("R G B", self.v_rgb, self._from_rgb),
                                           ("H S B", self.v_hsb, self._from_hsb))):
            r = 3 + i
            tk.Label(body, text=lb, bg="#F3F2F1", width=8, anchor="e").grid(
                row=r, column=0, sticky="e", pady=3)
            e = ttk.Entry(body, textvariable=var, width=22)
            e.grid(row=r, column=1, sticky="w", pady=3)
            e.bind("<Return>", lambda ev, f=cb: f())
            e.bind("<FocusOut>", lambda ev, f=cb: f())

        foot = tk.Frame(self, bg="#F3F2F1", padx=10, pady=8)
        foot.pack(fill="x")
        tk.Button(foot, text="取消", width=7, relief="flat", bg="#EDEBE9",
                  command=self.destroy).pack(side="right")
        tk.Button(foot, text="确定", width=7, relief="flat", bg="#2B579A", fg="#FFFFFF",
                  activebackground="#1F4A8A", activeforeground="#FFFFFF",
                  command=self._ok).pack(side="right", padx=(0, 6))

        self._render()
        self.bind("<Escape>", lambda e: self.destroy())

    def _place(self, parent):
        try:
            top = parent.winfo_toplevel()
            x = top.winfo_rootx() + 120
            y = top.winfo_rooty() + 80
            sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
            self.update_idletasks()
            w, h = self.winfo_width(), self.winfo_height()
            x = max(10, min(x, sw - w - 20))
            y = max(10, min(y, sh - h - 40))
            self.geometry("+%d+%d" % (x, y))
        except Exception:
            pass

    # ---------- 画 ----------
    def _render(self):
        self._img_sv = ImageTk.PhotoImage(_sv_image(self.h))
        self.cv_sv.delete("all")
        self.cv_sv.create_image(0, 0, image=self._img_sv, anchor="nw")
        mx, my = self.s * (SQ_W - 1), (1.0 - self.v) * (SQ_H - 1)
        self.cv_sv.create_oval(mx - 5, my - 5, mx + 5, my + 5, outline="#FFFFFF", width=2)
        self.cv_sv.create_oval(mx - 4, my - 4, mx + 4, my + 4, outline="#000000")

        self._img_hue = ImageTk.PhotoImage(_hue_image())
        self.cv_hue.delete("all")
        self.cv_hue.create_image(0, 0, image=self._img_hue, anchor="nw")
        hx = self.h * (HUE_W - 1)
        self.cv_hue.create_rectangle(hx - 2, 0, hx + 2, HUE_H, outline="#FFFFFF", width=2)

        rgb = self.rgb()
        self.sw_old.configure(bg=_hex(self.orig))
        self.sw_new.configure(bg=_hex(rgb))
        self.v_hex.set(_hex(rgb).lstrip("#"))
        self.v_rgb.set("%d  %d  %d" % rgb)
        self.v_hsb.set("%d°  %d%%  %d%%" % (round(self.h * 360) % 360,
                                            round(self.s * 100), round(self.v * 100)))

    def rgb(self):
        r, g, b = colorsys.hsv_to_rgb(self.h, self.s, self.v)
        return (int(round(r * 255)), int(round(g * 255)), int(round(b * 255)))

    # ---------- 交互 ----------
    def _sv_pick(self, e):
        self.s = max(0.0, min(1.0, (e.x - 1) / float(SQ_W - 2)))
        self.v = 1.0 - max(0.0, min(1.0, (e.y - 1) / float(SQ_H - 2)))
        self._render()

    def _hue_pick(self, e):
        self.h = max(0.0, min(1.0, (e.x - 1) / float(HUE_W - 2)))
        self._render()

    def _from_hex(self):
        rgb = self._parse(self.v_hex.get())
        self.h, self.s, self.v = colorsys.rgb_to_hsv(*[c / 255.0 for c in rgb])
        self._render()

    def _from_rgb(self):
        try:
            parts = [int(v) for v in self.v_rgb.get().replace(",", " ").split()]
            if len(parts) != 3:
                raise ValueError
            rgb = [max(0, min(255, v)) for v in parts]
        except Exception:
            return
        self.h, self.s, self.v = colorsys.rgb_to_hsv(*[c / 255.0 for c in rgb])
        self._render()

    def _from_hsb(self):
        try:
            parts = [float(v.replace("°", "").replace("%", ""))
                     for v in self.v_hsb.get().replace(",", " ").split()]
            if len(parts) != 3:
                raise ValueError
        except Exception:
            return
        self.h = (parts[0] % 360) / 360.0
        self.s = max(0.0, min(1.0, parts[1] / 100.0))
        self.v = max(0.0, min(1.0, parts[2] / 100.0))
        self._render()

    def _ok(self):
        rgb = self.rgb()
        self.result = (rgb, _hex(rgb))
        self.destroy()


def ask_color(parent, initial="#FF0000", title="拾色器"):
    dlg = ColorPicker(parent, initial, title)
    parent.wait_window(dlg)
    return dlg.result or (None, None)
