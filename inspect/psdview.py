#!/usr/bin/env python3
"""psdview —— X11 下的 PSD 像素查看器（iPad/Termux 版 PS 的第二步）

功能：画布/图层像素上屏、棋盘格透明底、缩放平移、鼠标处像素 RGBA 读数、图层切换。
用法：DISPLAY=:99 python3 psdview.py doc.psd [--size 1200x800]
"""
import argparse
import sys

import numpy as np
import tkinter as tk
from tkinter import ttk
from PIL import Image, ImageTk
from psd_tools import PSDImage

CHECKER = 8
MIN_SCALE, MAX_SCALE = 0.02, 32.0


def checker(size, cell=CHECKER):
    w, h = size
    im = Image.new("RGB", (max(w, 1), max(h, 1)), (58, 58, 58))
    d = Image.new("L", (cell, cell), 0)
    for y in range(cell):
        for x in range(cell):
            if (x < cell // 2) ^ (y < cell // 2):
                d.putpixel((x, y), 255)
    light = Image.new("RGB", (cell, cell), (86, 86, 86))
    dark = Image.new("RGB", (cell, cell), (58, 58, 58))
    tile = Image.composite(light, dark, d)
    for y in range(0, h, cell):
        for x in range(0, w, cell):
            im.paste(tile, (x, y))
    return im


class Viewer:
    def __init__(self, root, path):
        self.root = root
        self.path = path
        self.psd = PSDImage.open(path)
        self.doc_w, self.doc_h = self.psd.width, self.psd.height
        self.img = None
        self.arr = None
        self.scale = 1.0
        self.ox = self.oy = 0
        self.photo = None
        self.drag = None
        self.current = "全图"
        self._build()
        self.load_source(None)
        root.after(80, self.fit)

    def _build(self):
        self.root.title(f"psdview — {self.path.rsplit('/', 1)[-1]}")
        bar = ttk.Frame(self.root)
        bar.pack(side="top", fill="x")
        self.lbl_doc = ttk.Label(
            bar,
            text=f"画布 {self.doc_w}×{self.doc_h}  {self.psd.depth}bit  {self.psd.channels}ch",
        )
        self.lbl_doc.pack(side="left", padx=8, pady=4)
        self.lbl_zoom = ttk.Label(bar, text="—")
        self.lbl_zoom.pack(side="right", padx=8)

        body = ttk.Frame(self.root)
        body.pack(fill="both", expand=True)

        left = ttk.Frame(body, width=250)
        left.pack(side="left", fill="y")
        left.pack_propagate(False)
        ttk.Label(left, text="图层").pack(anchor="w", padx=6, pady=(6, 2))
        self.tree = ttk.Treeview(left, columns=("kind",), show="tree headings", height=20)
        self.tree.heading("#0", text="名称")
        self.tree.heading("kind", text="类型")
        self.tree.column("#0", width=170)
        self.tree.column("kind", width=60)
        self.tree.pack(fill="both", expand=True, padx=6)
        self.tree.bind("<<TreeviewSelect>>", self.on_select)

        self.canvas = tk.Canvas(body, bg="#1e1e1e", highlightthickness=0)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.canvas.bind("<Motion>", self.on_motion)
        self.canvas.bind("<ButtonPress-2>", self.start_drag)
        self.canvas.bind("<B2-Motion>", self.on_drag)
        self.canvas.bind("<ButtonRelease-2>", self.end_drag)
        self.canvas.bind("<Button-4>", lambda e: self.zoom(1.25, e.x, e.y))
        self.canvas.bind("<Button-5>", lambda e: self.zoom(0.8, e.x, e.y))
        self.canvas.bind("<Configure>", lambda e: self.render())

        self.status = ttk.Label(self.root, text="就绪", anchor="w")
        self.status.pack(side="bottom", fill="x")

        self.root.bind("<Key-0>", lambda e: self.fit())
        self.root.bind("<Key-1>", lambda e: self.set_scale(1.0))
        self.root.bind("<Key-plus>", lambda e: self.zoom(1.25, None, None))
        self.root.bind("<Key-equal>", lambda e: self.zoom(1.25, None, None))
        self.root.bind("<Key-minus>", lambda e: self.zoom(0.8, None, None))

        self.populate()

    def populate(self):
        self.tree.delete(*self.tree.get_children())
        self.tree.insert("", "end", iid="__doc__", text="◉ 全图（合成）", values=("composite",))

        def add(layer, parent):
            iid = f"L{id(layer)}"
            flag = "" if layer.is_visible() else "◌ "
            self.tree.insert(parent, "end", iid=iid, text=f"{flag}{layer.name}", values=(layer.kind,))
            self.nodes[iid] = layer
            if layer.is_group():
                for child in layer:
                    add(child, iid)

        self.nodes = {"__doc__": None}
        for layer in self.psd:
            add(layer, "")

    def on_select(self, _=None):
        sel = self.tree.selection()
        if not sel:
            return
        iid = sel[0]
        self.load_source(self.nodes.get(iid))
        self.fit()

    def load_source(self, layer):
        try:
            if layer is None:
                img = self.psd.composite()
                self.current = "全图（合成）"
            else:
                img = layer.composite() if layer.is_group() else PI.layer_image(layer)
                self.current = layer.name
            if img is None:
                raise ValueError("该图层没有可渲染的像素")
            self.img = img.convert("RGBA")
            self.arr = np.array(self.img)
            self.status.configure(text=f"已载入 {self.current}  {self.img.width}×{self.img.height}")
        except Exception as e:
            self.img = None
            self.arr = None
            self.status.configure(text=f"无法渲染 {self.current}：{e}")
        self.render()

    def fit(self):
        cw = self.canvas.winfo_width() or 800
        ch = self.canvas.winfo_height() or 600
        if not self.img:
            return
        w, h = self.img.size
        s = min(cw / w, ch / h, 8.0)
        self.scale = max(s, MIN_SCALE)
        self.ox = (cw - int(w * self.scale)) // 2
        self.oy = (ch - int(h * self.scale)) // 2
        self.render()

    def set_scale(self, s):
        self.zoom(s / self.scale, None, None)

    def zoom(self, factor, mx, my):
        if not self.img:
            return
        cw = self.canvas.winfo_width()
        ch = self.canvas.winfo_height()
        new = min(max(self.scale * factor, MIN_SCALE), MAX_SCALE)
        if mx is None:
            mx, my = cw // 2, ch // 2
        dx = (mx - self.ox) / self.scale
        dy = (my - self.oy) / self.scale
        self.scale = new
        self.ox = int(mx - dx * new)
        self.oy = int(my - dy * new)
        self.render()

    def start_drag(self, e):
        self.drag = (e.x, e.y, self.ox, self.oy)

    def on_drag(self, e):
        if not self.drag:
            return
        x0, y0, ox0, oy0 = self.drag
        self.ox = ox0 + (e.x - x0)
        self.oy = oy0 + (e.y - y0)
        self.render()

    def end_drag(self, _e):
        self.drag = None

    def render(self):
        self.canvas.delete("all")
        self.lbl_zoom.configure(text=f"缩放 {self.scale*100:.0f}%")
        if not self.img:
            return
        w, h = self.img.size
        dw = max(int(w * self.scale), 1)
        dh = max(int(h * self.scale), 1)
        big = self.img.resize((dw, dh), Image.NEAREST)
        bg = checker((dw, dh))
        composed = Image.alpha_composite(bg.convert("RGBA"), big)
        self.photo = ImageTk.PhotoImage(composed)
        self.canvas.create_image(self.ox, self.oy, anchor="nw", image=self.photo)

    def on_motion(self, e):
        if self.arr is None:
            return
        x = int((e.x - self.ox) / self.scale)
        y = int((e.y - self.oy) / self.scale)
        h, w = self.arr.shape[:2]
        if not (0 <= x < w and 0 <= y < h):
            self.status.configure(text=f"图层 {self.current}  | 坐标 {x},{y} 越界")
            return
        r, g, b, a = (int(v) for v in self.arr[y, x])
        self.status.configure(
            text=(f"图层 {self.current}  | 坐标 {x},{y}  | RGBA({r},{g},{b},{a})  "
                  f"#{r:02X}{g:02X}{b:02X}  | 缩放 {self.scale*100:.0f}%")
        )


def main():
    ap = argparse.ArgumentParser(description="X11 下的 PSD 像素查看器")
    ap.add_argument("path")
    ap.add_argument("--size", default="1200x800", help="窗口尺寸，默认 1200x800")
    a = ap.parse_args()
    w, h = (int(v) for v in a.size.lower().split("x"))
    root = tk.Tk()
    root.geometry(f"{w}x{h}")
    Viewer(root, a.path)
    root.mainloop()


if __name__ == "__main__":
    main()
