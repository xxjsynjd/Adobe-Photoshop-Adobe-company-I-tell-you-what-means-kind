#!/usr/bin/env python3
"""psdimage_ui —— 「图像」菜单的界面层（结构对齐 Photoshop 2022）

菜单一项不漏：
模式 ▶ 位图/灰度/双色调/索引颜色/RGB/CMYK/Lab/多通道 · 8/16/32 位 · 颜色表
调整 ▶ 亮度对比度/色阶/曲线/曝光度/自然饱和度/色相饱和度/色彩平衡/黑白/
        照片滤镜/通道混合器/颜色查找/反相/色调分离/阈值/渐变映射/可选颜色/阴影高光
自动色调 / 自动对比度 / 自动颜色
图像大小 / 画布大小 / 图像旋转 ▶ / 裁剪 / 裁切 / 显示全部 / 复制 / 应用图像 /
计算 / 变量 ▶ / 应用数据组
"""
import os
import tkinter as tk
from tkinter import ttk, colorchooser, filedialog, messagebox, simpledialog

import numpy as np
from PIL import Image

import psdedit as E
import psdedit_ui as EDU
import psdimage as PI
import psdmode as PM

ADJ_ITEMS = [
    ("亮度/对比度…", "brightness_contrast"),
    ("色阶…", "levels"),
    ("曲线…", "curves"),
    ("曝光度…", "exposure"),
    ("自然饱和度…", "vibrance"),
    ("色相/饱和度…", "hue_saturation"),
    ("色彩平衡…", "color_balance"),
    ("黑白…", "black_white"),
    ("照片滤镜…", "photo_filter"),
    ("通道混合器…", "channel_mixer"),
    ("颜色查找…", "color_lookup"),
    ("反相", "invert"),
    ("色调分离…", "posterize"),
    ("阈值…", "threshold"),
    ("渐变映射…", "gradient_map"),
    ("可选颜色…", "selective_color"),
    ("阴影/高光…", "shadows_highlights"),
]

MODES = ["位图", "灰度", "双色调", "索引颜色", "RGB 颜色", "CMYK 颜色",
         "Lab 颜色", "多通道"]


# ======================================================================
# 小工具
# ======================================================================

def polish(dlg):
    """Esc 关闭、只留一个、Xvfb 下摆到主窗口右下角错开。"""
    try:
        host = dlg.master
        prev = getattr(host, "_image_dlg", None)
        if prev is not None and prev is not dlg:
            try:
                prev.destroy()
            except Exception:
                pass
        host._image_dlg = dlg
        host._edit_dlg = dlg          # 借用编辑模块的互斥：快捷键让位给对话框输入
        dlg.bind("<Escape>", lambda e: dlg.destroy())
        dlg.update_idletasks()
        dw = max(dlg.winfo_reqwidth(), 220)
        dh = max(dlg.winfo_reqheight(), 90)
        px = host.winfo_rootx() + 120
        py = host.winfo_rooty() + 90
        # 无边框窗口只给 "+x+y" 时 X11 常常不认（会落到 0,0），连尺寸一起给才生效
        dlg.geometry("%dx%d+%d+%d" % (dw, dh, max(px, 0), max(py, 0)))
        dlg.focus_force()
        try:                        # 普通窗口交给 WM 排层：transient 就能稳稳浮在主窗上
            dlg.transient(host)
            dlg.lift()
            dlg.focus_force()
        except Exception:
            pass
    except Exception:
        pass


