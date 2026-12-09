"""启动画面：按 Adobe Photoshop 2022 的启动卡样式做的。

白底卡片：左边是 PF 方块标 + 产品名 + 版权/插画署名 + 初始化状态 + 细进度条 +
一列灰色署名，左下角一行 Creative Studio 标志；右半边是一整块插画。
"""

import os
import tkinter as tk

W, H = 980, 560
LEFT_W = 470                      # 右半边留给插画
CARD = "#FFFFFF"
LINE = "#D9D9D9"
INK = "#1F1F1F"
INK2 = "#6B6B6B"
INK3 = "#969696"
TRACK = "#E9E9E9"
ACC = "#1473E6"                   # Adobe 蓝
LOGO_BG = "#001E36"
LOGO_FG = "#31A8FF"
ART = "psdsplash_art.png"
ART_H = 560


def _round(cv, x0, y0, x1, y1, r, **kw):
    r = max(1, min(r, (x1 - x0) / 2.0, (y1 - y0) / 2.0))
    pts = [x0 + r, y0, x1 - r, y0, x1, y0, x1, y0 + r, x1, y1 - r,
           x1, y1, x1 - r, y1, x0 + r, y1, x0, y1, x0, y1 - r,
           x0, y0 + r, x0, y0]
    return cv.create_polygon(pts, smooth=True, **kw)


