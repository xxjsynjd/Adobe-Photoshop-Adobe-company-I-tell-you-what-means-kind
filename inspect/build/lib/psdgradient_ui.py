#!/python3
"""psdgradient_ui —— 渐变编辑器（PS「渐变编辑器」对话框）+ 渐变工具上色入口。

编辑器结构对着 PS 摆：
    左：预设列表（带缩略条）
    右：名称 / 平滑度 / 大预览条 / 色标条（含中点菱形）/ 不透明度条
        选项：反向 仿色 透明度
        按钮：新建 删除 载入… 存储… 确定 取消
"""
import copy
import json
import os
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, colorchooser

from PIL import Image, ImageTk

import psdgradient as PG

STRIP_W = 560
STRIP_H = 26
MARK_H = 34


def _hex(rgb):
    return "#%02X%02X%02X" % tuple(int(v) for v in rgb[:3])


def _to_tk(img):
    return ImageTk.PhotoImage(img)


class GradientEditor(tk.Toplevel):
    """模态渐变编辑器；确定后 self.result 是一份改好的 Gradient 副本。"""

    def __init__(self, master, grad, presets=None):
        super().__init__(master)
        self.title("渐变编辑器")
        self.configure(bg="#F3F2F1")
        self.resizable(False, False)
        self.transient(master.winfo_toplevel())
        self.result = None
        self.grad = grad.copy().clamp()
        self.presets = [p.copy() for p in (presets or PG.presets())]
        self.cur_pick = 0
        self.sel = ("c", 0)          # ("c"色标 / "cm"色标中点 / "a"透明标 / "am"透明中点, 序号)
        self._drag = None
        self._imgs = {}              # 保住 PhotoImage，不然会被回收变空白
        self._build()
        self._sync_all()
        self._center(master)
        try:
            self.grab_set()
        except Exception:
            pass

    # ---------------- 布局 ----------------
    def _build(self):
        left = tk.Frame(self, bg="#F3F2F1")
        left.pack(side="left", fill="y", padx=(10, 6), pady=10)
        tk.Label(left, text="预设", bg="#F3F2F1", fg="#323130",
                 font=("Segoe UI", 10, "bold")).pack(anchor="w")
        box = tk.Frame(left, bg="#FFFFFF", highlightthickness=1,
                       highlightbackground="#D2D0CE")
        box.pack(fill="both", expand=True)
        self.plist = tk.Canvas(box, width=190, height=330, bg="#FFFFFF",
                               highlightthickness=0, yscrollincrement=26)
        self.plist.pack(side="left", fill="both", expand=True)
        sb = ttk.Scrollbar(box, orient="vertical", command=self.plist.yview)
        sb.pack(side="right", fill="y")
        self.plist.configure(yscrollcommand=sb.set)
        self.plist.bind("<Button-1>", self._on_pick)
        for seq in ("<Button-4>", "<Button-5>", "<MouseWheel>"):
            self.plist.bind(seq, self._on_wheel)
        rowb = tk.Frame(left, bg="#F3F2F1")
        rowb.pack(fill="x", pady=(6, 0))
        for txt, cmd in (("新建", self._new_preset), ("删除", self._del_preset)):
            tk.Button(rowb, text=txt, width=6, relief="flat", bg="#EDEBE9",
                      activebackground="#E1DFDD", command=cmd).pack(side="left", padx=(0, 4))

        right = tk.Frame(self, bg="#F3F2F1")
        right.pack(side="left", fill="both", expand=True, padx=(6, 10), pady=10)

        top = tk.Frame(right, bg="#F3F2F1")
        top.pack(fill="x")
        tk.Label(top, text="名称", bg="#F3F2F1").pack(side="left")
        self.var_name = tk.StringVar(value=self.grad.name)
        e = ttk.Entry(top, textvariable=self.var_name, width=22)
        e.pack(side="left", padx=(4, 14))
        e.bind("<FocusOut>", lambda ev: self._sync_all())
        tk.Label(top, text="平滑度", bg="#F3F2F1").pack(side="left")
        self.var_smooth = tk.IntVar(value=int(self.grad.smoothness))
        sc = ttk.Scale(top, from_=0, to=100, variable=self.var_smooth,
                       command=lambda v: self._on_smooth(), length=120)
        sc.pack(side="left", padx=4)
        self.lbl_smooth = tk.Label(top, text="100%", bg="#F3F2F1", width=5)
        self.lbl_smooth.pack(side="left")

        self.cv_preview = tk.Canvas(right, width=STRIP_W, height=STRIP_H + 8,
                                    bg="#FFFFFF", highlightthickness=1,
                                    highlightbackground="#C8C6C4")
        self.cv_preview.pack(pady=(8, 2), anchor="w")

        tk.Label(right, text="色标", bg="#F3F2F1", fg="#605E5C").pack(anchor="w")
        self.cv_color = tk.Canvas(right, width=STRIP_W, height=STRIP_H + MARK_H + 8,
                                  bg="#FFFFFF", highlightthickness=1,
                                  highlightbackground="#C8C6C4")
        self.cv_color.pack(anchor="w")

        tk.Label(right, text="不透明度", bg="#F3F2F1", fg="#605E5C").pack(anchor="w", pady=(6, 0))
        self.cv_alpha = tk.Canvas(right, width=STRIP_W, height=STRIP_H + MARK_H + 8,
                                  bg="#FFFFFF", highlightthickness=1,
                                  highlightbackground="#C8C6C4")
        self.cv_alpha.pack(anchor="w")

        for cv in (self.cv_color, self.cv_alpha):
            cv.bind("<Button-1>", self._on_strip_press)
            cv.bind("<B1-Motion>", self._on_strip_drag)
            cv.bind("<ButtonRelease-1>", self._on_strip_release)
            cv.bind("<Double-Button-1>", self._on_strip_double)
            cv.bind("<Button-3>", self._on_strip_right)

        info = tk.Frame(right, bg="#F3F2F1")
        info.pack(fill="x", pady=(6, 0))
        tk.Label(info, text="位置", bg="#F3F2F1").pack(side="left")
        self.var_pos = tk.StringVar(value="0")
        self.sp_pos = ttk.Spinbox(info, from_=0, to=100, increment=1, width=6,
                                  textvariable=self.var_pos, command=self._on_pos_entry)
        self.sp_pos.pack(side="left", padx=(4, 2))
        self.sp_pos.bind("<Return>", lambda e: self._on_pos_entry())
        tk.Label(info, text="%", bg="#F3F2F1").pack(side="left", padx=(0, 10))
        self.btn_color = tk.Button(info, text="颜色", width=5, relief="flat",
                                   bg="#EDEBE9", command=self._pick_color)
        self.btn_color.pack(side="left", padx=(0, 6))

        tk.Label(info, text="不透明度", bg="#F3F2F1").pack(side="left", padx=(10, 0))
        self.var_alp = tk.StringVar(value="100")
        self.sp_alp = ttk.Spinbox(info, from_=0, to=100, increment=1, width=5,
                                  textvariable=self.var_alp, command=self._on_alpha_entry)
        self.sp_alp.pack(side="left", padx=(4, 2))
        self.sp_alp.bind("<Return>", lambda e: self._on_alpha_entry())
        self.sp_alp.bind("<FocusOut>", lambda e: self._on_alpha_entry())
        self.sp_alp.bind("<Up>", lambda e: self._nudge_alpha(+1))
        self.sp_alp.bind("<Down>", lambda e: self._nudge_alpha(-1))
        tk.Label(info, text="%", bg="#F3F2F1").pack(side="left", padx=(0, 10))
        self.lbl_alpha = tk.Label(info, text="", bg="#F3F2F1", fg="#8A8886")
        self.lbl_alpha.pack(side="left")

        opts = tk.Frame(right, bg="#F3F2F1")
        opts.pack(fill="x", pady=(8, 0))
        self.var_rev = tk.BooleanVar(value=self.grad.reverse)
        self.var_dither = tk.BooleanVar(value=self.grad.dither)
        self.var_trans = tk.BooleanVar(value=self.grad.transparency)
        for txt, var, key in (("反向", self.var_rev, "reverse"),
                              ("仿色", self.var_dither, "dither"),
                              ("透明度", self.var_trans, "transparency")):
            tk.Checkbutton(opts, text=txt, variable=var, bg="#F3F2F1",
                           activebackground="#F3F2F1",
                           command=lambda k=key: self._on_flag(k)).pack(side="left", padx=(0, 12))

        nrow = tk.Frame(right, bg="#F3F2F1")      # 技术预览 ▸ 杂色渐变
        nrow.pack(fill="x", pady=(6, 0))
        self.var_noise = tk.BooleanVar(value=bool(getattr(self.grad, "noise", False)))
        tk.Checkbutton(nrow, text="杂色", variable=self.var_noise, bg="#F3F2F1",
                       activebackground="#F3F2F1",
                       command=self._on_noise).pack(side="left")
        tk.Label(nrow, text="粗糙度", bg="#F3F2F1").pack(side="left", padx=(6, 2))
        self.var_rough = tk.IntVar(value=int(getattr(self.grad, "roughness", 50)))
        ttk.Scale(nrow, from_=0, to=100, variable=self.var_rough, length=90,
                  command=lambda v: self._on_noise()).pack(side="left")
        self.lbl_rough = tk.Label(nrow, text="%d%%" % self.var_rough.get(),
                                  bg="#F3F2F1", width=5)
        self.lbl_rough.pack(side="left")
        tk.Label(nrow, text="模型", bg="#F3F2F1").pack(side="left", padx=(6, 2))
        self.var_model = tk.StringVar(value=getattr(self.grad, "model", "RGB"))
        cb = ttk.Combobox(nrow, textvariable=self.var_model, width=6, state="readonly",
                          values=("RGB", "HSB"))
        cb.pack(side="left")
        cb.bind("<<ComboboxSelected>>", lambda e: self._on_noise())

        foot = tk.Frame(right, bg="#F3F2F1")
        foot.pack(fill="x", pady=(12, 0))
        for txt, cmd in (("载入…", self._load), ("存储…", self._save)):
            tk.Button(foot, text=txt, width=7, relief="flat", bg="#EDEBE9",
                      command=cmd).pack(side="left", padx=(0, 6))
        tk.Button(foot, text="取消", width=7, relief="flat", bg="#EDEBE9",
                  command=self._cancel).pack(side="right")
        tk.Button(foot, text="确定", width=7, relief="flat", bg="#2B579A",
                  fg="#FFFFFF", activebackground="#1F4A8A", activeforeground="#FFFFFF",
                  command=self._ok).pack(side="right", padx=(0, 6))

        self.bind("<Escape>", lambda e: self._cancel())
        self.protocol("WM_DELETE_WINDOW", self._cancel)

    def _center(self, master):
        self.update_idletasks()
        try:
            top = master.winfo_toplevel()
            x = top.winfo_rootx() + max((top.winfo_width() - self.winfo_width()) // 2, 20)
            y = top.winfo_rooty() + max((top.winfo_height() - self.winfo_height()) // 3, 20)
            self.geometry("+%d+%d" % (x, y))
        except Exception:
            pass

    # ---------------- 画 ----------------
    def _sync_all(self):
        self.grad.name = self.var_name.get() or "自定渐变"
        self.grad.smoothness = int(self.var_smooth.get())
        self.lbl_smooth.configure(text="%d%%" % self.grad.smoothness)
        self._draw_presets()
        self._draw_preview()
        self._draw_color()
        self._draw_alpha()
        self._sync_info()

    def _draw_presets(self):
        c = self.plist
        c.delete("all")
        y = 0
        for i, g in enumerate(self.presets):
            if i == self.cur_pick:
                c.create_rectangle(2, y, 190, y + 26, fill="#E1F0FF", outline="")
            img = _to_tk(g.strip(120, 16))
            self._imgs["p%d" % i] = img
            c.create_image(8, y + 5, image=img, anchor="nw")
            c.create_text(132, y + 13, text=g.name[:8], anchor="w",
                          font=("Segoe UI", 9), fill="#323130")
            y += 26
        c.configure(scrollregion=(0, 0, 190, max(y, 330)))

    def _draw_preview(self):
        c = self.cv_preview
        c.delete("all")
        img = self.grad.strip(STRIP_W - 4, STRIP_H, checker=True)
        tkimg = _to_tk(img)
        self._imgs["preview"] = tkimg
        c.create_image(2, 2, image=tkimg, anchor="nw")

    MARGIN = 10                                 # 首尾色标留边，不然三角形会被条子边缘切掉

    def _px(self, pos):
        return self.MARGIN + pos * (STRIP_W - 2 * self.MARGIN)

    def _pos_of(self, x):
        span = float(STRIP_W - 2 * self.MARGIN)
        return min(max((x - self.MARGIN) / span, 0.0), 1.0)

    def _draw_color(self):
        c = self.cv_color
        c.delete("all")
        img = self.grad.strip(STRIP_W - 4, STRIP_H, checker=True)
        tkimg = _to_tk(img)
        self._imgs["cstrip"] = tkimg
        c.create_image(2, 2, image=tkimg, anchor="nw")
        base = STRIP_H + 8
        # 中点菱形
        for i in range(len(self.grad.colors) - 1):
            p0, p1 = self.grad.colors[i][0], self.grad.colors[i + 1][0]
            mp = p0 + self.grad.c_mid[i] * (p1 - p0)
            x = self._px(mp)
            sel = (self.sel == ("cm", i))
            c.create_polygon(x, base + 6, x + 5, base + 11, x, base + 16, x - 5, base + 11,
                             fill="#FFFFFF", outline="#2B579A" if sel else "#8A8886")
        # 色标
        for i, (pos, col) in enumerate(self.grad.colors):
            x = self._px(pos)
            sel = (self.sel == ("c", i))
            c.create_polygon(x, base + 4, x + 6, base + 12, x - 6, base + 12,
                             fill=_hex(col), outline="#2B579A" if sel else "#605E5C")
            c.create_rectangle(x - 6, base + 11, x + 6, base + 14, fill=_hex(col),
                               outline="")

    def _draw_alpha(self):
        c = self.cv_alpha
        c.delete("all")
        lut = self.grad.lut(STRIP_W - 4)
        row = []
        for x in range(STRIP_W - 4):
            r, g, b, a = lut[min(x, lut.shape[0] - 1)]
            row.append((int(r), int(g), int(b), int(a)))
        img = Image.new("RGBA", (STRIP_W - 4, STRIP_H))
        img.putdata(row * STRIP_H)
        back = PG._checker(STRIP_W - 4, STRIP_H)
        shown = Image.alpha_composite(back, img).convert("RGB")
        tkimg = _to_tk(shown)
        self._imgs["astrip"] = tkimg
        c.create_image(2, 2, image=tkimg, anchor="nw")
        base = STRIP_H + 8
        for i in range(len(self.grad.alphas) - 1):
            p0, p1 = self.grad.alphas[i][0], self.grad.alphas[i + 1][0]
            mp = p0 + self.grad.a_mid[i] * (p1 - p0)
            x = self._px(mp)
            sel = (self.sel == ("am", i))
            c.create_polygon(x, base + 6, x + 5, base + 11, x, base + 16, x - 5, base + 11,
                             fill="#FFFFFF", outline="#2B579A" if sel else "#8A8886")
        for i, (pos, a) in enumerate(self.grad.alphas):
            x = self._px(pos)
            sel = (self.sel == ("a", i))
            shade = "#%02X%02X%02X" % ((a, a, a))
            c.create_polygon(x, base + 2, x + 6, base + 11, x, base + 20, x - 6, base + 11,
                             fill=shade, outline="#2B579A" if sel else "#605E5C")

    def _sync_info(self):
        kind, idx = self.sel
        if kind == "c":
            self.sp_pos.configure(state="normal")
            self.var_pos.set(str(int(round(self.grad.colors[idx][0] * 100))))
            self.btn_color.configure(state="normal", bg=_hex(self.grad.colors[idx][1]))
            self.sp_alp.configure(state="disabled")
            self.var_alp.set("")
            self.lbl_alpha.configure(text="")
        elif kind == "a":
            self.sp_pos.configure(state="normal")
            self.var_pos.set(str(int(round(self.grad.alphas[idx][0] * 100))))
            self.btn_color.configure(state="disabled", bg="#EDEBE9")
            self.sp_alp.configure(state="normal")
            self.var_alp.set(str(int(round(self.grad.alphas[idx][1] * 100.0 / 255))))
            self.lbl_alpha.configure(text="")
        else:
            self.sp_pos.configure(state="disabled")
            self.btn_color.configure(state="disabled", bg="#EDEBE9")
            self.sp_alp.configure(state="disabled")
            self.var_alp.set("")
            mids = self.grad.c_mid if kind == "cm" else self.grad.a_mid
            self.var_pos.set(str(int(round(mids[idx] * 100))))
            self.lbl_alpha.configure(text="中点" if kind in ("cm", "am") else "")

    # ---------------- 交互 ----------------
    def _hit(self, cv, x, y):
        """返回 (kind, idx) 或 None；kind = c / cm / a / am。"""
        if cv is self.cv_color:
            base = STRIP_H + 8
            for i in range(len(self.grad.colors) - 1):
                p0, p1 = self.grad.colors[i][0], self.grad.colors[i + 1][0]
                mp = p0 + self.grad.c_mid[i] * (p1 - p0)
                if abs(self._px(mp) - x) <= 6 and base + 5 <= y <= base + 17:
                    return ("cm", i)
            for i, (pos, _c) in enumerate(self.grad.colors):
                if abs(self._px(pos) - x) <= 7 and base <= y <= base + 16:
                    return ("c", i)
        else:
            base = STRIP_H + 8
            for i in range(len(self.grad.alphas) - 1):
                p0, p1 = self.grad.alphas[i][0], self.grad.alphas[i + 1][0]
                mp = p0 + self.grad.a_mid[i] * (p1 - p0)
                if abs(self._px(mp) - x) <= 6 and base + 5 <= y <= base + 17:
                    return ("am", i)
            for i, (pos, _a) in enumerate(self.grad.alphas):
                if abs(self._px(pos) - x) <= 7 and base + 0 <= y <= base + 22:
                    return ("a", i)
        return None

    def _on_strip_press(self, e):
        cv = e.widget
        hit = self._hit(cv, e.x, e.y)
        if hit is not None:
            self.sel = hit
            self._drag = (hit, cv)
            self._sync_all()
            return
        if e.y <= STRIP_H + 6:                     # 点条子上：加一个新色标
            pos = self._pos_of(e.x)
            if cv is self.cv_color:
                col = self.grad.sample(pos)[:3]
                self.grad.colors.append((pos, tuple(col)))
                self.grad.c_mid = [0.5] * max(len(self.grad.colors) - 2, 0)
                self.grad.clamp()
                idx = [i for i, s in enumerate(self.grad.colors) if abs(s[0] - pos) < 1e-6]
                self.sel = ("c", idx[0] if idx else 0)
            else:
                a = self.grad.sample(pos)[3]
                self.grad.alphas.append((pos, int(a)))
                self.grad.a_mid = [0.5] * max(len(self.grad.alphas) - 2, 0)
                self.grad.clamp()
                idx = [i for i, s in enumerate(self.grad.alphas) if abs(s[0] - pos) < 1e-6]
                self.sel = ("a", idx[0] if idx else 0)
            self._sync_all()

    def _on_strip_drag(self, e):
        if not self._drag:
            return
        (kind, idx), cv = self._drag
        if e.y > STRIP_H + MARK_H + 6:             # 拖出条外 → 松手时删
            return
        pos = self._pos_of(e.x)
        if kind == "c":
            if idx in (0, len(self.grad.colors) - 1):
                return
            self.grad.colors[idx] = (pos, self.grad.colors[idx][1])
            self.grad.clamp()
        elif kind == "a":
            if idx in (0, len(self.grad.alphas) - 1):
                return
            self.grad.alphas[idx] = (pos, self.grad.alphas[idx][1])
            self.grad.clamp()
        elif kind == "cm":
            p0 = self.grad.colors[idx][0]
            p1 = self.grad.colors[idx + 1][0]
            self.grad.c_mid[idx] = (pos - p0) / (p1 - p0) if p1 > p0 else 0.5
            self.grad.clamp()
        elif kind == "am":
            p0 = self.grad.alphas[idx][0]
            p1 = self.grad.alphas[idx + 1][0]
            self.grad.a_mid[idx] = (pos - p0) / (p1 - p0) if p1 > p0 else 0.5
            self.grad.clamp()
        self._sync_all()

    def _on_strip_release(self, e):
        if not self._drag:
            return
        (kind, idx), cv = self._drag
        self._drag = None
        if e.y > STRIP_H + MARK_H + 6 and kind in ("c", "a"):
            arr = self.grad.colors if kind == "c" else self.grad.alphas
            if 0 < idx < len(arr) - 1:            # 首尾两个删不得
                del arr[idx]
                self.grad.clamp()
                self.sel = (kind, max(0, idx - 1))
                self._sync_all()

    def _on_strip_double(self, e):
        hit = self._hit(e.widget, e.x, e.y)
        if not hit:
            return
        if hit[0] == "c":
            self.sel = hit
            self._sync_all()
            self._pick_color()
        elif hit[0] == "a":                       # PS：双击不透明度标 → 改这个标的透明度
            self.sel = hit
            self._sync_all()
            self.sp_alp.focus_set()
            self.sp_alp.selection_range(0, "end")

    def _set_alpha_of_sel(self, pct):
        """把选中的不透明度标设成 pct（0-100），返回是否生效。"""
        kind, idx = self.sel
        if kind != "a":
            return False
        pct = min(max(float(pct), 0.0), 100.0)
        self.grad.alphas[idx] = (self.grad.alphas[idx][0], int(round(pct * 255 / 100.0)))
        self.grad.clamp()
        self._sync_all()
        return True

    def _on_alpha_entry(self):
        if self.sel[0] != "a":
            arr = self.grad.alphas
            if not arr:
                return
            self.sel = ("a", 0)
        try:
            self._set_alpha_of_sel(float(self.var_alp.get()))
        except Exception:
            self._sync_info()
            return "break"

    def _nudge_alpha(self, d):
        if self.sel[0] == "a":
            cur = self.grad.alphas[self.sel[1]][1] * 100.0 / 255
            self._set_alpha_of_sel(int(round(cur)) + d)

    def _on_strip_right(self, e):
        hit = self._hit(e.widget, e.x, e.y)
        if not hit:
            return
        kind, idx = hit
        if kind == "c" and 0 < idx < len(self.grad.colors) - 1:
            del self.grad.colors[idx]
        elif kind == "a" and 0 < idx < len(self.grad.alphas) - 1:
            del self.grad.alphas[idx]
        else:
            return
        self.grad.clamp()
        self.sel = (kind, max(0, idx - 1))
        self._sync_all()

    def _pick_color(self):
        if self.sel[0] != "c":
            return
        pos, col = self.grad.colors[self.sel[1]]
        rgb, _hexs = colorchooser.askcolor(color=_hex(col), parent=self,
                                           title="渐变色标颜色")
        if not rgb:
            return
        self.grad.colors[self.sel[1]] = (pos, tuple(int(v) for v in rgb))
        self._sync_all()

    def _on_pos_entry(self):
        try:
            pct = float(self.var_pos.get())
        except Exception:
            return
        pct = min(max(pct, 0.0), 100.0)
        kind, idx = self.sel
        if kind == "c":
            if idx in (0, len(self.grad.colors) - 1):
                return
            self.grad.colors[idx] = (pct / 100.0, self.grad.colors[idx][1])
        elif kind == "a":
            if idx in (0, len(self.grad.alphas) - 1):
                return
            self.grad.alphas[idx] = (pct / 100.0, self.grad.alphas[idx][1])
        else:
            return
        self.grad.clamp()
        self._sync_all()

    def _on_smooth(self):
        self.grad.smoothness = int(self.var_smooth.get())
        self.lbl_smooth.configure(text="%d%%" % self.grad.smoothness)
        self._draw_preview()
        self._draw_color()
        self._draw_alpha()

    def _on_noise(self, *_):
        self.grad.noise = bool(self.var_noise.get())
        self.grad.roughness = int(self.var_rough.get())
        self.grad.model = self.var_model.get()
        self.lbl_rough.configure(text="%d%%" % self.grad.roughness)
        self._draw_preview()
        self._draw_color()
        self._draw_alpha()

    def _on_flag(self, key):
        setattr(self.grad, key, {"reverse": self.var_rev, "dither": self.var_dither,
                                 "transparency": self.var_trans}[key].get())
        self._draw_preview()
        self._draw_color()
        self._draw_alpha()

    def _on_pick(self, e):
        i = int(self.plist.canvasy(e.y) // 26)
        if 0 <= i < len(self.presets):
            self.cur_pick = i
            self.grad = self.presets[i].copy().clamp()
            self.var_name.set(self.grad.name)
            self.var_smooth.set(int(self.grad.smoothness))
            self.var_rev.set(self.grad.reverse)
            try:
                self.var_noise.set(bool(getattr(self.grad, "noise", False)))
                self.var_rough.set(int(getattr(self.grad, "roughness", 50)))
                self.var_model.set(getattr(self.grad, "model", "RGB"))
            except Exception:
                pass
            self.var_dither.set(self.grad.dither)
            self.var_trans.set(self.grad.transparency)
            self.sel = ("c", 0)
            self._sync_all()

    def _on_wheel(self, e):
        if getattr(e, "num", None) == 4 or getattr(e, "delta", 0) > 0:
            self.plist.yview_scroll(-1, "units")
        else:
            self.plist.yview_scroll(1, "units")
        return "break"

    def _new_preset(self):
        g = self.grad.copy()
        g.name = "自定渐变 %d" % (len(self.presets) + 1)
        self.presets.append(g)
        self.cur_pick = len(self.presets) - 1
        self._sync_all()
        self.plist.yview_moveto(1.0)

    def _del_preset(self):
        if len(self.presets) <= 1:
            return
        del self.presets[self.cur_pick]
        self.cur_pick = max(0, self.cur_pick - 1)
        self.grad = self.presets[self.cur_pick].copy()
        self.var_name.set(self.grad.name)
        self._sync_all()

    def _load(self):
        path = filedialog.askopenfilename(parent=self, title="载入渐变",
                                          filetypes=[("渐变文件", "*.json *.grd"), ("全部", "*")])
        if not path:
            return
        try:
            if path.lower().endswith(".grd"):
                messagebox.showinfo("载入渐变", "PS 原生 .grd 是二进制格式，这里先支持本程序存出的 .json。",
                                    parent=self)
                return
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            items = data if isinstance(data, list) else [data]
            for d in items:
                self.presets.append(PG.Gradient.from_dict(d))
            self.cur_pick = len(self.presets) - len(items)
            self.grad = self.presets[self.cur_pick].copy()
            self.var_name.set(self.grad.name)
            self._sync_all()
        except Exception as ex:
            messagebox.showerror("载入失败", "%s: %s" % (type(ex).__name__, ex), parent=self)

    def _save(self):
        path = filedialog.asksaveasfilename(parent=self, title="存储渐变",
                                            defaultextension=".json",
                                            initialfile=(self.grad.name or "gradient") + ".json",
                                            filetypes=[("渐变文件", "*.json")])
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as f:
                json.dump([p.to_dict() for p in self.presets], f, ensure_ascii=False, indent=1)
            messagebox.showinfo("存储渐变", "已存 %d 条预设到\n%s" % (len(self.presets), path), parent=self)
        except Exception as ex:
            messagebox.showerror("存储失败", "%s: %s" % (type(ex).__name__, ex), parent=self)

    def _ok(self):
        self.grad.name = self.var_name.get() or self.grad.name
        self.grad.dither = bool(self.var_dither.get())
        self.grad.reverse = bool(self.var_rev.get())
        self.grad.transparency = bool(self.var_trans.get())
        self.grad.smoothness = int(self.var_smooth.get())
        self.result = self.grad.copy().clamp()
        self._bye()

    def _cancel(self):
        self.result = None
        self._bye()

    def _bye(self):
        try:
            self.grab_release()
        except Exception:
            pass
        self.destroy()


def edit_gradient(master, grad, presets=None):
    """弹一个编辑器，确定返回新 Gradient，取消返回 None。"""
    dlg = GradientEditor(master, grad, presets)
    master.wait_window(dlg)
    return dlg.result


# ---------------- 渐变工具的落图入口 ----------------

def paint(tab, p0, p1, grad=None, kind="线性", opacity=1.0, mode="正常"):
    """在活动图层按拖拽方向拉一条渐变；有选区就只填选区。"""
    import numpy as np
    import psdedit as E
    import psdedit_ui as EDU
    import psdlayers_ui as LUI

    grad = grad or getattr(tab.studio, "grad", None)
    if grad is None:
        grad = PG.presets()[0]
    lay = EDU.active_layer(tab)
    if lay is not None and not LUI.guard(tab, lay):
        return False
    EDU.push_undo(tab)
    mask = EDU.canvas_sel_of(tab)
    mask = np.ones((tab.psd.height, tab.psd.width), bool) if mask is None else mask
    img = PG.render(tab.psd.width, tab.psd.height, p0, p1, grad, kind)
    new, _full = PG.fill_layer(tab.psd, lay, mask, img, opacity, mode)
    EDU.after_edit(tab, new, structural=lay is None,
                   note="渐变 %s %d%% %s" % (kind, int(opacity * 100), mode))
    return True