def ask_yes_no(title="确认", message="", parent=None):
    """自绘确认框：按钮写中文「是/否」（Tk 自带 messagebox 在 Linux 下是 Yes/No）。"""
    root = parent or tk._default_root
    if root is None:
        return False
    dlg = tk.Toplevel(root)
    dlg.title(title)
    dlg.resizable(False, False)
    try:
        dlg.transient(root)
    except Exception:
        pass
    ans = {"v": False}
    dlg.configure(bg="#FFFFFF")
    body = tk.Frame(dlg, bg="#FFFFFF", padx=20, pady=18)
    body.pack(fill="both", expand=True)
    tk.Label(body, text=message, bg="#FFFFFF", fg="#1F1F1F", font=("", 12),
             wraplength=430, justify="left", anchor="w").pack(anchor="w", fill="x")
    row = tk.Frame(body, bg="#FFFFFF")
    row.pack(fill="x", pady=(16, 0))

    def done(v):
        ans["v"] = v
        try:
            dlg.grab_release()
        except Exception:
            pass
        dlg.destroy()

    ttk.Button(row, text="否", width=8, command=lambda: done(False)).pack(side="right", padx=4)
    ttk.Button(row, text="是", width=8, command=lambda: done(True)).pack(side="right")
    dlg.bind("<Escape>", lambda e: done(False))
    dlg.bind("<Return>", lambda e: done(True))
    dlg.update_idletasks()
    dw = max(dlg.winfo_reqwidth(), 380)
    dh = max(dlg.winfo_reqheight(), 120)
    px = root.winfo_rootx() + max(0, (root.winfo_width() - dw) // 2)
    py = root.winfo_rooty() + max(0, (root.winfo_height() - dh) // 3)
    dlg.geometry("%dx%d+%d+%d" % (dw, dh, px, py))
    try:
        dlg.transient(root)
        dlg.lift()
        dlg.focus_force()
    except Exception:
        pass
    try:
        dlg.grab_set()
    except Exception:
        pass
    try:
        root.wait_window(dlg)
    except Exception:
        pass
    return bool(ans["v"])


def ask_buttons(title="提示", message="", buttons=(("确定", "ok"),), parent=None):
    """通用自绘消息框：任意按钮组合，返回值取所选按钮的 value。

    Tk 自带的 messagebox 走 Tcl 的 tk_messageBox，窗口由 Tcl 自己建；主窗是
    override-redirect 的，它会被压成看不见还攥着 grab —— 关闭文档时那个
    「有未保存的修改，保存吗？」就是这么“没弹出来”的。这里全部换成自绘。"""
    root = parent or tk._default_root
    if root is None:
        return buttons[0][1] if buttons else None
    dlg = tk.Toplevel(root)
    dlg.title(title)
    dlg.resizable(False, False)
    ans = {"v": None}
    dlg.configure(bg="#FFFFFF")
    body = tk.Frame(dlg, bg="#FFFFFF", padx=20, pady=18)
    body.pack(fill="both", expand=True)
    tk.Label(body, text=message, bg="#FFFFFF", fg="#1F1F1F", font=("", 12),
             wraplength=480, justify="left", anchor="w").pack(anchor="w", fill="x")

    def done(v):
        ans["v"] = v
        try:
            dlg.grab_release()
        except Exception:
            pass
        dlg.destroy()

    row = tk.Frame(body, bg="#FFFFFF")
    row.pack(fill="x", pady=(16, 0))
    for text, val in reversed(buttons):
        ttk.Button(row, text=text, width=8,
                   command=lambda v=val: done(v)).pack(side="right", padx=4)
    dlg.bind("<Escape>", lambda e: done(None))
    # 尺寸按内容收缩（req 是含按钮行的真实需求），放在主窗中上部，别用 polish 的 +120/+90 偏移
    dlg.update_idletasks()
    dw = max(dlg.winfo_reqwidth(), 360)
    dh = max(dlg.winfo_reqheight(), 110)
    px = root.winfo_rootx() + max(0, (root.winfo_width() - dw) // 2)
    py = root.winfo_rooty() + max(0, (root.winfo_height() - dh) // 3)
    dlg.geometry("%dx%d+%d+%d" % (dw, dh, px, py))
    try:
        dlg.transient(root)
        dlg.lift()
        dlg.focus_force()
    except Exception:
        pass
    try:
        dlg.grab_set()
    except Exception:
        pass
    try:
        root.wait_window(dlg)
    except Exception:
        pass
    return ans["v"]


def _msgbox(kind, buttons):
    def f(title=None, message=None, **kw):
        ask_buttons(title or kind, message or "", buttons, kw.get("parent"))
        return buttons[0][1]
    return f


def _askyesno_patch(title=None, message=None, **kw):
    return bool(ask_buttons(title or "确认", message or "",
                            (("是", True), ("否", False)),
                            kw.get("parent") or tk._default_root))


def _askyesnocancel_patch(title=None, message=None, **kw):
    """三个值：是 → True，否 → False，取消 / Esc / 关窗 → None。"""
    return ask_buttons(title or "确认", message or "",
                       (("是", True), ("否", False), ("取消", None)),
                       kw.get("parent") or tk._default_root)


def _askokcancel_patch(title=None, message=None, **kw):
    return bool(ask_buttons(title or "确认", message or "",
                            (("确定", True), ("取消", False)),
                            kw.get("parent") or tk._default_root))


def _askquestion_patch(title=None, message=None, **kw):
    v = ask_buttons(title or "确认", message or "",
                    (("是", "yes"), ("否", "no")),
                    kw.get("parent") or tk._default_root)
    return "yes" if v == "yes" else "no"


messagebox.askyesno = _askyesno_patch
messagebox.askyesnocancel = _askyesnocancel_patch
messagebox.askokcancel = _askokcancel_patch
messagebox.askquestion = _askquestion_patch
messagebox.showerror = _msgbox("错误", (("确定", "ok"),))
messagebox.showinfo = _msgbox("提示", (("确定", "ok"),))
messagebox.showwarning = _msgbox("警告", (("确定", "ok"),))


# ---------- simpledialog 也换成自绘 ----------
# tkinter.simpledialog 同样走 Tcl 的 tk_getInteger / tk_dialog，窗口由 Tcl 自己建：
# 关掉之后主窗那一片区域等不到重绘，看着就是整块白。这里换成 Tk 自己搭的小输入框。
def ask_value(kind="int", title="输入", prompt="", initial=None,
              minvalue=None, maxvalue=None, parent=None):
    root = parent or tk._default_root
    if root is None:
        return None
    dlg = tk.Toplevel(root)
    dlg.title(title)
    dlg.resizable(False, False)
    dlg.configure(bg="#FFFFFF")
    ans = {"v": None}

    body = tk.Frame(dlg, bg="#FFFFFF", padx=20, pady=18)
    body.pack(fill="both", expand=True)
    tk.Label(body, text=prompt or title, bg="#FFFFFF", fg="#1F1F1F", font=("", 12),
             anchor="w", justify="left").pack(anchor="w", fill="x")
    sv = tk.StringVar(value="" if initial is None else str(initial))
    ent = tk.Entry(body, textvariable=sv, width=18, font=("", 12),
                   relief="solid", bd=1)
    ent.pack(anchor="w", pady=(10, 0), ipady=3)
    ent.focus_set()
    try:
        ent.selection_range(0, "end")
    except Exception:
        pass

    def done(ok):
        if not ok:
            dlg.destroy()
            return
        raw = sv.get().strip()
        if kind == "int":
            try:
                v = int(float(raw))
            except Exception:
                ask_buttons("输入无效", f"「{raw}」不是整数", (("确定", "ok"),), root)
                return
            if minvalue is not None and v < minvalue:
                v = int(minvalue)
            if maxvalue is not None and v > maxvalue:
                v = int(maxvalue)
        else:
            v = raw
        ans["v"] = v
        dlg.destroy()

    row = tk.Frame(body, bg="#FFFFFF")
    row.pack(fill="x", pady=(14, 0))
    ttk.Button(row, text="取消", width=8, command=lambda: done(False)).pack(side="right", padx=4)
    ttk.Button(row, text="确定", width=8, command=lambda: done(True)).pack(side="right")
    ent.bind("<Return>", lambda e: done(True))
    dlg.bind("<Escape>", lambda e: done(False))
    dlg.update_idletasks()
    dw = max(dlg.winfo_reqwidth(), 300)
    dh = max(dlg.winfo_reqheight(), 120)
    px = root.winfo_rootx() + max(0, (root.winfo_width() - dw) // 2)
    py = root.winfo_rooty() + max(0, (root.winfo_height() - dh) // 3)
    dlg.geometry("%dx%d+%d+%d" % (dw, dh, px, py))
    try:
        dlg.transient(root)
        dlg.lift()
        dlg.focus_force()
        dlg.grab_set()
    except Exception:
        pass
    try:
        root.wait_window(dlg)
    except Exception:
        pass
    try:                       # 对话框收起后主窗要重画一遍，否则会留下白块
        root.update_idletasks()
        root.update()
    except Exception:
        pass
    return ans["v"]


def _askinteger_patch(title=None, prompt=None, **kw):
    return ask_value("int", title or "输入", prompt or "", kw.get("initialvalue"),
                     kw.get("minvalue"), kw.get("maxvalue"), kw.get("parent"))


def _askstring_patch(title=None, prompt=None, **kw):
    return ask_value("str", title or "输入", prompt or "", kw.get("initialvalue"),
                     None, None, kw.get("parent"))


simpledialog.askinteger = _askinteger_patch
simpledialog.askstring = _askstring_patch


def _askfloat_patch(title=None, prompt=None, **kw):
    return ask_value("str", title or "输入", prompt or "", kw.get("initialvalue"),
                     None, None, kw.get("parent"))


simpledialog.askfloat = _askfloat_patch


# ---------- Tcl 自建的原生对话框（颜色 / 文件）：关掉后强制整窗重绘 ----------
# tk_chooseColor / tk_getOpenFile 这类窗口由 Tcl 自己建、自己抓 grab，收起时不会给
# 主窗补一次 Expose。termux-x11 没有 backing store，那片区域就永久留白。
# 这里在它们返回后做一次 withdraw→deiconify：等同于让 X 全窗重发 Expose。
def force_repaint(root=None):
    root = root or tk._default_root
    if root is None:
        return
    try:
        root.update_idletasks()
        root.update()
    except Exception:
        pass
    try:
        root.withdraw()
        root.after(80, lambda: (root.deiconify(), root.lift(), root.focus_force()))
    except Exception:
        pass


_c_askcolor = colorchooser.askcolor


def _askcolor_patch(*a, **kw):
    try:
        return _c_askcolor(*a, **kw)
    finally:
        force_repaint()


colorchooser.askcolor = _askcolor_patch

for _fn in ("askopenfilename", "askopenfilenames", "asksaveasfilename", "askdirectory"):
    _orig = getattr(filedialog, _fn)

    def _wrap(orig=_orig):
        def f(*a, **kw):
            try:
                return orig(*a, **kw)
            finally:
                force_repaint()
        return f

    setattr(filedialog, _fn, _wrap())


def with_tab(studio, fn, *a, **kw):
    tab = studio.current()
    if tab is None:
        studio.status("没有打开的文档")
        return None
    return fn(tab, *a, **kw)


def bus(tab, text):
    tab.studio.status(text)


# ======================================================================
# 预览（只改内存里的显示图，不动 psd、不写 undo）
# ======================================================================

class Preview:
    def __init__(self, tab):
        self.tab = tab
        self.img = tab.img
        self.arr = tab.arr
        self.current = tab.current

    def show(self, pil):
        tab = self.tab
        if not tab.winfo_exists():
            return
        tab.img = pil
        tab.arr = np.array(pil)
        tab.render()

    def restore(self):
        tab = self.tab
        if not tab.winfo_exists():
            return
        tab.img = self.img
        tab.arr = self.arr
        tab.current = self.current
        tab.render()


# ======================================================================
# 把调整落到图层
# ======================================================================

def layer_mask(tab, size, left, top):
    w, h = size
    m = np.zeros((h, w), bool)
    if tab.sel is None:
        m[:] = True
        return m
    x0, y0, x1, y1 = [int(round(v)) for v in tab.sel]
    x0, x1 = sorted((x0, x1))
    y0, y1 = sorted((y0, y1))
    lx0, lx1 = max(0, x0 - left), min(w, x1 - left)
    ly0, ly1 = max(0, y0 - top), min(h, y1 - top)
    if lx1 > lx0 and ly1 > ly0:
        m[ly0:ly1, lx0:lx1] = True
    return m


def blend_back(arr, out_rgb, mask):
    out = arr.copy()
    a = mask[..., None]
    out[..., :3] = np.where(a, out_rgb, arr[..., :3]).astype(np.uint8)
    return out


def target_layer(tab):
    lay = EDU.active_layer(tab)
    if lay is None:
        bus(tab, "先在左侧图层面板里选中一个像素图层")
    return lay


BLEND_ZH = {
    "NORMAL": "正常", "MULTIPLY": "正片叠底", "SCREEN": "滤色", "OVERLAY": "叠加",
    "SOFT_LIGHT": "柔光", "HARD_LIGHT": "强光", "DIFFERENCE": "差值",
    "DARKEN": "变暗", "LIGHTEN": "变亮", "PASS_THROUGH": "正常",
}


def _blend_name(lay):
    try:
        return BLEND_ZH.get(lay.blend_mode.name, "正常")
    except Exception:
        return "正常"


def other_layers_bg(tab, lay):
    """把目标层临时隐藏后合成其余图层，作为预览底图（算一次就缓存）。"""
    psd = tab.psd
    try:
        vis = lay.visible
    except Exception:
        return None
    try:
        lay.visible = False
        img = psd.composite(force=True)
        return img.convert("RGBA") if img is not None else None
    except Exception:
        return None
    finally:
        try:
            lay.visible = vis
        except Exception:
            pass
        try:
            psd._composite = None   # 清掉"缺一层"的合成缓存，免得别处拿到过时图
        except Exception:
            pass


def paste_into(bg, lay_pil, left, top, opacity=100.0, mode="正常"):
    """把一层按不透明度与混合模式压到底图上（PS 预览用）。"""
    W, H = bg.size
    lw, lh = lay_pil.size
    x0, y0 = int(left), int(top)
    sx0, sy0 = max(0, -x0), max(0, -y0)
    dx0, dy0 = max(0, x0), max(0, y0)
    w = min(lw - sx0, W - dx0)
    h = min(lh - sy0, H - dy0)
    if w <= 0 or h <= 0:
        return bg
    src = np.array(lay_pil.crop((sx0, sy0, sx0 + w, sy0 + h))).astype(np.float32)
    dst = np.array(bg.crop((dx0, dy0, dx0 + w, dy0 + h))).astype(np.float32)
    a = (src[..., 3:4] / 255.0) * (max(0.0, min(float(opacity), 100.0)) / 100.0)
    mixed = PI.blend(dst[..., :3].astype(np.uint8), src[..., :3].astype(np.uint8), mode)
    out_rgb = dst[..., :3] * (1 - a) + mixed.astype(np.float32) * a
    out_a = dst[..., 3:4] + a * 255.0 * (1 - dst[..., 3:4] / 255.0)
    out = np.dstack([out_rgb, out_a]).clip(0, 255).astype(np.uint8)
    bg.paste(Image.fromarray(out, "RGBA"), (dx0, dy0))
    return bg


def make_previewer(tab, lay):
    """返回 (预览函数, 提交函数)；预览按"其余图层合成 + 本层叠加"出整幅画面。"""
    im, left, top = PI.layer_pixels(lay)
    if im is None:
        raise ValueError("这个图层没有可调整的像素")
    base = np.array(im)
    mask = layer_mask(tab, (im.width, im.height), left, top)
    pv = Preview(tab)
    bg = other_layers_bg(tab, lay)
    try:
        op = float(lay.opacity)
    except Exception:
        op = 100.0
    bmode = _blend_name(lay)

    def render_out(out_rgb):
        out = blend_back(base, out_rgb, mask)
        pil = Image.fromarray(out, "RGBA")
        if bg is not None:
            pv.show(paste_into(bg.copy(), pil, left, top, op, bmode))
        else:
            pv.show(pil)
        return pil

    def commit(out_rgb):
        out = blend_back(base, out_rgb, mask)
        pil = Image.fromarray(out, "RGBA")
        EDU.push_undo(tab)
        new_lay = E.replace_layer(tab.psd, lay, pil, left, top)
        EDU.after_edit(tab, new_lay, note="")
        return new_lay

    return base[..., :3], mask, render_out, commit, pv


# ======================================================================
# 通用参数对话框
# ======================================================================

def _fmt(v):
    try:
        f = float(v)
        if abs(f - round(f)) < 1e-9:
            return int(round(f))
        return round(f, 2)
    except Exception:
        return v


class ParamDialog(tk.Toplevel):
    """按字段表自动搭出来的调整对话框，改一项就实时预览。"""

    def __init__(self, tab, title, fields, fn, note="", color1=None, layer=None):
        super().__init__(tab)
        self.title(title)
        self.tab = tab
        self.resizable(False, False)
        self.fn = fn
        self.vars = {}
        self.result = False
        self._pending = None
        try:
            self.base_rgb, self.mask, self._render, self._commit, self._pv = make_previewer(tab, layer or target_layer(tab))
        except Exception as e:
            self.destroy()
            messagebox.showerror("无法调整", f"{type(e).__name__}: {e}")
            return
        self._build(fields, note)
        polish(self)
        self.after(30, self.preview)

    # -- UI
    def _build(self, fields, note):
        body = ttk.Frame(self, padding=10)
        body.pack(fill="both", expand=True)
        self.lbl_note = ttk.Label(body, text=note, foreground="#666") if note else None
        if note:
            self.lbl_note.grid(row=0, column=0, columnspan=3, sticky="w", pady=(0, 6))
        r = 1
        for f in fields:
            kind = f.get("kind", "slider")
            key = f.get("key")
            if kind == "sep":
                ttk.Separator(body).grid(row=r, column=0, columnspan=3, sticky="ew", pady=5)
                ttk.Label(body, text=f["label"], foreground="#444").grid(
                    row=r, column=0, columnspan=3, sticky="w")
                r += 1
                continue
            if kind == "label":
                ttk.Label(body, text=f["label"], foreground="#666").grid(
                    row=r, column=0, columnspan=3, sticky="w", pady=2)
                r += 1
                continue
            ttk.Label(body, text=f["label"], width=10, anchor="w").grid(row=r, column=0, sticky="w")
            if kind == "slider":
                var = tk.DoubleVar(value=float(f.get("default", 0)))
                self.vars[key] = var
                lo, hi = float(f.get("lo", 0)), float(f.get("hi", 100))
                res = float(f.get("step", 1))
                sc = tk.Scale(body, variable=var, from_=lo, to=hi, resolution=res,
                              orient="horizontal", length=230, showvalue=False)
                sc.grid(row=r, column=1, sticky="ew")
                # tk 在 X11 下点槽只走一步，这里让点击/拖动直接跳到指针位置（和 PS 一致）
                sc.bind("<Button-1>", lambda e, s=sc, v=var, a=lo, b=hi, rr=res:
                        self.jump(e, s, v, a, b, rr))
                sc.bind("<B1-Motion>", lambda e, s=sc, v=var, a=lo, b=hi, rr=res:
                        self.jump(e, s, v, a, b, rr))
                val = ttk.Label(body, text=str(_fmt(var.get())), width=6)
                val.grid(row=r, column=2, sticky="w")
                var.trace_add("write", lambda *_a, v=var, l=val, f=f: (
                    l.configure(text=str(_fmt(v.get())) + str(f.get("unit", ""))), self.schedule()))
            elif kind == "combo":
                var = tk.StringVar(value=f.get("default", ""))
                self.vars[key] = var
                cb = ttk.Combobox(body, textvariable=var, values=f.get("values", []),
                                  state="readonly", width=16)
                cb.grid(row=r, column=1, columnspan=2, sticky="w")
                var.trace_add("write", lambda *_a: self.schedule())
            elif kind == "check":
                var = tk.BooleanVar(value=bool(f.get("default", False)))
                self.vars[key] = var
                ttk.Checkbutton(body, variable=var).grid(row=r, column=1, sticky="w")
                var.trace_add("write", lambda *_a: self.schedule())
            elif kind == "color":
                var = tk.StringVar(value=f.get("default", "#000000"))
                self.vars[key] = var
                btn = tk.Button(body, width=8, bg=var.get(), relief="ridge")
                btn.configure(command=lambda v=var, b=btn: self.pick_color(v, b))
                btn.grid(row=r, column=1, sticky="w")
                ttk.Label(body, text="点击选择").grid(row=r, column=2, sticky="w")
            elif kind == "file":
                var = tk.StringVar(value=f.get("default", ""))
                self.vars[key] = var
                ttk.Entry(body, textvariable=var, width=24).grid(row=r, column=1, sticky="w")
                ttk.Button(body, text="浏览…", width=6,
                           command=lambda v=var: self.pick_file(v)).grid(row=r, column=2, sticky="w")
                var.trace_add("write", lambda *_a: self.schedule())
            r += 1

        btns = ttk.Frame(body)
        btns.grid(row=r, column=0, columnspan=3, sticky="e", pady=(10, 0))
        ttk.Button(btns, text="取消", command=self.cancel).pack(side="right", padx=4)
        ttk.Button(btns, text="确定", command=self.ok).pack(side="right")
        self.bind("<Return>", lambda e: self.ok())

    def jump(self, event, scale, var, lo, hi, res):
        """点击/拖动槽 → 直接定位到指针处的值（X11 下 tk.Scale 默认只单步移动）。"""
        w = max(scale.winfo_width(), 40)
        x0, x1 = 10, w - 10
        frac = (event.x - x0) / float(max(x1 - x0, 1))
        frac = max(0.0, min(frac, 1.0))
        v = lo + frac * (hi - lo)
        if res > 0:
            v = round(v / res) * res
        var.set(max(lo, min(v, hi)))
        return "break"

    def pick_color(self, var, btn):
        rgb, hexv = colorchooser.askcolor(color=var.get(), parent=self)
        if hexv:
            var.set(hexv.upper())
            btn.configure(bg=hexv.upper())
            self.schedule()

    def pick_file(self, var):
        path = filedialog.askopenfilename(parent=self,
                                          filetypes=[("3D LUT", "*.cube"), ("全部", "*")])
        if path:
            var.set(path)

    # -- 参数
    def params(self):
        out = {}
        for k, v in self.vars.items():
            try:
                out[k] = v.get()
            except Exception:
                pass
        return out

    def schedule(self):
        if self._pending:
            try:
                self.after_cancel(self._pending)
            except Exception:
                pass
        self._pending = self.after(160, self.preview)

    def preview(self):
        self._pending = None
        try:
            p = self.params()
            out = self.fn(self.base_rgb, **p)
            self._render(out)
            self._preview_ok = True
        except Exception as e:
            self._preview_ok = False
            if hasattr(self, "lbl_note") and self.lbl_note:
                try:
                    self.lbl_note.configure(text=f"预览失败：{type(e).__name__}: {e}")
                except Exception:
                    pass

    def ok(self):
        try:
            p = self.params()
            out = self.fn(self.base_rgb, **p)
            self._commit(out)
            self.result = True
        except Exception as e:
            messagebox.showerror("应用失败", f"{type(e).__name__}: {e}", parent=self)
            return
        self._close()

    def cancel(self):
        try:
            self._pv.restore()
        except Exception:
            pass
        self._close()

    def _close(self):
        try:
            if self.master.winfo_exists():
                self.master._image_dlg = None
                self.master._edit_dlg = None
        except Exception:
            pass
        self.destroy()


# ======================================================================
# 曲线（可拖控制点）
# ======================================================================

class CurveDialog(tk.Toplevel):
    """256×256 曲线编辑：点空白加点、拖点移动、双击删点（至少保留首尾）。"""

    SIZE = 280

    PRESETS = {
        "线性": [(0, 0), (64, 64), (128, 128), (192, 192), (255, 255)],
        "S 曲线": [(0, 0), (64, 44), (128, 128), (192, 212), (255, 255)],
        "强对比": [(0, 0), (48, 20), (128, 128), (207, 235), (255, 255)],
        "提亮中间调": [(0, 0), (64, 96), (128, 152), (192, 206), (255, 255)],
        "反相": [(0, 255), (128, 128), (255, 0)],
    }

    def __init__(self, tab, channel="RGB"):
        super().__init__(tab)
        self.title("曲线")
        self.tab = tab
        self.resizable(False, False)
        self.channel = channel
        self.result = False
        self.points = [(0.0, 0.0), (64.0, 64.0), (128.0, 128.0), (192.0, 192.0), (255.0, 255.0)]
        self.drag = None
        self.base_rgb, self.mask, self._render, self._commit, self._pv = make_previewer(tab, target_layer(tab))
        self._build()
        polish(self)
        self.after(30, self.preview)

    def _build(self):
        body = ttk.Frame(self, padding=8)
        body.pack(fill="both", expand=True)
        top = ttk.Frame(body)
        top.pack(fill="x")
        ttk.Label(top, text="通道").pack(side="left")
        self.cb_ch = ttk.Combobox(top, values=["RGB", "红", "绿", "蓝"], state="readonly", width=6)
        self.cb_ch.set(self.channel)
        self.cb_ch.pack(side="left", padx=6)
        self.cb_ch.bind("<<ComboboxSelected>>", lambda e: (self.set_channel(), self.preview()))
        ttk.Label(top, text="预设").pack(side="left", padx=(10, 0))
        self.cb_pr = ttk.Combobox(top, values=list(self.PRESETS), state="readonly", width=10)
        self.cb_pr.set("线性")
        self.cb_pr.pack(side="left", padx=6)
        self.cb_pr.bind("<<ComboboxSelected>>", self.apply_preset)
        ttk.Label(body, text="点空白加点 · 拖点改线 · 双击删点", foreground="#666").pack(anchor="w")

        self.cv = tk.Canvas(body, width=self.SIZE, height=self.SIZE, bg="#f4f4f4",
                            highlightthickness=1, highlightbackground="#999")
        self.cv.pack(pady=8)
        self.cv.bind("<Button-1>", self.on_press)
        self.cv.bind("<B1-Motion>", self.on_move)
        self.cv.bind("<ButtonRelease-1>", self.on_release)
        self.cv.bind("<Double-Button-1>", self.on_double)

        btns = ttk.Frame(body)
        btns.pack(fill="x")
        ttk.Button(btns, text="取消", command=self.cancel).pack(side="right", padx=4)
        ttk.Button(btns, text="确定", command=self.ok).pack(side="right")
        self.lbl = ttk.Label(btns, text="", foreground="#666")
        self.lbl.pack(side="left")
        self.draw()

    def set_channel(self):
        self.channel = self.cb_ch.get()
        self.draw()

    def apply_preset(self, _e=None):
        pts = self.PRESETS.get(self.cb_pr.get())
        if not pts:
            return
        self.points = [(float(x), float(y)) for x, y in pts]
        self.drag = None
        self.draw()
        self.preview()

    # -- 画布坐标 <-> 值
    def _to_cv(self, x, y):
        return (x / 255.0 * self.SIZE, self.SIZE - y / 255.0 * self.SIZE)

    def _to_val(self, cx, cy):
        return (min(max(cx / self.SIZE * 255.0, 0), 255),
                min(max((self.SIZE - cy) / self.SIZE * 255.0, 0), 255))

    def draw(self):
        cv = self.cv
        cv.delete("all")
        for i in range(0, self.SIZE, 32):
            cv.create_line(i, 0, i, self.SIZE, fill="#dcdcdc")
            cv.create_line(0, i, self.SIZE, i, fill="#dcdcdc")
        cv.create_line(0, self.SIZE, self.SIZE, 0, fill="#c0c0c0", dash=(2, 3))
        lut = PI._pchip_lut(self.points)
        coords = []
        for i in range(256):
            cx, cy = self._to_cv(i, float(lut[i]))
            coords.extend([cx, cy])
        cv.create_line(*coords, fill="#1a6ee0", width=2)
        for (x, y) in self.points:
            cx, cy = self._to_cv(x, y)
            cv.create_oval(cx - 4, cy - 4, cx + 4, cy + 4, fill="#e0401a", outline="")

    def _nearest(self, cx, cy, r=12):
        best, bd = None, 1e9
        for i, (x, y) in enumerate(self.points):
            px, py = self._to_cv(x, y)
            d = (px - cx) ** 2 + (py - cy) ** 2
            if d < bd:
                best, bd = i, d
        if bd <= r * r:
            return best
        return None

    def on_press(self, e):
        i = self._nearest(e.x, e.y)
        if i is not None:
            self.drag = i
            return
        x, y = self._to_val(e.x, e.y)
        # 与已有点 x 重合时不新增（否则 LUT 会出现同一输入两个输出）
        for j, (px, _py) in enumerate(self.points):
            if abs(px - x) <= 2:
                self.drag = j
                return
        self.points.append((round(x), round(y)))
        self.points.sort()
        self.drag = [p[0] for p in self.points].index(round(x))
        self.draw()
        self.schedule()

    def on_move(self, e):
        if self.drag is None:
            return
        i = self.drag
        x, y = self._to_val(e.x, e.y)
        lo = self.points[i - 1][0] + 1 if i > 0 else 0
        hi = self.points[i + 1][0] - 1 if i < len(self.points) - 1 else 255
        x = min(max(x, lo), hi)
        self.points[i] = (x, y)
        self.draw()
        self.lbl.configure(text=f"点{i + 1}：输入 {int(x)} → 输出 {int(y)}")
        self.schedule()

    def on_release(self, _e):
        self.drag = None

    def on_double(self, e):
        i = self._nearest(e.x, e.y)
        if i is None or i in (0, len(self.points) - 1):
            return
        self.points.pop(i)
        self.draw()
        self.preview()

    def schedule(self):
        if getattr(self, "_pending", None):
            try:
                self.after_cancel(self._pending)
            except Exception:
                pass
        self._pending = self.after(140, self.preview)

    def preview(self):
        self._pending = None
        try:
            self._render(PI.adj_curves(self.base_rgb, self.points, self.channel))
        except Exception:
            pass

    def ok(self):
        try:
            self._commit(PI.adj_curves(self.base_rgb, self.points, self.channel))
            self.result = True
            bus(self.tab, f"曲线：{len(self.points)} 个控制点，通道 {self.channel}")
        except Exception as e:
            messagebox.showerror("应用失败", f"{type(e).__name__}: {e}", parent=self)
            return
        self.cancel()

    def cancel(self):
        try:
            self._pv.restore()
        except Exception:
            pass
        try:
            self.master._image_dlg = None
            self.master._edit_dlg = None
        except Exception:
            pass
        self.destroy()


# ======================================================================
# 图像大小 / 画布大小 / 任意角度 / 裁切 / 应用图像 / 变量
# ======================================================================

class ImageSizeDialog(tk.Toplevel):
    def __init__(self, tab):
        super().__init__(tab)
        self.title("图像大小")
        self.tab = tab
        self.resizable(False, False)
        self.psd = tab.psd
        self.ow, self.oh = PI.doc_size(self.psd)
        f = ttk.Frame(self, padding=12)
        f.pack(fill="both", expand=True)
        ttk.Label(f, text=f"当前：{self.ow} × {self.oh} 像素").grid(
            row=0, column=0, columnspan=4, sticky="w", pady=(0, 8))

        ttk.Label(f, text="宽度").grid(row=1, column=0, sticky="w")
        self.v_w = tk.StringVar(value=str(self.ow))
        ttk.Entry(f, textvariable=self.v_w, width=10).grid(row=1, column=1)
        ttk.Label(f, text="像素").grid(row=1, column=2, sticky="w")

        ttk.Label(f, text="高度").grid(row=1, column=3, sticky="w", padx=(12, 0))
        self.v_h = tk.StringVar(value=str(self.oh))
        ttk.Entry(f, textvariable=self.v_h, width=10).grid(row=1, column=4)
        ttk.Label(f, text="像素").grid(row=1, column=5, sticky="w")

        self.v_lock = tk.BooleanVar(value=True)
        ttk.Checkbutton(f, text="约束比例", variable=self.v_lock).grid(
            row=2, column=0, columnspan=3, sticky="w", pady=(6, 0))

        ttk.Label(f, text="重定图像像素").grid(row=3, column=0, sticky="w", pady=(6, 0))
        self.v_rs = ttk.Combobox(f, values=list(PI.RESAMPLE), state="readonly", width=10)
        self.v_rs.set("双三次")
        self.v_rs.grid(row=3, column=1, sticky="w", pady=(6, 0))

        ttk.Label(f, text="百分比").grid(row=4, column=0, sticky="w", pady=(6, 0))
        self.v_pct = tk.StringVar(value="100")
        ent = ttk.Entry(f, textvariable=self.v_pct, width=10)
        ent.grid(row=4, column=1, sticky="w", pady=(6, 0))
        ttk.Label(f, text="%").grid(row=4, column=2, sticky="w", pady=(6, 0))
        ent.bind("<Return>", lambda e: self.apply_pct())
        ttk.Button(f, text="按百分比换算", command=self.apply_pct).grid(
            row=4, column=3, columnspan=3, sticky="w", pady=(6, 0))

        btns = ttk.Frame(f)
        btns.grid(row=5, column=0, columnspan=6, sticky="e", pady=(12, 0))
        ttk.Button(btns, text="取消", command=self.destroy).pack(side="right", padx=4)
        ttk.Button(btns, text="确定", command=self.ok).pack(side="right")

        self.v_w.trace_add("write", self._sync_w)
        self.v_h.trace_add("write", self._sync_h)
        polish(self)

    def _sync_w(self, *_a):
        if not self.v_lock.get():
            return
        try:
            w = int(float(self.v_w.get()))
            h = int(round(w * self.oh / self.ow))
            if str(h) != self.v_h.get():
                self._quiet = True
                self.v_h.set(str(h))
                self._quiet = False
        except Exception:
            pass

    def _sync_h(self, *_a):
        if getattr(self, "_quiet", False) or not self.v_lock.get():
            return
        try:
            h = int(float(self.v_h.get()))
            w = int(round(h * self.ow / self.oh))
            if str(w) != self.v_w.get():
                self._quiet = True
                self.v_w.set(str(w))
                self._quiet = False
        except Exception:
            pass

    def apply_pct(self):
        try:
            p = float(self.v_pct.get()) / 100.0
        except ValueError:
            return
        self.v_w.set(str(max(1, int(round(self.ow * p)))))
        self._sync_w()

    def ok(self):
        try:
            w, h = int(float(self.v_w.get())), int(float(self.v_h.get()))
            if w < 1 or h < 1:
                raise ValueError("尺寸必须 ≥ 1")
        except Exception as e:
            messagebox.showerror("尺寸无效", str(e), parent=self)
            return
        try:
            EDU.push_undo(self.tab)
            PI.resize_document(self.tab.psd, w, h, self.v_rs.get())
            self.tab.styles.clear()
            self.tab.locks.clear()
            EDU.after_edit(self.tab, note=f"图像大小 → {w}×{h}（{self.v_rs.get()}）")
        except Exception as e:
            messagebox.showerror("调整失败", f"{type(e).__name__}: {e}", parent=self)
            return
        self.destroy()


class CanvasSizeDialog(tk.Toplevel):
    def __init__(self, tab):
        super().__init__(tab)
        self.title("画布大小")
        self.tab = tab
        self.resizable(False, False)
        self.ow, self.oh = PI.doc_size(tab.psd)
        f = ttk.Frame(self, padding=12)
        f.pack(fill="both", expand=True)
        ttk.Label(f, text=f"当前：{self.ow} × {self.oh} 像素").grid(
            row=0, column=0, columnspan=4, sticky="w", pady=(0, 8))
        ttk.Label(f, text="宽度").grid(row=1, column=0, sticky="w")
        self.v_w = tk.StringVar(value=str(self.ow))
        ttk.Entry(f, textvariable=self.v_w, width=10).grid(row=1, column=1)
        ttk.Label(f, text="高度").grid(row=1, column=2, sticky="w", padx=(12, 0))
        self.v_h = tk.StringVar(value=str(self.oh))
        ttk.Entry(f, textvariable=self.v_h, width=10).grid(row=1, column=3)

        self.v_rel = tk.BooleanVar(value=False)
        ttk.Checkbutton(f, text="相对（输入的是增减量）", variable=self.v_rel).grid(
            row=2, column=0, columnspan=4, sticky="w", pady=(6, 0))

        ttk.Label(f, text="定位").grid(row=3, column=0, sticky="w", pady=(10, 0))
        grid = ttk.Frame(f)
        grid.grid(row=3, column=1, columnspan=3, sticky="w", pady=(10, 0))
        self.v_anchor = tk.StringVar(value="居中")
        for i, name in enumerate(PI.ANCHORS):
            rb = ttk.Radiobutton(grid, text="", variable=self.v_anchor, value=name, width=3)
            rb.grid(row=i // 3, column=i % 3, padx=1, pady=1)

        btns = ttk.Frame(f)
        btns.grid(row=4, column=0, columnspan=4, sticky="e", pady=(12, 0))
        ttk.Button(btns, text="取消", command=self.destroy).pack(side="right", padx=4)
        ttk.Button(btns, text="确定", command=self.ok).pack(side="right")
        polish(self)

    def ok(self):
        try:
            w, h = int(float(self.v_w.get())), int(float(self.v_h.get()))
        except Exception:
            messagebox.showerror("尺寸无效", "请输入整数", parent=self)
            return
        try:
            EDU.push_undo(self.tab)
            w2, h2, dx, dy = PI.canvas_size(self.tab.psd, w, h, self.v_anchor.get(), self.v_rel.get())
            self.tab.styles.clear()
            self.tab.locks.clear()
            EDU.after_edit(self.tab, note=f"画布大小 → {w2}×{h2}，锚点 {self.v_anchor.get()}，图层位移 {dx},{dy}")
        except Exception as e:
            messagebox.showerror("调整失败", f"{type(e).__name__}: {e}", parent=self)
            return
        self.destroy()


class RotateAngleDialog(tk.Toplevel):
    def __init__(self, tab):
        super().__init__(tab)
        self.title("任意角度旋转")
        self.tab = tab
        self.resizable(False, False)
        f = ttk.Frame(self, padding=12)
        f.pack(fill="both", expand=True)
        ttk.Label(f, text="角度（顺时针为正，负数逆时针）").grid(row=0, column=0, sticky="w")
        self.v = tk.DoubleVar(value=0)
        tk.Scale(f, variable=self.v, from_=-360, to=360, resolution=1,
                 orient="horizontal", length=260).grid(row=1, column=0, sticky="ew")
        self.lbl = ttk.Label(f, text="0°")
        self.lbl.grid(row=1, column=1, sticky="w")
        self.v.trace_add("write", lambda *_a: self.lbl.configure(text=f"{int(self.v.get())}°"))
        self.v_expand = tk.BooleanVar(value=True)
        ttk.Checkbutton(f, text="扩展画布以适应旋转后的内容", variable=self.v_expand).grid(
            row=2, column=0, columnspan=2, sticky="w", pady=(6, 0))
        btns = ttk.Frame(f)
        btns.grid(row=3, column=0, columnspan=2, sticky="e", pady=(10, 0))
        ttk.Button(btns, text="取消", command=self.destroy).pack(side="right", padx=4)
        ttk.Button(btns, text="确定", command=self.ok).pack(side="right")
        polish(self)

    def ok(self):
        a = float(self.v.get())
        if abs(a) < 1e-6:
            self.destroy()
            return
        try:
            EDU.push_undo(self.tab)
            w, h = PI.rotate_document(self.tab.psd, a, self.v_expand.get())
            self.tab.styles.clear()
            self.tab.locks.clear()
            EDU.after_edit(self.tab, note=f"旋转 {a:g}° → 画布 {w}×{h}")
        except Exception as e:
            messagebox.showerror("旋转失败", f"{type(e).__name__}: {e}", parent=self)
            return
        self.destroy()


class TrimDialog(tk.Toplevel):
    def __init__(self, tab):
        super().__init__(tab)
        self.title("裁切")
        self.tab = tab
        self.resizable(False, False)
        f = ttk.Frame(self, padding=12)
        f.pack(fill="both", expand=True)
        ttk.Label(f, text="基于").grid(row=0, column=0, sticky="w")
        self.v_basis = ttk.Combobox(f, values=["左上角像素", "透明像素", "背景色"],
                                    state="readonly", width=14)
        self.v_basis.set("左上角像素")
        self.v_basis.grid(row=0, column=1, sticky="w")
        ttk.Label(f, text="要裁掉的边缘").grid(row=1, column=0, sticky="w", pady=(8, 0))
        row = ttk.Frame(f)
        row.grid(row=1, column=1, sticky="w", pady=(8, 0))
        self.v_sides = {}
        for name in ("上", "下", "左", "右"):
            var = tk.BooleanVar(value=True)
            self.v_sides[name] = var
            ttk.Checkbutton(row, text=name, variable=var).pack(side="left", padx=4)
        ttk.Label(f, text="容差").grid(row=2, column=0, sticky="w", pady=(8, 0))
        self.v_tol = tk.IntVar(value=0)
        tk.Scale(f, variable=self.v_tol, from_=0, to=64, resolution=1,
                 orient="horizontal", length=180).grid(row=2, column=1, sticky="w", pady=(8, 0))
        btns = ttk.Frame(f)
        btns.grid(row=3, column=0, columnspan=2, sticky="e", pady=(12, 0))
        ttk.Button(btns, text="取消", command=self.destroy).pack(side="right", padx=4)
        ttk.Button(btns, text="确定", command=self.ok).pack(side="right")
        polish(self)

    def ok(self):
        sides = tuple(n for n, v in self.v_sides.items() if v.get())
        if not sides:
            self.destroy()
            return
        try:
            EDU.push_undo(self.tab)
            w, h = PI.trim_document(self.tab.psd, self.v_basis.get(), sides, self.v_tol.get())
            self.tab.styles.clear()
            self.tab.locks.clear()
            EDU.after_edit(self.tab, note=f"已裁切到 {w}×{h}（基于{self.v_basis.get()}）")
        except Exception as e:
            messagebox.showerror("裁切失败", f"{type(e).__name__}: {e}", parent=self)
            return
        self.destroy()


class ApplyImageDialog(tk.Toplevel):
    def __init__(self, studio, tab, calculate=False):
        super().__init__(studio)
        self.title("计算" if calculate else "应用图像")
        self.studio = studio
        self.tab = tab
        self.calculate = calculate
        self.resizable(False, False)
        self.src_img = None
        self.src_label = "（未选择）"
        f = ttk.Frame(self, padding=12)
        f.pack(fill="both", expand=True)
        ttk.Label(f, text="源").grid(row=0, column=0, sticky="w")
        self.v_src = ttk.Combobox(f, values=self._docs(), state="readonly", width=32)
        self.v_src.set(self.v_src["values"][0] if self.v_src["values"] else "从文件导入…")
        self.v_src.grid(row=0, column=1, sticky="w")
        self.v_src.bind("<<ComboboxSelected>>", lambda e: self.load_source())
        ttk.Button(f, text="从文件导入…", command=self.from_file).grid(row=0, column=2, padx=6)

        ttk.Label(f, text="混合").grid(row=1, column=0, sticky="w", pady=(8, 0))
        self.v_mode = ttk.Combobox(f, values=PI.BLEND_MODES, state="readonly", width=12)
        self.v_mode.set("正常" if not calculate else "正片叠底")
        self.v_mode.grid(row=1, column=1, sticky="w", pady=(8, 0))

        ttk.Label(f, text="不透明度").grid(row=2, column=0, sticky="w", pady=(8, 0))
        self.v_op = tk.DoubleVar(value=100)
        tk.Scale(f, variable=self.v_op, from_=0, to=100, resolution=1,
                 orient="horizontal", length=200).grid(row=2, column=1, sticky="w", pady=(8, 0))

        self.info = ttk.Label(f, text="源图：—", foreground="#666")
        self.info.grid(row=3, column=0, columnspan=3, sticky="w", pady=(8, 0))
        btns = ttk.Frame(f)
        btns.grid(row=4, column=0, columnspan=3, sticky="e", pady=(12, 0))
        ttk.Button(btns, text="取消", command=self.destroy).pack(side="right", padx=4)
        ttk.Button(btns, text="确定", command=self.ok).pack(side="right")
        polish(self)
        self.load_source()

    def _docs(self):
        out = []
        for t in self.studio.docs:
            out.append(f"{self.studio.docs.index(t) + 1}. {t.title()}")
        return out

    def _pick_doc(self, name):
        try:
            idx = int(name.split(".")[0]) - 1
            return self.studio.docs[idx]
        except Exception:
            return None

    def load_source(self):
        name = self.v_src.get()
        t = self._pick_doc(name)
        if t is None:
            return
        try:
            self.src_img = PI.composite_quick(t.psd)
            self.src_label = t.title()
            self.info.configure(text=f"源图：{self.src_label}  {self.src_img.width}×{self.src_img.height}")
        except Exception as e:
            self.info.configure(text=f"读取失败：{e}")

    def from_file(self):
        path = filedialog.askopenfilename(parent=self,
                                          filetypes=[("图片", "*.png *.jpg *.jpeg *.tif *.bmp"), ("全部", "*")])
        if not path:
            return
        try:
            img = Image.open(path).convert("RGBA")
        except Exception as e:
            messagebox.showerror("读取失败", f"{type(e).__name__}: {e}", parent=self)
            return
        self.src_img = img
        self.src_label = os.path.basename(path)
        self.info.configure(text=f"源图：{self.src_label}  {img.width}×{img.height}")

    def ok(self):
        if self.src_img is None:
            messagebox.showwarning("没有源", "先选一个源文档或导入一张图", parent=self)
            return
        op = float(self.v_op.get())
        try:
            EDU.push_undo(self.tab)
            if self.calculate:
                lay = PI.calculate(self.tab.psd, self.src_img, self.v_mode.get(), op)
            else:
                lay = PI.apply_image(self.tab.psd, self.src_img,
                                     EDU.active_layer(self.tab), self.v_mode.get(), op)
            EDU.after_edit(self.tab, lay, note=f"{'计算' if self.calculate else '应用图像'}：{self.src_label} · {self.v_mode.get()} · {op:.0f}%")
        except Exception as e:
            messagebox.showerror("失败", f"{type(e).__name__}: {e}", parent=self)
            return
        self.destroy()


class VariablesDialog(tk.Toplevel):
    def __init__(self, studio, tab, dataset=False):
        super().__init__(studio)
        self.title("应用数据组" if dataset else "变量")
        self.tab = tab
        self.resizable(False, False)
        f = ttk.Frame(self, padding=12)
        f.pack(fill="both", expand=True)
        msg = ("变量需要文字图层引擎（把图层文字绑到数据组字段），"
               "本版图层只有像素层，文本变量暂未实现。\n"
               "数据组本身可以读写：下面的 CSV 解析是真实可用的。")
        ttk.Label(f, text=msg, foreground="#555", justify="left").pack(anchor="w")
        row = ttk.Frame(f)
        row.pack(fill="x", pady=(10, 0))
        ttk.Button(row, text="选择一个数据组 CSV…", command=self.load).pack(side="left")
        self.lbl = ttk.Label(row, text="（未载入）", foreground="#666")
        self.lbl.pack(side="left", padx=8)
        self.list = tk.Listbox(f, height=8, width=52)
        self.list.pack(fill="both", expand=True, pady=(8, 0))
        ttk.Button(f, text="关闭", command=self.destroy).pack(anchor="e", pady=(8, 0))
        polish(self)

    def load(self):
        path = filedialog.askopenfilename(parent=self, filetypes=[("CSV", "*.csv"), ("全部", "*")])
        if not path:
            return
        try:
            sets = PI.read_data_sets(path)
        except Exception as e:
            messagebox.showerror("读取失败", f"{type(e).__name__}: {e}", parent=self)
            return
        self.list.delete(0, "end")
        keys = sorted(sets[0].keys()) if sets else []
        self.lbl.configure(text=f"{os.path.basename(path)} · {len(sets)} 组 · 字段：{'/'.join(keys)}")
        for i, s in enumerate(sets[:80]):
            self.list.insert("end", f"{i + 1}. " + " | ".join(f"{k}={v}" for k, v in list(s.items())[:6]))


# ======================================================================
# 图层调整动作
# ======================================================================

FIELDS = {
    "brightness_contrast": [
        dict(key="brightness", label="亮度", lo=-150, hi=150, default=0, step=1),
        dict(key="contrast", label="对比度", lo=-100, hi=100, default=0, step=1),
    ],
    "levels": [
        dict(key="in_black", label="输入色阶 黑", lo=0, hi=253, default=0, step=1),
        dict(key="gamma", label="灰度系数", lo=0.1, hi=9.99, default=1.0, step=0.01),
        dict(key="in_white", label="输入色阶 白", lo=3, hi=255, default=255, step=1),
        dict(key="out_black", label="输出色阶 黑", lo=0, hi=255, default=0, step=1),
        dict(key="out_white", label="输出色阶 白", lo=0, hi=255, default=255, step=1),
        dict(kind="combo", key="channel", label="通道", default="RGB", values=["RGB", "红", "绿", "蓝"]),
    ],
    "exposure": [
        dict(key="exposure", label="曝光", lo=-5, hi=5, default=0, step=0.05),
        dict(key="offset", label="位移", lo=-0.5, hi=0.5, default=0, step=0.005),
        dict(key="gamma", label="灰度系数", lo=0.1, hi=9.99, default=1.0, step=0.01),
    ],
    "vibrance": [
        dict(key="vibrance", label="自然饱和度", lo=-100, hi=100, default=0, step=1),
        dict(key="saturation", label="饱和度", lo=-100, hi=100, default=0, step=1),
    ],
    "hue_saturation": [
        dict(key="hue", label="色相", lo=-180, hi=180, default=0, step=1),
        dict(key="saturation", label="饱和度", lo=-100, hi=100, default=0, step=1),
        dict(key="lightness", label="明度", lo=-100, hi=100, default=0, step=1),
        dict(kind="check", key="colorize", label="着色", default=False),
        dict(key="cz_hue", label="着色 色相", lo=0, hi=360, default=30, step=1),
        dict(key="cz_sat", label="着色 饱和度", lo=0, hi=100, default=25, step=1),
    ],
    "color_balance": [
        dict(kind="sep", label="阴影"),
        dict(key="sh_r", label="青色 ↔ 红色", lo=-100, hi=100, default=0, step=1),
        dict(key="sh_g", label="洋红 ↔ 绿色", lo=-100, hi=100, default=0, step=1),
        dict(key="sh_b", label="黄色 ↔ 蓝色", lo=-100, hi=100, default=0, step=1),
        dict(kind="sep", label="中间调"),
        dict(key="mt_r", label="青色 ↔ 红色", lo=-100, hi=100, default=0, step=1),
        dict(key="mt_g", label="洋红 ↔ 绿色", lo=-100, hi=100, default=0, step=1),
        dict(key="mt_b", label="黄色 ↔ 蓝色", lo=-100, hi=100, default=0, step=1),
        dict(kind="sep", label="高光"),
        dict(key="hl_r", label="青色 ↔ 红色", lo=-100, hi=100, default=0, step=1),
        dict(key="hl_g", label="洋红 ↔ 绿色", lo=-100, hi=100, default=0, step=1),
        dict(key="hl_b", label="黄色 ↔ 蓝色", lo=-100, hi=100, default=0, step=1),
        dict(kind="check", key="preserve", label="保持亮度", default=True),
    ],
    "black_white": [
        dict(key="red", label="红色", lo=0, hi=300, default=40, step=1),
        dict(key="green", label="绿色", lo=0, hi=300, default=60, step=1),
        dict(key="blue", label="蓝色", lo=0, hi=300, default=40, step=1),
        dict(kind="color", key="tint", label="色调", default="#000000"),
        dict(key="tint_amount", label="浓度", lo=0, hi=100, default=0, step=1),
    ],
    "photo_filter": [
        dict(kind="color", key="color", label="滤镜色", default="#EC8A00"),
        dict(key="density", label="浓度", lo=0, hi=100, default=25, step=1),
        dict(kind="check", key="preserve", label="保持亮度", default=True),
    ],
    "channel_mixer": [
        dict(kind="sep", label="源通道 → 输出"),
        dict(key="rr", label="红 ← 红", lo=-200, hi=200, default=100, step=1),
        dict(key="rg", label="红 ← 绿", lo=-200, hi=200, default=0, step=1),
        dict(key="rb", label="红 ← 蓝", lo=-200, hi=200, default=0, step=1),
        dict(key="gr", label="绿 ← 红", lo=-200, hi=200, default=0, step=1),
        dict(key="gg", label="绿 ← 绿", lo=-200, hi=200, default=100, step=1),
        dict(key="gb", label="绿 ← 蓝", lo=-200, hi=200, default=0, step=1),
        dict(key="br", label="蓝 ← 红", lo=-200, hi=200, default=0, step=1),
        dict(key="bg", label="蓝 ← 绿", lo=-200, hi=200, default=0, step=1),
        dict(key="bb", label="蓝 ← 蓝", lo=-200, hi=200, default=100, step=1),
        dict(kind="check", key="monochrome", label="单色", default=False),
    ],
    "color_lookup": [
        dict(kind="combo", key="preset", label="预设", default="无",
             values=list(PI.PRESETS)),
        dict(kind="file", key="cube_path", label=".cube 文件", default=""),
        dict(key="strength", label="强度", lo=0, hi=100, default=100, step=1),
    ],
    "posterize": [dict(key="levels", label="色阶数", lo=2, hi=255, default=4, step=1)],
    "threshold": [dict(key="level", label="阈值色阶", lo=1, hi=255, default=128, step=1)],
    "gradient_map": [
        dict(kind="color", key="color1", label="暗部颜色", default="#000000"),
        dict(kind="color", key="color2", label="亮部颜色", default="#FFFFFF"),
        dict(kind="check", key="reverse", label="反向", default=False),
    ],
    "selective_color": [
        dict(kind="combo", key="target", label="颜色", default="红色",
             values=PI.SELECTIVE_TARGETS),
        dict(key="cyan", label="青色", lo=-100, hi=100, default=0, step=1),
        dict(key="magenta", label="洋红", lo=-100, hi=100, default=0, step=1),
        dict(key="yellow", label="黄色", lo=-100, hi=100, default=0, step=1),
        dict(key="black", label="黑色", lo=-100, hi=100, default=0, step=1),
        dict(kind="combo", key="method", label="方法", default="相对", values=["相对", "绝对"]),
    ],
    "shadows_highlights": [
        dict(key="shadows", label="阴影 数量", lo=0, hi=100, default=35, step=1),
        dict(key="highlights", label="高光 数量", lo=0, hi=100, default=0, step=1),
        dict(key="midtones", label="中间调", lo=-100, hi=100, default=0, step=1),
        dict(key="radius", label="半径(px)", lo=1, hi=250, default=30, step=1),
        dict(key="color_corr", label="颜色校正", lo=-100, hi=100, default=0, step=1),
    ],
}


def _rgbfn(name):
    """把 ParamDialog 的参数翻译成算法函数的入参。"""
    if name == "brightness_contrast":
        return lambda rgb, **p: PI.adj_brightness_contrast(rgb, p["brightness"], p["contrast"])
    if name == "levels":
        return lambda rgb, **p: PI.adj_levels(rgb, p["in_black"], p["in_white"], p["gamma"],
                                              p["out_black"], p["out_white"], p["channel"])
    if name == "exposure":
        return lambda rgb, **p: PI.adj_exposure(rgb, p["exposure"], p["offset"], p["gamma"])
    if name == "vibrance":
        return lambda rgb, **p: PI.adj_vibrance(rgb, p["vibrance"], p["saturation"])
    if name == "hue_saturation":
        return lambda rgb, **p: PI.adj_hue_saturation(rgb, p["hue"], p["saturation"], p["lightness"],
                                                     p["colorize"], p["cz_hue"], p["cz_sat"])
    if name == "color_balance":
        return lambda rgb, **p: PI.adj_color_balance(
            rgb, (p["sh_r"], p["sh_g"], p["sh_b"]),
            (p["mt_r"], p["mt_g"], p["mt_b"]),
            (p["hl_r"], p["hl_g"], p["hl_b"]), p["preserve"])
    if name == "black_white":
        return lambda rgb, **p: PI.adj_black_white(rgb, p["red"], p["green"], p["blue"],
                                                   EDU.rgba_of(p["tint"]), p["tint_amount"])
    if name == "photo_filter":
        return lambda rgb, **p: PI.adj_photo_filter(rgb, EDU.rgba_of(p["color"]),
                                                    p["density"], p["preserve"])
    if name == "channel_mixer":
        return lambda rgb, **p: PI.adj_channel_mixer(rgb, p["rr"], p["rg"], p["rb"],
                                                     p["gr"], p["gg"], p["gb"],
                                                     p["br"], p["bg"], p["bb"],
                                                     monochrome=p["monochrome"])
    if name == "color_lookup":
        return lambda rgb, **p: PI.adj_color_lookup(rgb, p["preset"], p["cube_path"] or None, p["strength"])
    if name == "posterize":
        return lambda rgb, **p: PI.adj_posterize(rgb, p["levels"])
    if name == "threshold":
        return lambda rgb, **p: PI.adj_threshold(rgb, p["level"])
    if name == "gradient_map":
        return lambda rgb, **p: PI.adj_gradient_map(rgb, EDU.rgba_of(p["color1"]),
                                                    EDU.rgba_of(p["color2"]), p["reverse"])
    if name == "selective_color":
        return lambda rgb, **p: PI.adj_selective_color(rgb, p["target"], p["cyan"],
                                                       p["magenta"], p["yellow"], p["black"],
                                                       p["method"])
    if name == "shadows_highlights":
        return lambda rgb, **p: PI.adj_shadows_highlights(rgb, p["shadows"], p["highlights"],
                                                          p["radius"], p["color_corr"], p["midtones"])
    return None


def open_adjust(tab, name):
    if name == "curves":
        lay = target_layer(tab)
        if lay is None:
            return
        CurveDialog(tab, "RGB")
        return
    if name == "invert":
        lay = target_layer(tab)
        if lay is None:
            return
        try:
            im, left, top = PI.layer_pixels(lay)
            if im is None:
                raise ValueError("该图层没有像素")
            arr = np.array(im)
            mask = layer_mask(tab, (im.width, im.height), left, top)
            out = blend_back(arr, PI.adj_invert(arr[..., :3]), mask)
            EDU.push_undo(tab)
            new = E.replace_layer(tab.psd, lay, Image.fromarray(out, "RGBA"), left, top)
            EDU.after_edit(tab, new, note=f"反相：{lay.name}")
        except Exception as e:
            messagebox.showerror("反相失败", f"{type(e).__name__}: {e}")
        return
    fn = _rgbfn(name)
    fields = FIELDS.get(name)
    if fn is None or fields is None:
        bus(tab, f"{name} 还没有实现")
        return
    if target_layer(tab) is None:
        return
    ParamDialog(tab, dict(ADJ_ITEMS).get(name) or name, fields, fn)


# ======================================================================
# 文档级动作
# ======================================================================

def do_auto(tab, kind):
    lay = target_layer(tab)
    if lay is None:
        return
    fn = {"tone": PI.adj_auto_tone, "contrast": PI.adj_auto_contrast,
          "color": PI.adj_auto_color}[kind]
    try:
        im, left, top = PI.layer_pixels(lay)
        arr = np.array(im)
        mask = layer_mask(tab, (im.width, im.height), left, top)
        out = blend_back(arr, fn(arr[..., :3]), mask)
        EDU.push_undo(tab)
        new = E.replace_layer(tab.psd, lay, Image.fromarray(out, "RGBA"), left, top)
        EDU.after_edit(tab, new)
        EDU.after_edit(tab, new, note={"tone": "自动色调", "contrast": "自动对比度",
                                       "color": "自动颜色"}[kind] + f"：{lay.name}")
    except Exception as e:
        messagebox.showerror("自动调整失败", f"{type(e).__name__}: {e}")


def _reset_after_mode(tab):
    tab.styles.clear()
    tab.locks.clear()
    tab.sel = None


def do_mode(tab, target):
    cur = PI.MODE_LABEL.get(int(tab.psd.color_mode), "?")
    if target == cur:
        bus(tab, f"已经是「{target}」了")
        return
    if target not in PM.MODES:
        messagebox.showinfo("暂不支持", PI.mode_note(target), parent=tab)
        bus(tab, f"模式「{target}」暂不支持")
        return
    if not messagebox.askyesno("模式转换",
                               f"转换到「{target}」会拼合所有图层并丢弃图层样式（与 Photoshop 一致），继续吗？",
                               parent=tab):
        return
    try:
        EDU.push_undo(tab)
        new_psd = PM.convert(tab.psd, target)
        tab.psd = new_psd
        _reset_after_mode(tab)
        EDU.after_edit(tab, note=f"模式 → {target}（已拼合）")
        bus(tab, f"模式 → {target}（{int(new_psd.depth)} 位/通道）")
    except Exception as e:
        messagebox.showerror("模式转换失败", f"{type(e).__name__}: {e}", parent=tab)


def do_depth(tab, depth):
    cur = int(tab.psd.depth)
    label = PI.MODE_LABEL.get(int(tab.psd.color_mode), "?")
    if depth == cur:
        bus(tab, f"当前已是 {depth} 位/通道")
        return
    allowed = PM.MODES.get(label, (None, 0, ()))[2]
    if depth not in allowed:
        messagebox.showinfo("不支持该位深",
                            f"「{label}」只支持 {'/'.join(str(d) for d in allowed) or '8'} 位/通道。",
                            parent=tab)
        return
    if not messagebox.askyesno("位深转换",
                               f"切换到 {depth} 位/通道会按当前模式重新编码并拼合图层，继续吗？",
                               parent=tab):
        return
    try:
        EDU.push_undo(tab)
        new_psd = PM.convert_depth(tab.psd, depth)
        tab.psd = new_psd
        _reset_after_mode(tab)
        EDU.after_edit(tab, note=f"位深 → {depth} 位/通道")
        bus(tab, f"位深 → {depth} 位/通道")
    except Exception as e:
        messagebox.showerror("位深转换失败", f"{type(e).__name__}: {e}", parent=tab)


def do_color_table(tab):
    label = PI.MODE_LABEL.get(int(tab.psd.color_mode), "?")
    if label != "索引颜色":
        messagebox.showinfo(
            "颜色表",
            f"颜色表（Color Table）只在索引颜色模式下存在，当前文档是「{label}」。\n"
            f"需要先把模式切成「索引颜色」。",
            parent=tab)
        return

    win = tk.Toplevel(tab)
    win.title("颜色表")
    win.transient(tab)
    bgc, fgc = "#f4f4f4", "#111111"
    win.configure(bg=bgc)
    win.geometry("420x480")
    tk.Label(win, text="当前颜色表（256 色）", bg=bgc, fg=fgc,
             font=("TkDefaultFont", 10)).pack(anchor="w", padx=10, pady=(8, 2))
    cv = tk.Canvas(win, width=384, height=384, bg="#202020",
                   highlightthickness=1, highlightbackground="#000000")
    cv.pack(padx=10, pady=4)
    pal = PM.palette_current(tab.psd) or PM.palette_from_colors(
        [(i % 16 * 17, i // 16 * 17, 128) for i in range(256)])

    def redraw(p):
        cv.delete("all")
        for i in range(256):
            r, g, b = p[i * 3], p[i * 3 + 1], p[i * 3 + 2]
            x, y = (i % 16) * 24, (i // 16) * 24
            cv.create_rectangle(x, y, x + 23, y + 23,
                                fill="#%02x%02x%02x" % (r, g, b), outline="")
    redraw(pal)

    def apply_palette(newpal, name):
        try:
            EDU.push_undo(tab)
            tab.psd = PM.rebuild_indexed(tab.psd, newpal)
            _reset_after_mode(tab)
            EDU.after_edit(tab, note=f"颜色表 → {name}")
            bus(tab, f"颜色表 → {name}")
            redraw(list(newpal)[:768])
        except Exception as e:
            messagebox.showerror("颜色表失败", f"{type(e).__name__}: {e}", parent=win)

    bar = tk.Frame(win, bg=bgc)
    bar.pack(fill="x", padx=10, pady=(2, 10))
    tk.Button(bar, text="灰度 256 级", command=lambda: apply_palette(PM.palette_gray(), "灰度 256 级"),
              bg="#e6e6e6", fg=fgc, relief="groove", padx=10, pady=3).pack(side="left")
    tk.Button(bar, text="网页安全色", command=lambda: apply_palette(PM.palette_websafe(), "网页安全色"),
              bg="#e6e6e6", fg=fgc, relief="groove", padx=10, pady=3).pack(side="left", padx=6)
    tk.Button(bar, text="关闭", command=win.destroy,
              bg="#e6e6e6", fg=fgc, relief="groove", padx=12, pady=3).pack(side="right")


def do_crop(tab):
    if tab.sel is None:
        bus(tab, "先用选框工具拉一个选区，再执行「裁剪」")
        return
    x0, y0, x1, y1 = E.sel_box(tab.sel, PI.doc_size(tab.psd))
    try:
        EDU.push_undo(tab)
        w, h = PI.crop_document(tab.psd, (x0, y0, x1, y1))
        tab.styles.clear()
        tab.locks.clear()
        tab.sel = None
        EDU.after_edit(tab, note=f"已裁剪选区块 {x0},{y0}–{x1},{y1} → {w}×{h}")
    except Exception as e:
        messagebox.showerror("裁剪失败", f"{type(e).__name__}: {e}")


def do_reveal(tab):
    try:
        EDU.push_undo(tab)
        w, h = PI.reveal_all(tab.psd)
        tab.styles.clear()
        tab.locks.clear()
        EDU.after_edit(tab, note=f"显示全部 → 画布 {w}×{h}")
    except Exception as e:
        messagebox.showerror("显示全部失败", f"{type(e).__name__}: {e}")


def do_duplicate(tab):
    try:
        new_psd = PI.duplicate_document(tab.psd)
    except Exception as e:
        messagebox.showerror("复制失败", f"{type(e).__name__}: {e}")
        return
    t = tab.studio.add_doc(new_psd, None)
    t.styles = dict(tab.styles)
    t.locks = dict(tab.locks)
    t.refresh()
    t.load_source(None)
    bus(tab, f"已复制文档：{t.title()}（未命名，另存为新文件名）")


def do_rotate(tab, angle):
    try:
        EDU.push_undo(tab)
        w, h = PI.rotate_document(tab.psd, angle)
        tab.styles.clear()
        tab.locks.clear()
        EDU.after_edit(tab, note=f"图像旋转 {angle:g}° → 画布 {w}×{h}")
    except Exception as e:
        messagebox.showerror("旋转失败", f"{type(e).__name__}: {e}")


def do_flip(tab, horizontal):
    try:
        EDU.push_undo(tab)
        w, h = PI.flip_document(tab.psd, horizontal)
        tab.styles.clear()
        tab.locks.clear()
        EDU.after_edit(tab, note=f"画布翻转：{'水平' if horizontal else '垂直'} → {w}×{h}")
    except Exception as e:
        messagebox.showerror("翻转失败", f"{type(e).__name__}: {e}")


# ======================================================================
# 菜单
# ======================================================================

def build_image_menu(studio, bar):
    m = tk.Menu(bar, tearoff=0)

    mode = tk.Menu(m, tearoff=0)
    for name in MODES:
        mode.add_command(label=name, command=lambda n=name: with_tab(studio, do_mode, n))
    mode.add_separator()
    for d in (8, 16, 32):
        mode.add_command(label=f"{d} 位/通道", command=lambda dd=d: with_tab(studio, do_depth, dd))
    mode.add_separator()
    mode.add_command(label="颜色表…", command=lambda: with_tab(studio, do_color_table))
    m.add_cascade(label="模式", menu=mode)

    adj = tk.Menu(m, tearoff=0)
    for label, key in ADJ_ITEMS:
        adj.add_command(label=label, command=lambda k=key: with_tab(studio, open_adjust, k))
    m.add_cascade(label="调整", menu=adj)

    m.add_command(label="自动色调", accelerator="Ctrl+Shift+Alt+L",
                  command=lambda: with_tab(studio, do_auto, "tone"))
    m.add_command(label="自动对比度", accelerator="Ctrl+Alt+Shift+L",
                  command=lambda: with_tab(studio, do_auto, "contrast"))
    m.add_command(label="自动颜色", accelerator="Ctrl+Shift+Alt+C",
                  command=lambda: with_tab(studio, do_auto, "color"))
    m.add_separator()
    m.add_command(label="图像大小…", accelerator="Ctrl+Alt+I",
                  command=lambda: with_tab(studio, lambda t: ImageSizeDialog(t)))
    m.add_command(label="画布大小…", accelerator="Ctrl+Alt+C",
                  command=lambda: with_tab(studio, lambda t: CanvasSizeDialog(t)))
    m.add_separator()

    rot = tk.Menu(m, tearoff=0)
    rot.add_command(label="180°", command=lambda: with_tab(studio, do_rotate, 180))
    rot.add_command(label="90°（顺时针）", command=lambda: with_tab(studio, do_rotate, 90))
    rot.add_command(label="90°（逆时针）", command=lambda: with_tab(studio, do_rotate, -90))
    rot.add_command(label="任意角度…", command=lambda: with_tab(studio, lambda t: RotateAngleDialog(t)))
    rot.add_separator()
    rot.add_command(label="水平翻转画布", command=lambda: with_tab(studio, do_flip, True))
    rot.add_command(label="垂直翻转画布", command=lambda: with_tab(studio, do_flip, False))
    m.add_cascade(label="图像旋转", menu=rot)

    m.add_command(label="裁剪", command=lambda: with_tab(studio, do_crop))
    m.add_command(label="裁切…", command=lambda: with_tab(studio, lambda t: TrimDialog(t)))
    m.add_command(label="显示全部", command=lambda: with_tab(studio, do_reveal))
    m.add_separator()
    m.add_command(label="复制…", command=lambda: with_tab(studio, do_duplicate))
    m.add_command(label="应用图像…", command=lambda: (
        (lambda t: ApplyImageDialog(studio, t, False))(studio.current())
        if studio.current() else studio.status("没有打开的文档")))
    m.add_command(label="计算…", command=lambda: (
        (lambda t: ApplyImageDialog(studio, t, True))(studio.current())
        if studio.current() else studio.status("没有打开的文档")))
    m.add_separator()
    var = tk.Menu(m, tearoff=0)
    var.add_command(label="定义…", command=lambda: (
        (lambda t: VariablesDialog(studio, t, False))(studio.current())
        if studio.current() else studio.status("没有打开的文档")))
    m.add_cascade(label="变量", menu=var)
    m.add_command(label="应用数据组…", command=lambda: (
        (lambda t: VariablesDialog(studio, t, True))(studio.current())
        if studio.current() else studio.status("没有打开的文档")))
    m._group_titles = ["模式与调整", "尺寸", "画布", "合成", "变量"]
    bar.add_cascade(label="图像", menu=m)
    return m


def bind_keys(studio):
    binds = {
        "<Control-Alt-i>": lambda: with_tab(studio, lambda t: ImageSizeDialog(t)),
        "<Control-Alt-c>": lambda: with_tab(studio, lambda t: CanvasSizeDialog(t)),
    }

    def _wrap(f):
        def go(event=None):
            if getattr(studio, "_edit_dlg", None) or getattr(studio, "_layer_dlg", None):
                return "break"
            f()
            return "break"
        return go

    for k, fn in binds.items():
        try:
            studio.bind_all(k, _wrap(fn))
        except Exception:
            pass