class Splash(tk.Toplevel):
    def __init__(self, master, sub="2022 · 兼容模式"):
        super().__init__(master)
        self.master = master
        self.overrideredirect(True)
        try:
            self.attributes("-topmost", True)
        except Exception:
            pass
        sw, sh = master.winfo_screenwidth(), master.winfo_screenheight()
        self.geometry("%dx%d+%d+%d" % (W, H, (sw - W) // 2, (sh - H) // 2))
        self.configure(bg=CARD)
        self.cv = tk.Canvas(self, width=W, height=H, bd=0, highlightthickness=0, bg=CARD)
        self.cv.pack(fill="both", expand=True)
        self._art = self._load_art()
        self._draw(sub)
        self._p = 0.0
        self._closed = False
        self._alpha = 0.0
        try:
            self.attributes("-alpha", 0.0)
        except Exception:
            pass
        self._fade_in()

    def _load_art(self):
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), ART)
        try:
            return tk.PhotoImage(file=path)
        except Exception:
            return None

    def _draw(self, sub):
        cv = self.cv
        cv.create_rectangle(0, 0, W - 1, H - 1, outline=LINE, width=1)
        if self._art is not None:
            cv.create_image(LEFT_W, 0, anchor="nw", image=self._art)
        else:                                   # 没插画就铺一块渐变顶着
            for i in range(ART_H):
                t = i / float(ART_H - 1)
                c = "#%02x%02x%02x" % (int(20 + 90 * t), int(40 + 80 * t), int(90 + 120 * t))
                cv.create_line(LEFT_W, i, W, i, fill=c)
        cv.create_line(LEFT_W, 0, LEFT_W, H, fill="#EFEFEF")

        px = 44
        _round(cv, px, 44, px + 46, 90, 8, fill=LOGO_BG, outline="")
        cv.create_text(px + 23, 67, text="PF", fill=LOGO_FG,
                       font=("Segoe UI", 19, "bold"))
        cv.create_text(px + 60, 54, text="PhotoForge", anchor="w", fill=INK,
                       font=("Microsoft YaHei UI", 16, "bold"))
        cv.create_text(px + 61, 82, text=sub, anchor="w", fill="#8A8A8A",
                       font=("Microsoft YaHei UI", 8))
        cv.create_text(px, 132, text="© 2026 PhotoForge. 保留所有权利。", anchor="w",
                       fill=INK2, font=("Microsoft YaHei UI", 8))
        cv.create_text(px, 150, text="启动插画：PhotoForge 生成艺术", anchor="w",
                       fill="#8C8C8C", font=("Microsoft YaHei UI", 8))
        self._txt = cv.create_text(px, 182, text="正在初始化扩展…", anchor="w",
                                   fill="#333333", font=("Microsoft YaHei UI", 9))
        self._bx0, self._bx1, self._by = px, px + 286, 200
        cv.create_rectangle(self._bx0, self._by, self._bx1, self._by + 3, fill=TRACK, outline="")
        self._fill = cv.create_rectangle(self._bx0, self._by, self._bx0 + 2, self._by + 3,
                                         fill=ACC, outline="")
        self._pct = cv.create_text(self._bx1, 186, text="0%", anchor="e",
                                   fill="#8A8A8A", font=("Microsoft YaHei UI", 8))
        credits = ("界面与工作区  ·  功能区与选项卡  ·  面板停靠与浮窗\n"
                   "画笔引擎  ·  ABR 笔尖解析  ·  仿制图章  ·  钢笔与路径\n"
                   "图层与蒙版  ·  选区与变换  ·  色彩管理  ·  暂存与自动保存\n"
                   "PSD 解析  ·  PSD 写入  ·  导出与批处理  ·  快捷键体系\n"
                   "图标与皮肤  ·  资源管理  ·  增效工具接口  ·  兼容模式检测")
        cv.create_text(px, 236, text=credits, anchor="nw", fill=INK3,
                       font=("Microsoft YaHei UI", 7), width=386)
        cy = H - 58
        _round(cv, px, cy, px + 16, cy + 16, 4, fill="#2B2B2B", outline="")
        cv.create_text(px + 8, cy + 8, text="P", fill="#31A8FF",
                       font=("Segoe UI", 8, "bold"))
        cv.create_text(px + 24, cy + 8, text="PhotoForge Creative Studio", anchor="w",
                       fill="#1F1F1F", font=("Microsoft YaHei UI", 8, "bold"))
        cv.create_text(W - 18, H - 22, text="23.0", anchor="e",
                       fill="#A0A0A0", font=("Segoe UI", 8))

    def set_progress(self, p, text=None):
        if self._closed:
            return
        p = max(0.0, min(1.0, float(p)))
        self._p = p
        try:
            x1 = self._bx0 + max(2.0, (self._bx1 - self._bx0) * p)
            self.cv.coords(self._fill, self._bx0, self._by, x1, self._by + 3)
            self.cv.itemconfigure(self._pct, text="%d%%" % int(round(p * 100)))
            if text:
                self.cv.itemconfigure(self._txt, text=text)
        except Exception:
            pass

    # ---------- 显隐动画
    def _fade_in(self, a=0.0):
        if self._closed:
            return
        a = min(1.0, a + 0.08)
        self._set_alpha(a)
        if a < 1.0:
            self.after(16, lambda: self._fade_in(a))

    def _fade_out(self, a, done):
        if self._closed:
            return
        a = max(0.0, a - 0.07)
        self._set_alpha(a)
        if a <= 0.0:
            self.close()
            try:
                done()
            except Exception:
                pass
        else:
            self.after(16, lambda: self._fade_out(a, done))

    def _set_alpha(self, a):
        self._alpha = a
        try:
            self.attributes("-alpha", a)
        except Exception:
            pass

    def finish(self, on_done, hold_ms=1200):
        if self._closed:
            return
        self._p0 = self._p

        def step(t=0.0):
            if self._closed:
                return
            t = min(1.0, t)
            e = 1 - (1 - t) * (1 - t)
            p = self._p0 + (1.0 - self._p0) * e
            self.set_progress(p, "正在初始化扩展…" if p < 0.85 else "准备就绪")
            if t < 1.0:
                self.after(24, lambda: step(t + 0.030))
            else:
                self.set_progress(1.0, "准备就绪")
                self.after(hold_ms, lambda: self._fade_out(self._alpha, on_done))

        step(0.0)

    def close(self):
        if self._closed:
            return
        self._closed = True
        try:
            self.destroy()
        except Exception:
            pass
