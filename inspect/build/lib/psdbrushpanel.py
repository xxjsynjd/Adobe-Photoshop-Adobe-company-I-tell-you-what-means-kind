"""画笔预设面板（可停靠）：缩略图网格 + 搜索 + ABR 载入。

缩略图直接从 studio.brushes 里的笔尖掩膜渲染（PIL 生成 PNG 再喂 tk.PhotoImage，
不依赖 ImageTk）；程序生成的圆头笔按硬度画软边。点一下即选用，右键可重命名/复制/删除。
"""

import base64
import io
import tkinter as tk
from tkinter import simpledialog, messagebox, filedialog

CELL_W, CELL_H = 78, 86
THUMB = 56

LIGHT = dict(bg="#FFFFFF", fg="#1F1F1F", sub="#6B6B6B", line="#E3E1DF",
             hover="#F2F1F0", sel="#2B579A", cell="#FAFAFA")
DARK = dict(bg="#252526", fg="#E8E8E8", sub="#9A9A9A", line="#3E3E42",
            hover="#333337", sel="#4C9AFF", cell="#2D2D30")


class BrushPanel(tk.Frame):
    def __init__(self, master, studio):
        super().__init__(master, bd=0, highlightthickness=0)
        self.studio = studio
        self.dark = False
        self._cache = {}
        self._cells = []
        self._cols = 3
        self._hover = -1
        # 顶部工具条：搜索 + 载入
        top = tk.Frame(self, bd=0, highlightthickness=0)
        top.pack(fill="x", padx=6, pady=(6, 3))
        self.q = tk.StringVar()
        self.ent = tk.Entry(top, textvariable=self.q, bd=0, highlightthickness=1,
                            font=("Microsoft YaHei UI", 9), width=8)
        self.ent.pack(side="left", fill="x", expand=True, ipady=2)
        self.q.trace_add("write", lambda *a: self.reload())
        self.btn_load = tk.Button(top, text="载入…", bd=0, relief="flat",
                                  font=("Microsoft YaHei UI", 8), command=self.load_abr,
                                  cursor="hand2", padx=6)
        self.btn_load.pack(side="left", padx=(4, 0))
        # 网格
        body = tk.Frame(self, bd=0, highlightthickness=0)
        body.pack(fill="both", expand=True, padx=2, pady=2)
        self.cv = tk.Canvas(body, bd=0, highlightthickness=0)
        self.sb = tk.Scrollbar(body, orient="vertical", command=self.cv.yview,
                               width=10, bd=0, relief="flat")
        self.cv.configure(yscrollcommand=self.sb.set)
        self.sb.pack(side="right", fill="y")
        self.cv.pack(side="left", fill="both", expand=True)
        self.cv.bind("<Button-1>", self._on_click)
        self.cv.bind("<Button-3>", self._on_menu)
        self.cv.bind("<MouseWheel>", self._on_wheel)
        self.cv.bind("<Button-4>", lambda e: self.cv.yview_scroll(-1, "units"))
        self.cv.bind("<Button-5>", lambda e: self.cv.yview_scroll(1, "units"))
        self.cv.bind("<Configure>", lambda e: self._relayout_cols())
        self.bind("<Destroy>", lambda e: self._cache.clear())
        self._apply_colors()
        self.reload()

    # ---------- 配色 ----------
    def set_dark(self, dark):
        self.dark = bool(dark)
        self._cache.clear()
        self._apply_colors()
        self.reload()

    def _pal(self):
        return DARK if self.dark else LIGHT

    def _apply_colors(self):
        p = self._pal()
        try:
            self.configure(bg=p["bg"])
            self.cv.configure(bg=p["bg"])
            self.ent.configure(bg=p["cell"] if self.dark else "#FFFFFF",
                               fg=p["fg"], insertbackground=p["fg"],
                               highlightbackground=p["line"],
                               highlightcolor=p["sel"])
            self.btn_load.configure(bg=p["bg"], fg=p["fg"],
                                    activebackground=p["hover"], activeforeground=p["fg"])
            top = self.ent.master
            top.configure(bg=p["bg"])
            self.sb.configure(bg=p["bg"], troughcolor=p["bg"], activebackground=p["hover"],
                              highlightthickness=0)
        except Exception:
            pass

    # ---------- 缩略图 ----------
    def _thumb(self, i):
        key = (i, self.dark)
        if key in self._cache:
            return self._cache[key]
        b = self.studio.brushes[i]
        p = self._pal()
        # 掩膜/程序圆 -> 灰度图，再按底色合成
        from PIL import Image
        import numpy as np
        size = THUMB
        tip = b.get("tip")
        if tip is not None:
            m = np.clip(np.asarray(tip, dtype="float32"), 0, 1)
            im = Image.fromarray((m * 255).astype("uint8"), "L")
            im.thumbnail((size - 6, size - 6), Image.LANCZOS)
        else:
            hard = float(b.get("hardness", 1.0))
            r = (size - 8) / 2.0
            yy, xx = np.mgrid[0:size, 0:size]
            d = np.sqrt((xx - size / 2.0) ** 2 + (yy - size / 2.0) ** 2)
            edge = max(1.0, r * (1.0 - hard) * 1.6 + 0.8)
            alpha = np.clip((r - d) / edge + 0.5, 0, 1)
            im = Image.fromarray((alpha * 255).astype("uint8"), "L")
        ink = (232, 232, 232) if self.dark else (32, 32, 32)
        bg = (45, 45, 48) if self.dark else (250, 250, 250)
        base = Image.new("RGB", (size, size), bg)
        w, h = im.size
        layer = Image.new("RGB", (size, size), ink)
        mask = Image.new("L", (size, size), 0)
        mask.paste(im, ((size - w) // 2, (size - h) // 2))
        base = Image.composite(layer, base, mask)
        buf = io.BytesIO()
        base.save(buf, "PNG")
        img = tk.PhotoImage(data=base64.b64encode(buf.getvalue()).decode("ascii"))
        self._cache[key] = img
        return img

    # ---------- 绘制 ----------
    def _visible(self):
        q = (self.q.get() or "").strip().lower()
        out = []
        for i, b in enumerate(self.studio.brushes):
            if q and q not in str(b.get("name", "")).lower():
                continue
            out.append(i)
        return out

    def _relayout_cols(self):
        w = max(1, self.cv.winfo_width())
        cols = max(1, (w - 4) // CELL_W)
        if cols != self._cols:
            self._cols = cols
            self.reload()

    def reload(self):
        p = self._pal()
        cv = self.cv
        cv.delete("all")
        self._cells = []
        items = self._visible()
        cols = self._cols
        sel = getattr(self.studio, "brush_index", 0)
        for n, i in enumerate(items):
            r, c = divmod(n, cols)
            x0 = 2 + c * CELL_W
            y0 = 2 + r * CELL_H
            x1, y1 = x0 + CELL_W - 4, y0 + CELL_H - 4
            cv.create_rectangle(x0, y0, x1, y1, outline="", fill=p["bg"])
            if i == sel:
                cv.create_rectangle(x0, y0, x1, y1, outline=p["sel"], width=2)
            b = self.studio.brushes[i]
            try:
                img = self._thumb(i)
                cv.create_image((x0 + x1) // 2, y0 + 30, image=img)
            except Exception:
                cv.create_oval(x0 + 14, y0 + 8, x1 - 14, y0 + 52, outline=p["sub"])
            label = "%d px" % int(b.get("size", 0))
            cv.create_text((x0 + x1) // 2, y1 - 12, text=label, fill=p["sub"],
                           font=("Microsoft YaHei UI", 8))
            self._cells.append((x0, y0, x1, y1, i))
        rows = (len(items) + cols - 1) // cols
        cv.configure(scrollregion=(0, 0, cols * CELL_W + 4, max(1, rows * CELL_H + 4)))
        if not items:
            cv.create_text(10, 10, anchor="nw", fill=p["sub"],
                           text="没有匹配的画笔", font=("Microsoft YaHei UI", 9))

    # ---------- 交互 ----------
    def _hit(self, e):
        x, y = self.cv.canvasx(e.x), self.cv.canvasy(e.y)
        for x0, y0, x1, y1, i in self._cells:
            if x0 <= x <= x1 and y0 <= y <= y1:
                return i
        return -1

    def _select(self, i):
        self.studio.brush_index = i
        try:
            self.studio.refresh_brush_label()
        except Exception:
            pass
        self.reload()
        b = self.studio.brushes[i]
        try:
            self.studio.status("画笔：%s  %d px" % (b.get("name"), int(b.get("size", 0))))
        except Exception:
            pass

    def _on_click(self, e):
        i = self._hit(e)
        if i >= 0:
            self._select(i)

    def _on_wheel(self, e):
        delta = -1 if getattr(e, "delta", 0) > 0 else 1
        self.cv.yview_scroll(delta, "units")

    def _on_menu(self, e):
        i = self._hit(e)
        if i < 0:
            return
        self._select(i)

        def rename():
            b = self.studio.brushes[i]
            new = simpledialog.askstring("重命名画笔", "名称：",
                                         initialvalue=b.get("name", ""), parent=self)
            if new:
                b["name"] = new.strip()
                self.reload()
                self._save()

        def delete():
            if len(self.studio.brushes) <= 1:
                messagebox.showwarning("画笔预设", "至少要留一支画笔", parent=self)
                return
            del self.studio.brushes[i]
            self.studio.brush_index = min(self.studio.brush_index, len(self.studio.brushes) - 1)
            try:
                self.studio.refresh_brush_label()
            except Exception:
                pass
            self.reload()
            self._save()

        def dup():
            import copy
            b = copy.deepcopy(self.studio.brushes[i])
            b["name"] = b.get("name", "画笔") + " 副本"
            self.studio.brushes.insert(i + 1, b)
            self.reload()
            self._save()

        m = tk.Menu(self, tearoff=0)
        m.add_command(label="重命名…", command=rename)
        m.add_command(label="复制", command=dup)
        m.add_command(label="删除", command=delete)
        m.add_separator()
        m.add_command(label="预设管理器…", command=self.open_manager)
        try:
            m.tk_popup(e.x_root, e.y_root)
        finally:
            m.grab_release()

    def _save(self):
        try:
            import os, abrread as AR, psdconfig as CFG
            path = os.path.expanduser(CFG.get(self.studio.cfg, "plugins.brush_file",
                                              "~/.psdstudio_brushes.npz")
                                      or "~/.psdstudio_brushes.npz")
            AR.save_presets(self.studio.brushes, path)
        except Exception:
            pass

    # ---------- 载入 ABR ----------
    def load_abr(self):
        path = filedialog.askopenfilename(
            parent=self, title="选择 Photoshop 画笔集",
            filetypes=[("Photoshop 画笔集", "*.abr"), ("所有文件", "*.*")])
        if not path:
            return
        try:
            import abrread as AR
            recs = AR.load(path)
        except Exception as e:
            messagebox.showerror("ABR 载入失败", "%s: %s" % (type(e).__name__, e), parent=self)
            return
        if not recs:
            messagebox.showinfo("没有笔尖", "这个 ABR 里没有可用的取样笔刷（可能只有计算笔刷）。",
                                parent=self)
            return
        import os
        for r in recs:
            self.studio.brushes.append(AR.to_preset(r))
        self.studio.brush_index = len(self.studio.brushes) - len(recs)
        self._cache.clear()
        self.reload()
        self._save()
        try:
            self.studio.refresh_brush_label()
            self.studio.status("从 ABR 载入 %d 支画笔（%s）" %
                               (len(recs), os.path.basename(path)))
        except Exception:
            pass

    def open_manager(self):
        try:
            import psdoptions as OPT
            OPT.PresetsManager(self.studio)
        except Exception:
            try:
                from psdedit_ui import BrushDialog
                BrushDialog(self.studio)
            except Exception:
                pass
