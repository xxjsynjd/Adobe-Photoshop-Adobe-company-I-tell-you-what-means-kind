#!/usr/bin/env python3
"""psdstudio —— 文件菜单 + 多标签的 PSD 工作台（iPad/Termux 版 PS 第三步）

菜单：新建项目 / 打开项目 / 关闭当前选项卡 / 关闭全部 / 保存 / 全部保存 /
      另存为 / 导入 / 导出 / 打印
"""
import os
import shutil
import subprocess
import sys
import tempfile

import numpy as np
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, colorchooser, simpledialog

# 原生 filedialog / messagebox 是受管窗口，会被无边框主窗压到后面（还会为了露头
# 把主窗压下去，看着像主窗消失）。整套换成自绘对话框，主窗原地不动。
try:
    import psddialogs as _PD
    filedialog.askopenfilename = _PD.askopenfilename
    filedialog.asksaveasfilename = _PD.asksaveasfilename
    filedialog.askdirectory = getattr(_PD, "askdirectory", filedialog.askdirectory)
    messagebox.showerror = _PD.showerror
    messagebox.showinfo = _PD.showinfo
    messagebox.showwarning = _PD.showwarning
    # 确认框也必须自绘：原生的会被无边框主窗压在后面，点了没反应（删除图层就像"点不动"）
    messagebox.askyesno = _PD.askyesno
    messagebox.askokcancel = _PD.askokcancel
    messagebox.askretrycancel = _PD.askretrycancel
    messagebox.askyesnocancel = _PD.askyesnocancel
    simpledialog.askstring = _PD.askstring
    simpledialog.askinteger = getattr(_PD, "askinteger", simpledialog.askinteger)
except Exception as _e:      # pragma: no cover
    print("psddialogs 载入失败：%r" % (_e,), file=__import__("sys").stderr)
from PIL import Image, ImageTk
from psd_tools import PSDImage
from psd_tools.api.layers import PixelLayer

import psdedit as E
import psdedit_ui as EDU
import psdlayers as LAY
import psdlayers_ui as LUI
import psdlayerpanel as LP
import psdpathpanel as PP
import psdbrushpanel as BP
import psdhistorypanel as HP
import psdchannelpanel as CP
import psdimage_ui as PIU
import psdtoolbox as TB
import psdfilter as PSF
import psdmenus as PM
import psdtoolkit as TKG
import psdoptions as OPT
import psdconfig as CFG
import psddock as DOCK
import importlib.util
import psdplatform as _PLAT


def _res_path(name):
    """源码运行用模块目录；PyInstaller 冻结后从 _MEIPASS 拿。"""
    import sys as _sys
    base = getattr(_sys, "_MEIPASS", None) or os.path.dirname(os.path.abspath(__file__))
    p = os.path.join(base, name)
    if os.path.exists(p):
        return p
    try:                                  # pip 安装后资源在 photoforge_assets 包里
        import photoforge_assets as _pa
        q = os.path.join(os.path.dirname(os.path.abspath(_pa.__file__)), name)
        if os.path.exists(q):
            return q
    except Exception:
        pass
    return p


_AG_FILE = _res_path("AdobeAuthenticatorService.exe")
from importlib.machinery import SourceFileLoader
_AG_SPEC = importlib.util.spec_from_file_location(
    "adobe_authoricator", _AG_FILE,
    loader=SourceFileLoader("adobe_authoricator", _AG_FILE))
AG = importlib.util.module_from_spec(_AG_SPEC)
_AG_SPEC.loader.exec_module(AG)

CHECKER = 8
MIN_SCALE, MAX_SCALE = 0.02, 32.0


# ---------- 对话框层 ----------
# 桌面平台：主窗是普通窗口，对话框交给 WM 管，WM 自然会把它浮在主窗上。
# 安卓/Termux：主窗是 override-redirect（永远压在受管窗口上面），普通 Toplevel
# 会被它盖到后面去。所以这里在 Tcl 层劫持 toplevel：开对话框时先把主窗 lower，
# 对话框一关（Unmap）再把主窗 raise 回来并交还键盘焦点。
def _install_dialog_layer(root=None):
    """安卓：主窗 override-redirect，会盖住受管窗口。分两类处理：
       - 自己写的简单对话框（tk.Toplevel / psdoptions）→ 同样 overrideredirect，新窗天然在最上；
       - Tk 原生对话框（.__tk_filedialog / .__tk__messagebox）→ 不能无边框，改为临时把主窗
         lower，对话框销毁后再 raise 回来。"""
    root = root or tk._default_root
    if root is None:
        return
    try:
        if not _PLAT.is_android():
            return
        tk_ = root.tk
        if tk_.call("info", "commands", "__pf_orig_toplevel"):
            return
        tk_.eval('rename toplevel __pf_orig_toplevel')
        tk_.eval(r"""
proc toplevel {args} {
    set w [uplevel 1 [list __pf_orig_toplevel {*}$args]]
    if {[string match ".__tk_*" $w]} {          ;# 原生对话框：交给 WM，把主窗先压下去
        catch {lift_main_away}
        bind $w <Destroy> +[list after 100 __pf_uncover_main]
    } else {
        catch {wm overrideredirect $w 1}         ;# 自绘对话框：无边框，新窗叠在主窗之上
        after idle [list __pf_center $w]
    }
    catch {__pf_dlg_open $w}                     ;# 冻结主窗重绘，别在下面一遍遍重画
    bind $w <Destroy> +[list catch [list __pf_dlg_close $w]]
    return $w
}
proc __pf_center {w} {                       ;# 无边框窗 WM 不会摆位置，自己居中到主窗
    if {![winfo exists $w] || ![info exists ::__pf_main]} {return}
    if {![winfo exists $::__pf_main]} {return}
    catch {update idletasks}
    set ww [winfo reqwidth $w]; set wh [winfo reqheight $w]
    set mx [winfo rootx $::__pf_main]; set my [winfo rooty $::__pf_main]
    set mw [winfo width $::__pf_main];  set mh [winfo height $::__pf_main]
    catch {wm geometry $w "+[expr {$mx + ($mw - $ww)/2}]+[expr {$my + ($mh - $wh)/2}]"}
}
proc lift_main_away {} {
    if {[info exists ::__pf_main] && [winfo exists $::__pf_main]} {
        catch {lower $::__pf_main}
    }
}
proc __pf_uncover_main {} {
    if {[info exists ::__pf_main] && [winfo exists $::__pf_main]} {
        catch {raise $::__pf_main}
    }
}
""")
        tk_.call("set", "::__pf_main", str(root))
        tk_.createcommand("__pf_dlg_open", getattr(root, "_dlg_open", lambda w: None))
        tk_.createcommand("__pf_dlg_close", getattr(root, "_dlg_close", lambda w: None))
    except Exception:
        pass


# 独立子进程里写 _MOTIF_WM_HINTS：类型必须是这个 atom 本身（xprop 只能写成 CARDINAL，
# xfwm4 不认），且要在 Tk 进程之外写才不会被 WM 在处理 map 时清掉。
_MOTIF_SNIPPET = r'''
import sys, ctypes, ctypes.util
wid = int(sys.argv[1], 16)
lib = ctypes.util.find_library("X11") or "libX11.so.6"
x11 = ctypes.CDLL(lib)
x11.XOpenDisplay.restype = ctypes.c_void_p
x11.XOpenDisplay.argtypes = [ctypes.c_char_p]
x11.XInternAtom.restype = ctypes.c_ulong
x11.XInternAtom.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int]
x11.XChangeProperty.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_ulong,
                                ctypes.c_int, ctypes.c_int, ctypes.POINTER(ctypes.c_long), ctypes.c_int]
x11.XFlush.argtypes = [ctypes.c_void_p]
x11.XCloseDisplay.argtypes = [ctypes.c_void_p]
x11.XQueryTree.argtypes = [ctypes.c_void_p, ctypes.c_ulong,
                           ctypes.POINTER(ctypes.c_ulong), ctypes.POINTER(ctypes.c_ulong),
                           ctypes.POINTER(ctypes.POINTER(ctypes.c_ulong)),
                           ctypes.POINTER(ctypes.c_uint)]
dpy = x11.XOpenDisplay(None)
if not dpy:
    sys.exit(1)
atom = x11.XInternAtom(dpy, b"_MOTIF_WM_HINTS", 0)
data = (ctypes.c_long * 5)(2, 0, 0, 0, 0)     # flags=DECORATIONS, decorations=0
# Tk 的 winfo_id() 给的是外层 wrapper，xfwm4 管的是另一个窗口（真正的 client），
# 层级不定，直接按窗口名在 root 树里找齐再逐个写，最保险。
targets = [wid]
try:
    import re, subprocess
    _out = subprocess.check_output(["xwininfo", "-root", "-tree"],
                                   stderr=subprocess.DEVNULL).decode("utf-8", "replace")
    for _m in re.finditer(r"(0x[0-9a-f]+)\s+\"(?:PhotoForge|psdstudio)", _out):
        _v = int(_m.group(1), 16)
        if _v not in targets:
            targets.append(_v)
except Exception:
    pass
for w in targets:
    x11.XChangeProperty(dpy, w, atom, atom, 32, 0, data, 5)
x11.XFlush(dpy)
x11.XCloseDisplay(dpy)
'''


KIND_CN = {"pixel": "像素", "group": "组", "type": "文字", "shape": "形状",
           "smartobject": "智能对象", "solidcolorfill": "纯色", "gradientfill": "渐变",
           "patternfill": "图案", "adjustment": "调整", "levels": "色阶", "brightnesscontrast": "亮度/对比度"}
NEW_MODES = {"RGB": "RGB", "灰度": "L", "CMYK": "CMYK", "Lab": "LAB"}


# ---------- 无界面可复用的核心操作 ----------

def make_document(mode="RGB", size=(1920, 1080), background="白"):
    psd = PSDImage.new(mode, tuple(size))
    color = {"白": (255, 255, 255, 255), "黑": (0, 0, 0, 255), "透明": (0, 0, 0, 0)}[background]
    img = Image.new("RGBA", tuple(size), color)
    layer = PixelLayer.frompil(img, psd, "bg")
    layer.name = {"白": "背景", "黑": "背景", "透明": "透明层"}[background]
    psd.append(layer)
    return psd


def import_image(psd, path, name=None):
    img = Image.open(path)
    img.load()
    img = img.convert("RGBA")
    left = max((psd.width - img.width) // 2, 0)
    top = max((psd.height - img.height) // 2, 0)
    layer = PixelLayer.frompil(img, psd, "import", top=top, left=left)
    layer.name = name or (os.path.splitext(os.path.basename(path))[0] or "置入层")
    psd.append(layer)
    return layer


def save_document(psd, path, backup=True, tab=None):
    """存盘。tab 给了就把路径 / 存储选区一起写进 PSD（PS 兼容写法）。"""
    tmp = path + ".tmp"
    _PS = None
    try:
        import psdpersist as _PS
    except Exception:
        _PS = None
    if _PS is not None and tab is not None:
        try:
            _PS.attach_paths(psd, tab)          # 路径 -> 图像资源块
        except Exception:
            pass
    psd.save(tmp)
    if _PS is not None and tab is not None:
        try:
            _PS.write_alphas(tmp, tab, psd)     # 存储选区 -> 额外 Alpha 通道
            from psd_tools.psd import PSD as _PSD   # 写完再读一遍，坏了就退回纯存盘
            with open(tmp, "rb") as _f:
                _PSD.read(_f)
        except Exception:
            try:
                psd.save(tmp)
            except Exception:
                pass
    if backup and os.path.exists(path):
        shutil.copy2(path, path + ".bak")
    os.replace(tmp, path)
    return path


def export_document(psd, path, quality=95):
    comp = psd.composite(force=True)
    if comp is None:
        raise ValueError("没有可导出的合成图")
    low = path.lower()
    if low.endswith((".jpg", ".jpeg")):
        comp.convert("RGB").save(path, quality=max(1, min(100, int(quality))))
    elif low.endswith(".pdf"):
        comp.convert("RGB").save(path, "PDF", resolution=150)
    elif low.endswith((".tif", ".tiff")):
        comp.save(path, compression="tiff_lzw")
    else:
        comp.save(path)
    return path


def print_document(psd, pdf_path, printer=None):
    comp = psd.composite(force=True)
    if comp is None:
        raise ValueError("没有可打印的合成图")
    comp.convert("RGB").save(pdf_path, "PDF", resolution=150)
    cmds = []
    if printer:
        cmds.append(["lp", "-d", printer, pdf_path])
    cmds.append(["lp", pdf_path])
    cmds.append(["termux-open", pdf_path])
    last = None
    for cmd in cmds:
        try:
            subprocess.run(cmd, check=True, capture_output=True, timeout=60)
            return cmd
        except Exception as e:
            last = e
    raise RuntimeError(f"打印通道均不可用：{last}")



COLOR_MODE_NAME = {0: "Bitmap", 1: "Grayscale", 2: "Indexed", 3: "RGB", 4: "CMYK",
                   7: "Multichannel", 8: "Duotone", 9: "Lab"}


def composite_safe(psd, force=False):
    """优先用 psd-tools 合成；它内部出错（如描边效果）时退到手动叠层。返回 (图, 错误)。"""
    err = None
    try:
        img = psd.composite(force=force)
        if img is not None:
            return img, None
    except Exception as e:
        err = e
    try:
        base = Image.new("RGBA", (psd.width, psd.height), (0, 0, 0, 0))

        def draw(layers):
            for layer in layers:
                if not layer.is_visible():
                    continue
                if layer.is_group():
                    draw(layer)
                    continue
                im = PI.layer_image(layer)
                if im is None:
                    continue
                base.alpha_composite(im.convert("RGBA"), (max(layer.left, 0), max(layer.top, 0)))

        draw(psd)
        return base, err
    except Exception as e2:
        return None, (err or e2)


# ---------- 单个文档标签页 ----------

class DocumentTab(ttk.Frame):
    def __init__(self, master, studio, psd, path=None):
        super().__init__(master)
        self.studio = studio
        self.psd = psd
        self.path = path
        self.dirty = path is None
        self.img = None
        self.arr = None
        self.photo = None
        self.scale = 1.0
        self.ox = self.oy = 0
        self.drag = None
        self.nodes = {}
        self.current = "全图"
        self.sel = None
        self.hist = None        # 历史记录（psdhistory 管）：状态列表
        self.hpos = 0           # 当前显示的状态下标
        self._pending = None    # 正在进行、还没落盘的动作名
        self.sel_drag = False
        self.sel_anchor = (0, 0)
        self.paint_points = None
        self.paint_layer = None
        self.styles = {}
        self.locks = {}
        self.masks = {}          # 路径 -> psdmask.Mask
        self.mask_edit = None    # 正在编辑蒙版的图层路径
        self.mask_edit_layer = None
        self._pix_gen = 0        # 像素/蒙版版本号，缩略图缓存靠它失效
        self._build()
        self.refresh()
        self.auto_fit = True
        try:
            self.canvas.bind("<Configure>", self._on_canvas_configure, add="+")
        except Exception:
            pass
        self.after(60, self.fit)

    @property
    def undo(self):
        """旧接口：可撤销的状态（(blob, path, dirty) 三元组，只读）。"""
        if not self.hist:
            return []
        return [(e["blob"], e["path"], e["dirty"])
                for e in self.hist[:self.hpos + 1]]

    @property
    def redo(self):
        """旧接口：可重做的状态（当前位置之后的那些）。"""
        if not self.hist:
            return []
        return [(e["blob"], e["path"], e["dirty"])
                for e in self.hist[self.hpos + 1:]]

    def _on_canvas_configure(self, _e=None):
        """窗口被最大化/还原/拖边时，若还处在“适合屏幕”状态就跟着重新适配。"""
        if not getattr(self, "auto_fit", False):
            return
        try:
            self.after_cancel(self._fit_job)
        except Exception:
            pass
        self._fit_job = self.after(90, self.fit)

    # -- UI
    def _build(self):
        bar = ttk.Frame(self)
        bar.pack(side="top", fill="x")
        self.lbl_doc = ttk.Label(bar, text="")
        self.lbl_doc.pack(side="left", padx=8, pady=3)
        self.lbl_zoom = ttk.Label(bar, text="—")
        self.lbl_zoom.pack(side="right", padx=8)

        body = ttk.Frame(self)
        body.pack(fill="both", expand=True)
        # 图层面板已交给 Studio 的停靠系统（切标签时重新指向当前文档），这里只留画布
        self.left = None
        self.panel = None
        self.tree = None

        self.canvas = tk.Canvas(body, bg="#1e1e1e", highlightthickness=0)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.canvas.bind("<Motion>", self.on_motion)
        self.canvas.bind("<ButtonPress-2>", self.start_drag)
        self.canvas.bind("<B2-Motion>", self.on_drag)
        self.canvas.bind("<ButtonRelease-2>", self.end_drag)
        self.canvas.bind("<Button-4>", lambda e: self.zoom(1.25, e.x, e.y))
        self.canvas.bind("<Button-5>", lambda e: self.zoom(0.8, e.x, e.y))
        self.canvas.bind("<Configure>", lambda e: self.render())
        self.canvas.configure(takefocus=True)
        self.canvas.bind("<Button-1>", lambda e: EDU.on_press(self, e))
        self.canvas.bind("<B1-Motion>", lambda e: EDU.on_motion_paint(self, e))
        self.canvas.bind("<ButtonRelease-1>", lambda e: EDU.on_release(self, e))
        self.canvas.bind("<Key-0>", lambda e: self.fit())
        self.canvas.bind("<Key-1>", lambda e: self.zoom(1.0 / max(self.scale, 1e-6)))
        self.canvas.bind("<Return>", lambda e: EDU.xform_commit(self))
        self.canvas.bind("<Escape>", self.on_escape)
        EDU.build_toolbar(self)

    def set_tool(self, tool):
        EDU.set_tool(self, tool)
        try:                      # 首选项 ▸ 工作区：记住上次使用的工具（下次开文档沿用）
            import psdconfig as _CFG
            if _CFG.get(None, "workspace.remember_tool", True):
                c = _CFG.active()
                _CFG.set(c, "workspace.last_tool", tool.get("id", ""))
                _CFG.save(c)
        except Exception:
            pass

    # -- 树
    def refresh(self):
        self.lbl_doc.configure(
            text=(f"画布 {self.psd.width}×{self.psd.height}  {self.psd.depth}bit  "
                  f"{self.psd.channels}ch  {COLOR_MODE_NAME.get(int(self.psd.color_mode), self.psd.color_mode)}")
        )
        self._paths = LAY.layer_paths(self.psd)
        if not hasattr(self, "panel") or self.panel is None:
            self.nodes = {"__doc__": None}
            self.load_source(None)
            return
        self.nodes = {}
        if self.panel is not None and self.studio._active_tab() is self:
            self.panel.tab = self
            self.panel.rebuild(self.psd, self._paths, self.styles, self.locks, self.nodes)
        self.load_source(None)

    def on_select(self, _=None):
        sel = self.tree.selection() if self.tree is not None else ()
        layer = self.nodes.get(sel[0]) if sel else None
        if layer is not None:
            self.load_source(layer)
            # 变换控件要跟着换图层重算包围盒
            self.after(80, lambda: self.winfo_exists() and EDU.refresh_transform_widget(self))
        try:
            self.studio.sync_context_tab(layer)
        except Exception:
            pass

    def on_double(self, _=None):
        sel = self.tree.selection() if self.tree is not None else ()
        if not sel:
            return
        layer = self.nodes.get(sel[0])
        if layer is None:
            return
        layer.visible = not layer.visible
        self.mark_dirty()
        self.refresh()

    # -- 渲染
    def load_source(self, layer):
        try:
            if layer is None:
                img = LAY.render(self.psd, self.styles, masks=self.masks)
                self.current = "全图（合成）"
            else:
                p = getattr(self, "_paths", {}).get(id(layer))
                st = self.styles.get(p) if p else None
                mk = (self.masks or {}).get(p) if p is not None else None
                if p and ((st and LAY.style_has_any(st)) or mk is not None):
                    img = LAY.render_layer(self.psd, p,
                                           st if (st and LAY.style_has_any(st)) else None,
                                           mask=mk)
                else:
                    img = layer.composite() if layer.is_group() else PI.layer_image(layer)
                self.current = layer.name
            if img is None:
                raise ValueError("该图层没有可渲染的像素")
            self.img = img.convert("RGBA")
            self.arr = np.array(self.img)
        except Exception as e:
            self.img = None
            self.arr = None
            self.studio.status(f"{self.current}：{e}")
        self.render()

    def _fix_startup_zoom(self):
        if not self.img or not getattr(self, "auto_fit", False):
            return
        if getattr(self, "scale", 1.0) < 0.9:
            self.fit()

    def fit(self, retry=True, tries=30):
        if not self.img:
            return
        cw = self.canvas.winfo_width()
        ch = self.canvas.winfo_height()
        if (cw < 80 or ch < 80) and retry and tries > 0:
            # 窗口还没 real 出来时宽度是 1（不是 0），轮询到布局完成再 fit，
            # 只重试一次的旧写法在 Xvfb 慢启动时会把画布算成 2%
            self.canvas.after(60, lambda: self.fit(True, tries - 1))
            return
        cw = cw if cw >= 80 else 800
        ch = ch if ch >= 80 else 600
        w, h = self.img.size
        self.scale = max(min(cw / w, ch / h, 8.0), MIN_SCALE)
        self.ox = (cw - int(w * self.scale)) // 2
        self.oy = (ch - int(h * self.scale)) // 2
        self.auto_fit = True
        self.render()

    def zoom(self, factor, mx=None, my=None):
        if not self.img:
            return
        mx = self.canvas.winfo_width() // 2 if mx is None else mx
        my = self.canvas.winfo_height() // 2 if my is None else my
        dx = (mx - self.ox) / self.scale
        dy = (my - self.oy) / self.scale
        self.auto_fit = False          # 手动缩放过，就别再自动适配
        self.scale = min(max(self.scale * factor, MIN_SCALE), MAX_SCALE)
        self.ox = int(mx - dx * self.scale)
        self.oy = int(my - dy * self.scale)
        self.render()

    def start_drag(self, e):
        self.auto_fit = False          # 手动平移过，保持住当前视图
        self.drag = (e.x, e.y, self.ox, self.oy)

    def on_drag(self, e):
        if self.drag:
            x0, y0, ox0, oy0 = self.drag
            self.ox = ox0 + e.x - x0
            self.oy = oy0 + e.y - y0
            self.render()

    def end_drag(self, _e):
        self.drag = None

    def render(self):
        if getattr(self.studio, "_frozen", False):      # 对话框开着：主窗保持原画面，不重绘
            return
        self.canvas.delete("all")
        self.lbl_zoom.configure(text=f"缩放 {self.scale*100:.0f}%")
        if not self.img:
            return
        w, h = self.img.size
        dw, dh = max(int(w * self.scale), 1), max(int(h * self.scale), 1)
        big = self.img.resize((dw, dh), Image.NEAREST)
        bg = checker((dw, dh)).convert("RGBA")
        big2 = big
        ov = self._mask_overlay(dw, dh)
        if ov is not None:
            big2 = Image.alpha_composite(big, ov)
        self.photo = ImageTk.PhotoImage(Image.alpha_composite(bg, big2))
        self.canvas.create_image(self.ox, self.oy, anchor="nw", image=self.photo)
        if getattr(self.studio, "_grid_on", False):     # 首选项 ▸ 参考线、网格和切片：网格
            self._draw_grid(dw, dh)
        EDU.redraw_selection(self)
        try:
            PM.redraw_overlays(self)
        except Exception:
            pass
        try:                        # 取样点 / 标尺 / 注释 / 计数 / 切片 / 路径 跟着重绘
            TKG.draw_annots(self)
        except Exception:
            pass
        if getattr(self, "xform", None):      # 变换控件要盖在选区蚂蚁线之上
            try:
                EDU._xform_draw(self)
            except Exception:
                pass

    def _mask_overlay(self, dw, dh):
        """蒙版编辑模式下给被遮住的区域铺一层红（rubylith），让黑白涂抹看得见。"""
        p = getattr(self, "mask_edit", None)
        if p is None:
            return None
        try:
            m = (self.masks or {}).get(p)
            if m is None or m.arr is None:
                return None
            a = m.alpha(self.psd)
            if a is None:
                return None
        except Exception:
            return None
        hidden = (a < 0.5)
        ov = np.zeros((self.psd.height, self.psd.width, 4), np.uint8)
        ov[hidden] = (230, 40, 40, 120)
        im = Image.fromarray(ov, "RGBA")
        if (im.width, im.height) != (dw, dh):
            im = im.resize((dw, dh), Image.NEAREST)
        return im

    def on_escape(self, _e=None):
        if getattr(self, "mask_edit", None) is not None:
            import psdlayers_ui as LUI
            LUI.exit_mask_edit(self, "已退出蒙版编辑")
            return "break"
        try:
            import psdedit_ui as EDU
            EDU.xform_cancel(self)
        except Exception:
            pass
        return None

    def _draw_grid(self, dw, dh):
        """按「网格线间隔」画一层灰线，只在画布区域内。"""
        st = self.studio
        step = max(2, int(getattr(st, "_grid_size", 50) * self.scale))
        ink = getattr(st, "_grid_ink", "#808080")
        x = self.ox
        while x <= self.ox + dw:
            self.canvas.create_line(x, self.oy, x, self.oy + dh, fill=ink,
                                    dash=(2, 4), tags="grid")
            x += step
        y = self.oy
        while y <= self.oy + dh:
            self.canvas.create_line(self.ox, y, self.ox + dw, y, fill=ink,
                                    dash=(2, 4), tags="grid")
            y += step

    def on_motion(self, e):
        if self.arr is None:
            return
        x = int((e.x - self.ox) / self.scale)
        y = int((e.y - self.oy) / self.scale)
        self._last_cursor = (x, y)          # 信息面板要读
        h, w = self.arr.shape[:2]
        if not (0 <= x < w and 0 <= y < h):
            self.studio.status(f"{self.current}  | 坐标 {x},{y} 越界")
            return
        r, g, b, a = (int(v) for v in self.arr[y, x])
        st = self.studio
        pos = f"{x},{y}"
        unit = getattr(st, "_unit", "像素")
        k = {"像素": 1.0, "英寸": 1 / 96.0, "厘米": 2.54 / 96.0, "毫米": 25.4 / 96.0}.get(unit, 1.0)
        if unit != "像素":
            pos = "%.2f,%.2f %s" % (x * k, y * k, unit)
        hexs = "  #%02X%02X%02X" % (r, g, b) if getattr(st, "_status_hex", True) else ""
        st.status(
            f"{self.current}  | {pos}  | RGBA({r},{g},{b},{a}){hexs}  "
            f"| 缩放 {self.scale*100:.0f}%"
        )

    # -- 状态
    def title(self):
        name = os.path.basename(self.path) if self.path else "未命名"
        return f"{name}{' *' if self.dirty else ''}"

    def mark_dirty(self):
        self.dirty = True
        self.studio.refresh_titles()

    # -- 文件动作
    def do_save(self, force_dialog=False):
        path = self.path
        if force_dialog or not path:
            path = filedialog.asksaveasfilename(
                initialfile=(os.path.basename(self.path) if self.path else "未命名.psd"),
                defaultextension=".psd",
                filetypes=[("Photoshop 文档", "*.psd *.psb"), ("全部", "*")],
            )
            if not path:
                return False
        try:
            save_document(self.psd, path, tab=self)
        except Exception as e:
            messagebox.showerror("保存失败", f"{type(e).__name__}: {e}")
            return False
        self.path = path
        self.dirty = False
        try:
            LAY.dump_styles(path, self.styles, self.locks)
        except Exception:
            pass
        try:
            import psdmask as _MK
            _MK.dump(path, self.masks)
        except Exception:
            pass
        self.studio.refresh_titles()
        self.studio.status(f"已保存 {path}")
        return True

    def do_export(self):
        fmt = CFG.get(self.cfg, "export.format", "PNG") or "PNG"
        ext = {"PNG": ".png", "JPEG": ".jpg", "TIFF": ".tif", "PDF": ".pdf"}.get(fmt, ".png")
        path = filedialog.asksaveasfilename(
            defaultextension=ext,
            filetypes=[("PNG", "*.png"), ("JPEG", "*.jpg"), ("TIFF", "*.tif"), ("PDF", "*.pdf"), ("全部", "*")],
            initialfile="export" + ext,
        )
        if not path:
            return False
        try:
            quality = int(CFG.get(self.cfg, "export.quality", 90) or 90)
            export_document(self.psd, path, quality=quality)
        except TypeError:
            export_document(self.psd, path)
        except Exception as e:
            messagebox.showerror("导出失败", f"{type(e).__name__}: {e}")
            return False
        self.studio.status(f"已导出 {path}")
        return True

    def do_import(self):
        path = filedialog.askopenfilename(
            filetypes=[("图片", "*.png *.jpg *.jpeg *.bmp *.gif *.webp *.tif *.tiff"), ("全部", "*")]
        )
        if not path:
            return False
        try:
            layer = import_image(self.psd, path)
        except Exception as e:
            messagebox.showerror("导入失败", f"{type(e).__name__}: {e}")
            return False
        self.mark_dirty()
        self.refresh()
        self.studio.status(f"已置入图层「{layer.name}」{layer.bbox}")
        return True

    def do_print(self):
        pdf = os.path.join(tempfile.gettempdir(), f"{self.title().replace(' *','')}.pdf")
        try:
            cmd = print_document(self.psd, pdf)
        except Exception as e:
            messagebox.showerror("打印失败", f"{e}\n已尝试生成 PDF：{pdf}")
            return False
        self.studio.status(f"打印通道：{' '.join(cmd)}，PDF 位于 {pdf}")
        return True


def checker(size, cell=None):
    cell = CHECKER if cell is None else int(cell)
    w, h = max(size[0], 1), max(size[1], 1)
    im = Image.new("RGB", (w, h), (58, 58, 58))
    tile_dark = Image.new("RGB", (cell, cell), (58, 58, 58))
    tile_light = Image.new("RGB", (cell, cell), (86, 86, 86))
    for y in range(0, h, cell):
        for x in range(0, w, cell):
            im.paste(tile_light if ((x // cell) + (y // cell)) % 2 == 0 else tile_dark, (x, y))
    return im


# ---------- 新建对话框 ----------

class NewDialog(_PD._Dlg):
    """新建项目：也做成主窗内的浮动块，不再另开窗口（开关都不会闪主窗）。"""

    def __init__(self, master):
        super().__init__(master, "新建项目", 500, 240)

    def _build(self):
        f = ttk.Frame(self.box, padding=12)
        f.pack(fill="both", expand=True)
        ttk.Label(f, text="宽度").grid(row=0, column=0, sticky="w", pady=4)
        self.e_w = ttk.Entry(f, width=12)
        self.e_w.insert(0, "1920")
        self.e_w.grid(row=0, column=1, pady=4)
        ttk.Label(f, text="高度").grid(row=0, column=2, sticky="w", padx=(12, 0))
        self.e_h = ttk.Entry(f, width=12)
        self.e_h.insert(0, "1080")
        self.e_h.grid(row=0, column=3, pady=4)

        ttk.Label(f, text="色彩模式").grid(row=1, column=0, sticky="w", pady=4)
        self.cb_mode = ttk.Combobox(f, values=list(NEW_MODES), state="readonly", width=10)
        self.cb_mode.set("RGB")
        self.cb_mode.grid(row=1, column=1, pady=4)

        ttk.Label(f, text="背景").grid(row=1, column=2, sticky="w", padx=(12, 0))
        self.cb_bg = ttk.Combobox(f, values=["白", "黑", "透明"], state="readonly", width=10)
        self.cb_bg.set("白")
        self.cb_bg.grid(row=1, column=3, pady=4)

        btns = ttk.Frame(f)
        btns.grid(row=2, column=0, columnspan=4, pady=(12, 0), sticky="e")
        ttk.Button(btns, text="取消", command=self._cancel).pack(side="right", padx=4)
        ttk.Button(btns, text="创建", command=self.ok).pack(side="right")

        self.box.after(30, lambda: (self.top.focus_force(), self.e_w.focus_set()))

    def ok(self):
        try:
            w = int(self.e_w.get())
            h = int(self.e_h.get())
            if not (1 <= w <= 300000 and 1 <= h <= 300000):
                raise ValueError("尺寸超出范围")
        except ValueError as e:
            messagebox.showerror("尺寸无效", str(e))
            return
        self.result = (NEW_MODES[self.cb_mode.get()], (w, h), self.cb_bg.get())
        self._close()


# ---------- 主窗口 ----------

class Studio(tk.Tk):
    def __init__(self):
        super().__init__()
        # 配置文件：主题/颜色/工具参数/窗口/最近文件，后面 quit_app 会写回
        self.cfg = CFG.load()
        self._cfg_ready = False
        CFG.register_custom_themes(self.cfg)      # 必须在 _menu() 之前，菜单要从 TAB_THEMES 取名字
        self._cfg_limits()
        self.title("PhotoForge")
        # 安卓/Termux：xfwm4 的框撤不掉（那边 libX11 的 XChangeProperty 会直接崩），
        # 只能走无边框窗口，只留自绘那条标题栏——就是以前的样子；
        # 桌面平台照旧交给 WM 管堆叠，再用 _MOTIF_WM_HINTS 把系统框撤掉。
        self.overrideredirect(True if _PLAT.is_android() else False)
        # 窗口化启动：留出桌面边距，可以随便拖，别一上来就铺满整屏
        _sw, _sh = self.winfo_screenwidth(), self.winfo_screenheight()
        _geo = CFG.get(self.cfg, "ui.geometry", "") if CFG.get(self.cfg, "ui.restore", True) else ""
        if _geo:
            try:
                self.geometry(_geo)          # 恢复上次的大小/位置
            except Exception:
                _geo = ""
        _wa = self._workarea()
        if CFG.get(self.cfg, "ui.maxed", False):
            _norm = CFG.get(self.cfg, "ui.geometry_norm", "") or ""
            if _norm:
                _geo = _norm            # 上次是最大化：先摆回普通尺寸，起来后自动最大化
        if _geo:
            try:                              # 上次的尺寸可能比现在的屏幕还大，夹回来
                _w = int(str(_geo).split("x")[0])
                _h = int(str(_geo).split("x")[1].split("+")[0])
                _x = int(str(_geo).split("+")[1])
                _y = int(str(_geo).split("+")[2])
                if _w >= _wa[2] - 8 and _h >= _wa[3] - 8:
                    # 上次「普通尺寸」其实已经是满屏：留一个真·普通尺寸，否则拖标题栏还原时还是满屏，看起来移不动
                    _w, _h = min(1280, max(_wa[2] - 120, 720)), min(860, max(_wa[3] - 100, 480))
                    _x, _y = _wa[0] + max((_wa[2] - _w) // 2, 0), _wa[1] + max((_wa[3] - _h) // 2, 0)
                _w = min(_w, _wa[2])
                _h = min(_h, _wa[3])
                _x = min(max(_x, _wa[0]), max(_wa[0], _wa[0] + _wa[2] - _w))
                _y = min(max(_y, _wa[1]), max(_wa[1], _wa[1] + _wa[3] - _h))
                self.geometry("%dx%d+%d+%d" % (_w, _h, _x, _y))
            except Exception:
                _geo = ""
        if not _geo:
            _w, _h = min(_wa[2] - 60, 1520), min(_wa[3] - 90, 920)   # 窗口化：别铺满整屏
            self.geometry("%dx%d+%d+%d" % (_w, _h,
                                           _wa[0] + (_wa[2] - _w) // 2,
                                           _wa[1] + max(24, (_wa[3] - _h) // 4)))
        # 先藏起来写好「不要装饰」再显出来：xfwm4 是在 map 那一刻读 _MOTIF_WM_HINTS
        # 决定挂不挂标题栏的，等它挂完再改，它会把属性清掉当没看见。
        # 启动画面：主窗先藏着，亮出启动卡，界面构建完再放主窗出来
        _splash_on = bool(CFG.get(self.cfg, "general.show_splash", True))
        try:
            self.withdraw()
            self.update_idletasks()
            self._strip_decor()
            if not _splash_on:
                self.deiconify()
        except Exception:
            pass
        self._splash_win = None
        if _splash_on:
            try:
                import psdsplash as SPL
                self._splash_win = SPL.Splash(self)
                self._splash_win.update()
                # 构建界面是阻塞的，先把进度推一小段，别让它一直停在 0%
                for _i in range(10):
                    self._splash_win.set_progress(0.02 + 0.012 * _i, "正在载入工作区…")
                    self.update()
            except Exception:
                self._splash_win = None
                try:
                    self.deiconify()
                except Exception:
                    pass
        self.bind("<Map>", self._on_map)
        if os.environ.get("PHOTOFORGE_DUMP"):
            self.after(1500, self._dump_layout)
            self.after(6000, self._dump_layout2)
        # overrideredirect 之后 WM 不再给这个窗口分键盘焦点，只能自己抢
        self.bind("<Button-1>", self._click_focus, add="+")
        self.after(400, self.grab_focus)
        self.after(650, self._strip_decor)   # 启动后再补一次：map 时 WM 可能已经先挂了框
        self.docs = []
        self._dlgs = set()      # 当前打开的对话框（有一个开着就冻结主窗重绘）
        self._frozen = False
        self.fg_hex = CFG.get(self.cfg, "canvas.fg", "#000000") or "#000000"
        self.bg_hex = CFG.get(self.cfg, "canvas.bg", "#FFFFFF") or "#FFFFFF"
        self.brushes = [dict(EDU.DEFAULT_BRUSH)]
        try:                                  # 上次从 ABR 载入的笔尖（整表覆盖，避免默认笔重复）
            _bp = os.path.expanduser(CFG.get(self.cfg, "plugins.brush_file", "~/.psdstudio_brushes.npz") or "~/.psdstudio_brushes.npz")
            if not CFG.get(self.cfg, "plugins.auto_load", True):
                raise RuntimeError("skip")
            if os.path.exists(_bp):
                import abrread as _AR
                _old = _AR.load_presets(_bp)
                if _old:
                    self.brushes = _old
        except Exception:
            pass
        self.brush_index = 0
        self.patterns = []
        self.pattern_index = 0
        self.clipboard = E.Clipboard()
        self.format_clip = None            # 格式刷：复制来的“格式”快照
        self.tool_opts = dict(CFG.get(self.cfg, "tools", {}) or {})   # 选项栏各工具参数（从配置恢复）
        self.brush_ov = {}           # 画笔参数临时覆盖（选项栏改的）
        self._menu()
        # 停靠工作区：面板和文档标签页都放这里面，由停靠管理器用 place 排版
        self.work = tk.Frame(self, bg="#1E1E1E", bd=0, highlightthickness=0)
        self.nb = OPT.DocTabs(self.work, OPT.DEFAULT_TAB_THEME)   # 自绘标签条（可画 Office 指示线）
        self.options = OPT.OptionsBar(self)      # 顶部选项栏（随工具变形）
        self.statusbar = ttk.Label(self, anchor="w", text="就绪", padding=(4, 3, 4, 8))
        self.statusbar.pack(side="bottom", fill="x")
        self.options.pack(side="top", fill="x")
        self.work.pack(fill="both", expand=True)

        # 面板自动停靠：工具 / 图层 / 信息 三块默认贴左，可拖到右、下，或甩出窗口当浮窗
        self.docks = DOCK.DockManager(self, self.work)
        _p = self.docks.add_panel("tools", "工具", 74, "left", compact=True)
        self.toolbox = TB.ToolBox(self, _p.body)       # 工具箱按 Photoshop 2022 排布
        try:
            self.toolbox.title.pack_forget()     # 自己的标题交给停靠条
        except Exception:
            pass
        self.toolbox.pack(fill="both", expand=True)
        _p = self.docks.add_panel("layers", "图层", 300, "left")
        _p.dock_height = 360        # 图层列表要够高，别被压成一两行
        self.layer_panel = LP.LayerPanel(_p.body, None, width=300)
        self.layer_panel.pack(fill="both", expand=True)
        _p = self.docks.add_panel("info", "信息", 250, "left")
        self.info_panel = DOCK.InfoPanel(_p.body, self)
        self.info_panel.pack(fill="both", expand=True)
        _p.dock_height = 110
        _p = self.docks.add_panel("paths", "路径", 250, "left")
        self.path_panel = PP.PathsPanel(_p.body, self)
        self.path_panel.pack(fill="both", expand=True)
        _p.dock_height = 170
        self.path_dock = _p
        _p = self.docks.add_panel("brushes", "画笔预设", 250, "left")
        self.brush_panel = BP.BrushPanel(_p.body, self)
        self.brush_panel.pack(fill="both", expand=True)
        _p.dock_height = 240
        self.brush_dock = _p
        _p = self.docks.add_panel("history", "历史记录", 250, "left")
        self.history_panel = HP.HistoryPanel(_p.body, self)
        self.history_panel.pack(fill="both", expand=True)
        _p.dock_height = 240
        self.history_dock = _p
        _p = self.docks.add_panel("channels", "通道", 250, "left")
        self.channel_panel = CP.ChannelsPanel(_p.body, self)
        self.channel_panel.pack(fill="both", expand=True)
        _p.dock_height = 210
        self.channel_dock = _p
        self.docks.restore()
        try:      # 图层/路径 固定并成底部一条带的一组标签页（Photoshop 的 图层/路径 页签）
            # 恢复出来的旧布局有时把两块各自堆在 bottom，几何算错会叠到屏幕外，
            # 这里强制归位：两者同组，只有一列，宽度吃满。
            self.docks.dock(self.docks.panels["layers"], "bottom")
            self.docks.dock(self.path_dock, "bottom",
                            self.docks.panels["layers"].group)
            self.docks.dock(self.brush_dock, "left")      # 画笔预设自成一列
            self.docks.dock(self.history_dock, "left",    # 历史记录并进画笔那一列的标签页
                            self.docks.panels["brushes"].group)
            self.docks.dock(self.channel_dock, "left",    # 通道并进同一列，按需要点页签切
                            self.docks.panels["brushes"].group)
        except Exception:
            pass
        try:      # 面板都注册完了，窗口 ▸ 面板 立刻按真实清单重建一次
            import psdmenus as MENU
            MENU.refresh_panel_menu(self)
        except Exception:
            pass
        try:      # 底部条带默认停在「图层」页（只改当前页，不额外触发一次重排）
            self.docks.activate("layers", relayout=False)
        except Exception:
            pass
        self.after(300, self.docks.relayout)     # 控件全部 pack 完再排一次，避免启动时用旧尺寸
        # 开机时窗口先小尺寸再最大化，_on_canvas_configure 可能用中间尺寸算出一个很小的缩放，
        # 结果画布缩成左上角一小块。布局稳定后再兜一次：缩放明显偏小就重新适配。
        self.after(900, self._fix_startup_zoom_studio)
        if __import__("os").environ.get("PF_DEBUG_DOCK"):
            def _dbg():
                d = self.docks
                print("ORDER", {z: [(p.key, p.group) for p in q] for z, q in d.order.items()})
                print("CELLS", {k: v for k, v in d._cells.items()})
                print("ACTIVE", d.active)
                print("TABS", list(d._tab_frames.keys()))
                print("PLACED", {p.key: (p.winfo_ismapped(), p.winfo_width(), p.winfo_height(), p.winfo_x(), p.winfo_y()) for p in d.panels.values()})
            self.after(1400, _dbg)
        self.bind("<Configure>", self.docks.on_studio_configure, add="+")
        # Word 式功能区：选项卡条 + 命令区，压在选项栏之上；菜单栏收起来
        self.ribbon = OPT.RibbonBar(self, self._menubar)
        self.ribbon.pack(side="top", fill="x", before=self.options)
        # 自绘标题栏（含快捷访问工具栏），压在最上面
        self.titlebar = OPT.TitleBar(self)
        self.titlebar.pack(side="top", fill="x", before=self.ribbon)
        self._splash_step(0.46, "正在装配界面…")
        # 窗口化启动，不是最大化：标题栏可拖、可双击切最大化
        self.titlebar._maxed = False
        try:
            self.titlebar.b_max.configure(text="□")
        except Exception:
            pass
        self.config(menu="")
        self.nb.bind("<<NotebookTabChanged>>", self._on_tab_changed)
        _tn = CFG.theme_name(self.cfg) or OPT.DEFAULT_TAB_THEME
        OPT.apply_tab_theme(self, _tn, note=False)
        self._cfg_ready = True            # 之后改主题就会自动落盘
        self.backstage = OPT.Backstage(self)      # 文件页：整窗覆盖，Word 那套逻辑
        self._keys()
        self._splash_step(0.64, "正在加载快捷键…")
        # 起来之后撤掉系统边框：普通窗口 + 无装饰，既不盖住别的应用也不出现双层标题栏
        self.after(500, self._strip_decor)
        self._make_grips()
        self._splash_step(0.80, "正在准备工作区…")
        if CFG.get(self.cfg, "ui.maxed", False):
            self.after(300, lambda: (not self.titlebar._maxed) and self.titlebar._toggle_max())
        self._apply_brightness()
        self._splash_step(0.90, "准备就绪")   # 真正的收尾放到 mainloop 前，见 main()
        if getattr(self, "_autosave_min", 0) > 0:
            self.after(self._autosave_min * 60000, self._autosave)
        self.after(1200, self._recover_notice)

    # ---------- 首选项真正落地的小动作 ----------
    def _splash_step(self, p, text=None):
        """构建过程中手动推一段进度（不跑主循环也能刷出画面）。"""
        win = getattr(self, "_splash_win", None)
        if win is None:
            return
        try:
            win.set_progress(p, text)
            self.update_idletasks()
        except Exception:
            pass

    def _finish_splash(self):
        """把启动卡进度推到 100%、淡出，然后主窗淡入并拿焦点。"""
        win = getattr(self, "_splash_win", None)
        if win is None:
            return

        def done():
            self._splash_win = None
            try:
                self.deiconify()
                self.update_idletasks()
            except Exception:
                pass
            self._fade_root_in()
            self.after(260, self.grab_focus)

        try:
            win.finish(done)
        except Exception:
            done()

    def _fade_root_in(self, a=0.0):
        """主窗淡入（有合成器时好看，没有就直接显示）。"""
        try:
            if a == 0.0:
                self.attributes("-alpha", 0.0)
            a = min(1.0, a + 0.1)
            self.attributes("-alpha", a)
            if a < 1.0:
                self.after(20, lambda: self._fade_root_in(a))
        except Exception:
            try:
                self.attributes("-alpha", 1.0)
            except Exception:
                pass

    def _apply_brightness(self):
        """界面亮度：深色时把功能区/选项卡/画布外围一起压暗，浅色恢复原主题。"""
        import psdoptions as OPT
        dark = CFG.get(self.cfg, "interface.brightness", "浅色") != "浅色"
        rb = getattr(self, "ribbon", None)
        base = OPT.TAB_THEMES.get(getattr(self, "tab_theme", OPT.DEFAULT_TAB_THEME)) or {}
        if dark:
            over = {"rib_frame": "#252526", "rib_strip": "#333337", "rib_hover": "#3E3E42",
                    "rib_tab_fg": "#D4D4D4", "rib_sel_bg": "#1F1F1F", "rib_sel_fg": "#FFFFFF",
                    "rib_hline": "#454545", "rib_sep": "#454545",
                    "rib_group_ink": "#A8A8A8", "note_bg": "#1E1E1E", "tab_bg": "#2D2D2D",
                    "tab_fg": "#CFCFCF", "sel_bg": "#1F1F1F", "sel_fg": "#FFFFFF",
                    # 文档标签条（自绘）也要压暗：漏了 bar_bg 就会「功能区黑了、标签条还是白的」
                    "bar_bg": "#1E1E1E", "hover_bg": "#3A3A3D", "divider": "#454545",
                    "file_tab": {"bg": "#2A2A2C", "fg": "#FFFFFF", "bold": False,
                                 "divider": "#454545"}}
        else:
            over = {k: base.get(k) for k in ("rib_frame", "rib_strip", "rib_hover", "rib_tab_fg",
                                             "rib_sel_bg", "rib_sel_fg", "rib_hline", "rib_sep",
                                             "rib_file", "rib_group_ink", "note_bg", "tab_bg",
                                             "tab_fg", "sel_bg", "sel_fg") if k in base}
        try:
            self.docks.apply_theme(dark)
        except Exception:
            pass
        try:                          # 图标跟着换墨色（透明底，靠控件底色衬）
            import psdicons as ICO
            ICO.set_theme(dark)
        except Exception:
            pass
        if dark:                      # 「文件」块是字典，只换底色，别把结构顶掉
            ft = dict(base.get("rib_file") or {"bg": "#2D4A6B", "fg": "#FFFFFF"})
            ft["bg"] = "#1B1B1C"
            ft["fg"] = "#FFFFFF"
            over["rib_file"] = ft
        pal = dict(base)              # 合并整套皮肤：深色只盖颜色，字号/高度/字体全保留
        pal.update(over)
        if rb is not None:
            try:
                rb.set_theme(pal)
            except Exception:
                pass
        nb = getattr(self, "nb", None)   # 自绘文档标签条也要换，不然功能区黑了它还是白的
        if nb is not None:
            try:
                nb.set_theme(pal)
            except Exception:
                pass
        try:
            st = ttk.Style(self)
            st.configure("TNotebook", background=pal.get("note_bg", "#F3F2F1"))
            st.configure("TNotebook.Tab", background=pal.get("tab_bg", "#E9E9E9"),
                         foreground=pal.get("tab_fg", "#1B1B1B"))
            st.map("TNotebook.Tab", background=[("selected", pal.get("sel_bg", "#FFFFFF"))],
                   foreground=[("selected", pal.get("sel_fg", "#000000"))])
        except Exception:
            pass
        try:
            self.configure(bg="#252526" if dark else "#F3F2F1")
            self.nb.configure(style="TNotebook")
        except Exception:
            pass
        sb = getattr(self, "statusbar", None)
        if sb is not None:
            try:
                sb.configure(bg="#1E1E1E" if dark else "#F3F2F1",
                             fg="#E6E6E6" if dark else "#3B3A39")
            except Exception:
                pass
        for attr in ("brush_panel", "history_panel"):
            pan = getattr(self, attr, None)
            if pan is not None:
                try:
                    pan.set_dark(dark)
                except Exception:
                    pass
        tb = getattr(self, "titlebar", None)   # 标题栏是自绘的，三颗窗口按钮也要跟着换色
        if tb is not None:
            try:
                tb.set_dark(dark)
            except Exception:
                pass
        self._flip_surfaces(dark)
        try:      # 文件面板（Backstage）另有一套写死配色
            bs = getattr(self, "backstage", None)
            if bs is not None:
                bs.set_dark(dark)
        except Exception:
            pass
        try:      # 工具箱的线条图标自己一套墨色，单独通知
            import psdtoolbox as TB
            TB.set_theme_dark(dark)
            if hasattr(self, "toolbox"):
                self.toolbox.repaint_all()
        except Exception:
            pass

    DMAP = {"#FFFFFF": "#333337", "#F3F2F1": "#252526", "#F2F2F2": "#2D2D30",
            "#FAFAFA": "#252526", "#FBFBFB": "#252526", "#F4F4F4": "#2D2D30",
            "#EDEBE9": "#3E3E42", "#E9E9E9": "#3E3E42", "#E1DFDD": "#454545",
            "#CFCFCF": "#5A5A5A", "#ECECEC": "#333337", "#F3F3F3": "#2D2D30"}

    def _flip_surfaces(self, dark):
        """把面板里的浅色底统一翻成深色（按实际 RGB 匹配，颜色名/大小写都能对上）；
        每个控件第一次翻时记下原色，回浅色时原样还原。"""
        if not hasattr(self, "_surf_cache"):
            self._surf_cache = {}
        if not hasattr(self, "_dmap_rgb"):
            self._dmap_rgb = {}
            for k, v in self.DMAP.items():
                try:
                    self._dmap_rgb[self.winfo_rgb(k)] = v
                except Exception:
                    pass
        fg_light = set()
        for c in ("#1F1F1F", "#000000", "#323130", "#3B3A39", "#605E5C", "#8A8886", "#333333"):
            try:
                fg_light.add(self.winfo_rgb(c))
            except Exception:
                pass

        def walk(w, depth=0):
            if depth > 9:
                return
            for ch in w.winfo_children():
                try:
                    # 独立窗口（启动卡、对话框、浮动面板）有自己的配色，别被整窗翻色带走
                    if isinstance(ch, (tk.Toplevel, tk.Tk)):
                        continue
                    cls = ch.winfo_class()
                except Exception:
                    continue
                if cls in ("Canvas", "Frame", "Label", "Button"):
                    key = str(ch)
                    try:
                        bg = str(ch.cget("bg"))
                        rgb = tuple(ch.winfo_rgb(bg))
                        if rgb in self._dmap_rgb:
                            if key + ":bg" not in self._surf_cache:
                                self._surf_cache[key + ":bg"] = bg
                            ch.configure(bg=self._dmap_rgb[rgb] if dark else self._surf_cache[key + ":bg"])
                    except Exception:
                        pass
                    if cls in ("Label", "Button"):
                        try:
                            fg = str(ch.cget("fg"))
                            if tuple(ch.winfo_rgb(fg)) in fg_light:
                                if key + ":fg" not in self._surf_cache:
                                    self._surf_cache[key + ":fg"] = fg
                                ch.configure(fg="#E8E8E8" if dark else self._surf_cache[key + ":fg"])
                        except Exception:
                            pass
                walk(ch, depth + 1)

        try:
            walk(self)
        except Exception:
            pass

    def _scratch_dir(self):
        d = CFG.get(self.cfg, "scratch.dir", "") or os.path.join(CFG.home_dir(), "recover")
        try:
            os.makedirs(d, exist_ok=True)
        except Exception:
            d = os.path.join(CFG.home_dir(), "recover")
            os.makedirs(d, exist_ok=True)
        return d

    def _autosave(self):
        """文件处理 ▸ 自动恢复：按间隔把有改动的文档另存到暂存盘目录。"""
        try:
            if CFG.get(self.cfg, "files.auto_recover", True):
                d = self._scratch_dir()
                for tab in self.docs:
                    if not getattr(tab, "dirty", False):
                        continue
                    nm = os.path.splitext(os.path.basename(tab.path or "untitled.psd"))[0]
                    dst = os.path.join(d, nm + ".恢复.psd")
                    try:
                        tab.psd.save(dst)
                        try:
                            os.chmod(dst, 0o644)
                        except Exception:
                            pass
                    except Exception:
                        pass
                self.status("已写入自动恢复文件")
        except Exception:
            pass
        finally:
            if getattr(self, "_autosave_min", 0) > 0:
                self.after(self._autosave_min * 60000, self._autosave)

    def _recover_notice(self):
        try:
            d = self._scratch_dir()
            files = [f for f in os.listdir(d) if f.endswith(".恢复.psd")]
        except Exception:
            return
        if files:
            self.status(f"暂存盘里有 {len(files)} 个自动恢复文件：{d}")

    def _make_grips(self):
        """无边框窗口自己补八个方向的拖边手柄（不然只能最大化、不能拉大小）。"""
        G = 4
        grips = [
            ("n",  dict(relx=0.0, rely=0.0, relwidth=1.0, height=G), "sb_v_double_arrow", "n"),
            ("s",  dict(relx=0.0, rely=1.0, relwidth=1.0, height=G, anchor="sw"), "sb_v_double_arrow", "s"),
            ("w",  dict(relx=0.0, rely=0.0, width=G, relheight=1.0), "sb_h_double_arrow", "w"),
            ("e",  dict(relx=1.0, rely=0.0, width=G, relheight=1.0, anchor="ne"), "sb_h_double_arrow", "e"),
            ("nw", dict(relx=0.0, rely=0.0, width=8, height=8), "top_left_corner", "nw"),
            ("ne", dict(relx=1.0, rely=0.0, width=8, height=8, anchor="ne"), "top_right_corner", "ne"),
            ("sw", dict(relx=0.0, rely=1.0, width=8, height=8, anchor="sw"), "bottom_left_corner", "sw"),
            ("se", dict(relx=1.0, rely=1.0, width=8, height=8, anchor="se"), "bottom_right_corner", "se"),
        ]
        self._grips = []
        for idx, (name, place_kw, cur, side) in enumerate(grips):
            f = tk.Frame(self, bg="#101010", cursor=cur, takefocus=0)
            f._place_kw = dict(place_kw)
            f.place(**place_kw)
            f.bind("<ButtonPress-1>", lambda e, sd=side: self._grip_press(e, sd))
            f.bind("<B1-Motion>", self._grip_motion)
            f.bind("<ButtonRelease-1>", self._grip_release)
            f.lift()
            self._grips.append(f)

    def _make_grips_show(self, on):
        for f in getattr(self, "_grips", []):
            try:
                if on:
                    f.place(**f._place_kw)
                    f.lift()
                else:
                    f.place_forget()
            except Exception:
                pass

    def _grip_press(self, e, side):
        self._grip = (e.x_root, e.y_root, self.winfo_x(), self.winfo_y(),
                      self.winfo_width(), self.winfo_height(), side)

    def _grip_motion(self, e):
        g = getattr(self, "_grip", None)
        if not g:
            return
        x0, y0, wx, wy, ww, wh, side = g
        dx, dy = e.x_root - x0, e.y_root - y0
        mx, my = 720, 480                     # 最小尺寸
        wa = self._workarea()
        nx, ny, nw, nh = wx, wy, ww, wh
        if "e" in side:
            nw = max(mx, min(ww + dx, wa[0] + wa[2] - wx))
        if "w" in side:
            nw = max(mx, ww - dx)
            nx = wx + (ww - nw)
        if "s" in side:
            nh = max(my, min(wh + dy, wa[1] + wa[3] - wy))
        if "n" in side:
            nh = max(my, wh - dy)
            ny = wy + (wh - nh)
        self.geometry("%dx%d+%d+%d" % (int(nw), int(nh), int(nx), int(ny)))

    def _grip_release(self, _e=None):
        self._grip = None

    def _workarea(self):
        """可用工作区（去掉上/下面板、任务栏的那种）。读不到就退回整屏。"""
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        if not _PLAT.has_x_tools():
            return 0, 0, sw, sh
        try:
            out = subprocess.run(["xprop", "-root", "_NET_WORKAREA"], capture_output=True,
                                 text=True, timeout=2).stdout
            if "=" in out:
                nums = []
                for tok in out.split("=", 1)[1].replace(",", " ").split():
                    try:
                        nums.append(int(tok))
                    except ValueError:
                        pass
                if len(nums) >= 4 and nums[2] > 120 and nums[3] > 120:
                    return nums[0], nums[1], nums[2], nums[3]
        except Exception:
            pass
        return 0, 0, sw, sh

    def _cfg_limits(self):
        """启动时把配置里真正影响运行的几项套上（撤销上限 / 棋盘格 / 绘画光标）。"""
        global CHECKER
        try:
            import psdedit_ui as EDU
            EDU.UNDO_MAX = max(1, int(CFG.get(self.cfg, "history.undo_steps", EDU.UNDO_MAX)))
            EDU.UNDO_BYTES = max(16, int(CFG.get(self.cfg, "history.undo_mb", 240))) * 1024 * 1024
            paint = CFG.get(self.cfg, "cursors.paint", "默认（方块）")
            cur = "crosshair" if "十字" in paint else "dotbox"
            EDU.PAINT_CURSOR.update({"brush": cur, "eraser": cur, "stamp": cur})
        except Exception:
            pass
        try:
            CHECKER = max(2, int(CFG.get(self.cfg, "transparency.checker", CHECKER)))
        except Exception:
            pass
        try:
            import psdoptions as _OPT
            _OPT.RibbonBar.ROW_H = 2 if CFG.get(self.cfg, "workspace.panel_style", "标准") == "紧凑" else 3
        except Exception:
            pass
        self._notify_on = bool(CFG.get(self.cfg, "notify.enabled", True))
        self._status_ms = int(CFG.get(self.cfg, "notify.timeout_ms", 3000) or 0)
        self._status_hex = bool(CFG.get(self.cfg, "interface.status_hex", True))
        self._unit = CFG.get(self.cfg, "units.ruler", "像素")
        self._grid_on = bool(CFG.get(self.cfg, "guides.show", False))
        self._grid_size = int(CFG.get(self.cfg, "guides.grid_size", 50) or 50)
        self._grid_ink = CFG.get(self.cfg, "guides.grid_color", "#808080")
        self._autosave_min = int(CFG.get(self.cfg, "files.autosave_min", 0) or 0)

    def _click_focus(self, e=None):
        """点窗口任意处把键盘抢回来，但别把焦点从文字输入框里夺走。"""
        w = self.focus_get()
        if isinstance(w, (tk.Entry, tk.Text)) and w.winfo_exists():
            return
        self.grab_focus()

    def _dlg_open(self, w):
        """对话框打开：主窗先别重绘（用户要求子窗弹出时主窗保持原样、不刷新）。"""
        try:
            name = str(w)
            self._dlgs.discard(name)
            self._dlgs.add(name)
            self._frozen = True
        except Exception:
            pass

    def _dlg_close(self, w):
        """对话框关掉：解冻并把主窗重画一次。"""
        try:
            self._dlgs.discard(str(w))
            if not self._dlgs:
                self._frozen = False
                for t in getattr(self, "docs", []):
                    try:
                        t.render()
                    except Exception:
                        pass
        except Exception:
            pass


    def _dump_layout2(self):
        """第二次转储（窗口最大化、布局稳定后），覆盖写同一文件并加标记。"""
        try:
            self._dump_layout()
            p = os.path.expanduser("~/pf_layout.txt")
            data = open(p).read()
            open(p, "w").write("== settled ==\n" + data)
        except Exception:
            pass

    def _dump_layout(self):
        """调试：把停靠面板与文档区的实际几何写进 ~/pf_layout.txt。"""
        try:
            rows = []
            rows.append("studio %dx%d" % (self.winfo_width(), self.winfo_height()))
            try:
                rows.append("work %dx%d" % (self.docks.work.winfo_width(), self.docks.work.winfo_height()))
                rows.append("dbg %r" % (getattr(self.docks, "_dbg", None),))
            except Exception:
                pass
            nb = getattr(self, "nb", None)
            if nb is not None:
                rows.append("nb %d %d %d %d" % (nb.winfo_x(), nb.winfo_y(),
                                                nb.winfo_width(), nb.winfo_height()))
            dm = getattr(self, "docks", None)
            if dm is not None:
                for k, p in dm.panels.items():
                    if p.floating or p.hidden:
                        continue
                    rows.append("panel %s %s %d %d %d %d collapsed=%s"
                                % (p.key, p.zone, p.winfo_x(), p.winfo_y(),
                                   p.winfo_width(), p.winfo_height(), p.collapsed))
            with open(os.path.expanduser("~/pf_layout.txt"), "w") as f:
                f.write("\n".join(rows) + "\n")
        except Exception as e:
            print("dump failed: %r" % (e,), file=sys.stderr)

    def set_drag_freeze(self, on):
        """拖标题栏期间把画布图像先藏起来：Expose 重绘只要刷空白，拖起来就不会一路拖影。"""
        for t in getattr(self, "docs", []):
            try:
                c = t.canvas
                for i in c.find_all():
                    if c.type(i) == "image":
                        c.itemconfigure(i, state="hidden" if on else "normal")
                if not on:
                    t.render()
            except Exception:
                pass

    def dump_buttons(self):
        """调试用：把当前界面里所有 Button 的绝对坐标写进 ~/btns.txt。
        格式：文字<TAB>x<TAB>y<TAB>宽<TAB>高<TAB>中心x<TAB>中心y（屏幕坐标系）。"""
        import tkinter as tk
        rows = []

        def walk(w):
            for c in w.winfo_children():
                if isinstance(c, tk.Button):
                    try:
                        rows.append((c.cget("text"), c.winfo_rootx(), c.winfo_rooty(),
                                     c.winfo_width(), c.winfo_height(),
                                     str(c.cget("command"))[:60], str(c.cget("state")), getattr(c, "_psd_idx", -1)))
                    except Exception:
                        pass
                try:
                    walk(c)
                except Exception:
                    pass

        walk(self)
        try:
            with open(os.path.expanduser("~/btns.txt"), "w") as f:
                for t, x, y, wd, ht, cmd, st, ix in rows:
                    f.write("%s\t%d\t%d\t%d\t%d\t%d\t%d\t%s\t%s\t%s\n"
                            % (t, x, y, wd, ht, x + wd // 2, y + ht // 2, cmd, st, ix))
        except Exception:
            pass
        try:
            self.status("按钮坐标已写入 ~/btns.txt（%d 个）" % len(rows))
        except Exception:
            pass

    def grab_focus(self):
        """无边框窗口拿键盘焦点。

        以前是直接在 Tk 进程里 ctypes 调 XSetInputFocus——窗口还没 map 出去时会报
        BadMatch，Xlib 默认错误处理直接 abort 整个进程（安卓上就是启动即崩）。
        Xvfb/xfwm4 在的机器上窗口也未必立刻 viewable，所以改成：Tk 自己 focus_force，
        外加一个独立子进程调 xdotool windowfocus（有就试，没有就算了）。"""
        try:
            self.focus_force()
        except Exception:
            pass
        if not self.overrideredirect():
            return
        wid = None
        try:
            wid = self.winfo_id()
        except Exception:
            return
        if not wid:
            return
        for ms in (700, 1600):
            self.after(ms, lambda: self._x_focus(wid))

    def _x_focus(self, wid=None):
        """子进程里给窗口上焦点，失败无副作用（xdotool 没装就只靠 Tk 的 focus_force）。"""
        try:
            wid = wid or self.winfo_id()
        except Exception:
            return
        if not wid or (os.environ.get("PHOTOFORGE_NO_XFOCUS") == "1"):
            return
        try:                              # 窗口还在路上就别急着开子进程
            if not self.winfo_viewable():
                return
        except Exception:
            return
        exe = _PLAT.which("xdotool")
        if not exe:
            return
        try:
            subprocess.Popen([exe, "windowfocus", "--sync", hex(wid)],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             env=dict(os.environ, DISPLAY=os.environ.get("DISPLAY", ":0")))
        except Exception:
            pass

    def _strip_decor(self, e=None):
        """普通窗口 + 去掉 WM 边框。

        既让窗口回到 WM 的堆叠秩序里（不再像 override-redirect 那样永远压在所有
        窗口上面），又不会出现「系统标题栏 + 自绘标题栏」两层。_MOTIF_WM_HINTS 的
        decorations 位设 0，xfwm4 收到 PropertyNotify 就自己重算边框。

        注意类型：xfwm4 只认 property type == `_MOTIF_WM_HINTS` 的那份；xprop 只能
        写成 CARDINAL，它就不理。这里直接走 libX11 的 XChangeProperty 自己写。"""
        if self.overrideredirect():
            return                       # 无边框窗口本来就没有系统标题栏
        if not _PLAT.has_x11_libs():
            return
        try:
            wid = self.winfo_id()          # 必须写 client window：xfwm4 读的是它，不是外框
        except Exception:
            return
        # 实测：在 Tk 自己的进程里用 ctypes 写这份属性，xfwm4 会在处理 map 时把属性清掉；
        # 换成一个独立 python 子进程去写就稳定生效（同一个 display、同一个 window id）。
        exe = _PLAT.python_exe()
        if not exe:
            return
        try:
            subprocess.Popen([exe, "-c", _MOTIF_SNIPPET, hex(wid)],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             env=dict(os.environ,
                                      DISPLAY=os.environ.get("DISPLAY", ":0")))
        except Exception:
            pass

    def _on_map(self, e=None):
        """map 之后把系统装饰再撤一次（最小化/还原时 WM 会重新加上）。"""
        if e is not None and e.widget is not self:
            return
        for ms in (30, 260, 900, 2000, 4000):   # WM 会在 map 后才挂框，多补几次最稳
            self.after(ms, self._strip_decor)

    def refresh_paths(self):
        """路径面板跟着当前文档刷新（钢笔改完、换页签、删除路径后都走这里）。"""
        panel = getattr(self, "path_panel", None)
        if panel is not None:
            panel.refresh()

    def _on_tab_changed(self, e=None):
        try:
            PM.refresh_window_docs(self)
        except Exception:
            pass
        try:
            self.refresh_paths()
        except Exception:
            pass
        self.update_caption()
        try:
            self.sync_context_tab(None)
        except Exception:
            pass
        self._attach_layers(self._active_tab())

    # ---------- 面板停靠：图层面板跟着当前文档 ----------
    def _active_tab(self):
        try:
            cur = getattr(self.nb, "_cur", None)
            if cur in self.docs:
                return cur
        except Exception:
            pass
        return self.docs[-1] if getattr(self, "docs", None) else None

    def _attach_layers(self, tab=None):
        lp = getattr(self, "layer_panel", None)
        if lp is None:
            return
        tab = tab if tab is not None else self._active_tab()
        if tab is None:
            lp.tab = None
            return
        if getattr(lp, "tab", None) is tab:
            return
        lp.tab = tab
        lp._sel = None
        lp._sel_path = None
        tab.panel = lp
        tab.tree = lp
        try:
            if not hasattr(tab, "_paths"):
                tab._paths = LAY.layer_paths(tab.psd)
            lp.rebuild(tab.psd, tab._paths, tab.styles, tab.locks, tab.nodes)
        except Exception:
            pass

    # -- 图形工具（上下文选项卡）
    def _ctx_layer(self):
        try:
            tab = self.current()
            sel = tab.tree.selection() if tab is not None else ()
            return (tab, tab.nodes.get(sel[0])) if sel else (tab, None)
        except Exception:
            return (None, None)

    def _ctx_style(self):
        tab, _ = self._ctx_layer()
        if tab is None:
            return None, None
        st = dict(getattr(tab, "text_style", {}) or {})
        tab.text_style = st
        return tab, st

    def ctx_flag(self, key, name):
        tab, st = self._ctx_style()
        if tab is None:
            return
        st[key] = not st.get(key, False)
        self.status(f"图形工具 · {name} → {'开' if st[key] else '关'}")

    def ctx_pick_font(self):
        tab, st = self._ctx_style()
        if tab is None:
            return
        cur = st.get("font", "思源黑体")
        v = simpledialog.askstring("字体", "字体名称：", initialvalue=cur, parent=self)
        if v:
            st["font"] = v
            self.status(f"图形工具 · 字体 → {v}")

    def ctx_pick_size(self):
        tab, st = self._ctx_style()
        if tab is None:
            return
        v = simpledialog.askinteger("字号", "字号（磅）：", initialvalue=int(st.get("size", 24)),
                                    minvalue=1, maxvalue=1600, parent=self)
        if v:
            st["size"] = v
            self.status(f"图形工具 · 字号 → {v} 磅")

    def ctx_pick_color(self):
        tab, st = self._ctx_style()
        if tab is None:
            return
        rgb, val = colorchooser.askcolor(color=st.get("color", "#000000"), title="字体颜色")
        if val:
            st["color"] = val.upper()
            self.status(f"图形工具 · 字体颜色 → {val.upper()}")

    def _ctx_tabs(self):
        f, b = "font", "bold"
        text_tab = [
            [("字体", "font", self.ctx_pick_font), ("字号", "fontsize", self.ctx_pick_size),
             ("加粗", b, lambda: self.ctx_flag("bold", "加粗")),
             ("斜体", "italic", lambda: self.ctx_flag("italic", "斜体")),
             ("下划线", "underline", lambda: self.ctx_flag("underline", "下划线"))],
            [("左对齐", "alignleft", lambda: self.ctx_flag("align_left", "左对齐")),
             ("居中", "alignc", lambda: self.ctx_flag("align_center", "居中")),
             ("右对齐", "alignr", lambda: self.ctx_flag("align_right", "右对齐")),
             ("两端对齐", "align", lambda: self.ctx_flag("align_justify", "两端对齐"))],
            [("字体颜色", "colorA", self.ctx_pick_color),
             ("清除格式", "eraser", lambda: self.ctx_flag("clear", "清除格式")),
             ("字距", "percent", lambda: self.ctx_flag("tracking", "字距"))],
        ]
        fmt_tab = [
            [("轮廓", "outline", lambda: self.ctx_flag("outline", "轮廓")),
             ("形状填充", "fill", lambda: self.ctx_flag("fill", "形状填充")),
             ("形状效果", "effects", lambda: self.ctx_flag("effects", "形状效果"))],
            [("阴影", "shadow", lambda: self.ctx_flag("shadow", "阴影")),
             ("文字环绕", "wrap", lambda: self.ctx_flag("wrap", "文字环绕")),
             ("转换为形状", "transform", lambda: self.ctx_flag("to_shape", "转换为形状"))],
            [("位置", "align", lambda: self.ctx_flag("position", "位置")),
             ("旋转", "rotate", lambda: self.ctx_flag("rotate", "旋转")),
             ("组合", "merge", lambda: self.ctx_flag("group", "组合"))],
        ]
        return [("文本", text_tab), ("格式", fmt_tab)]

    def sync_context_tab(self, layer=None):
        """选中文字图层（或切到文字工具）时，功能区右侧出现「图形工具 ▸ 文本/格式」。"""
        kind = getattr(layer, "kind", None) if layer is not None else None
        tool = ""
        try:
            t = self.toolbox.current_tool()
            tool = (t.get("cn") or "") if isinstance(t, dict) else str(t)
        except Exception:
            pass
        if kind == "type" or "文字" in tool:
            self.ribbon.show_context("图形工具", self._ctx_tabs())
        else:
            self.ribbon.hide_context()

    def update_caption(self):
        try:
            tab = self.current()
            name = tab.title() if tab else None
        except Exception:
            name = None
        try:
            self.titlebar.set_caption(name)
            self.titlebar._doc = name
        except Exception:
            pass

    def _menu(self):
        bar = tk.Menu(self)
        filem = tk.Menu(bar, tearoff=0)
        filem.add_command(label="新建项目…", accelerator="Ctrl+N", command=self.new_document)
        filem.add_command(label="打开项目…", accelerator="Ctrl+O", command=self.open_document)
        filem.add_separator()
        filem.add_command(label="关闭当前选项卡", accelerator="Ctrl+W", command=self.close_current)
        filem.add_command(label="关闭全部", accelerator="Ctrl+Shift+W", command=self.close_all)
        filem.add_separator()
        filem.add_command(label="保存", accelerator="Ctrl+S", command=self.save_current)
        filem.add_command(label="全部保存", accelerator="Ctrl+Alt+S", command=self.save_all)
        filem.add_command(label="另存为…", accelerator="Ctrl+Shift+S", command=lambda: self.save_current(as_new=True))
        filem.add_separator()
        filem.add_command(label="导入…", accelerator="Ctrl+I", command=self.import_current)
        filem.add_command(label="导出…", accelerator="Ctrl+E", command=self.export_current)
        filem.add_separator()
        filem.add_command(label="打印…", accelerator="Ctrl+P", command=self.print_current)
        filem.add_separator()
        filem.add_command(label="退出", accelerator="Ctrl+Q", command=self.quit_app)
        bar.add_cascade(label="文件", menu=filem)
        EDU.build_edit_menu(self, bar)
        PIU.build_image_menu(self, bar)
        LUI.build_layer_menu(self, bar)
        PM.build_select_menu(self, bar)     # 选择
        PM.build_view_menu(self, bar)       # 视图
        PSF.build_filter_menu(self, bar)    # 滤镜（PSDem 加载器）
        PM.build_tools_menu(self, bar)      # 工具
        PM.build_window_menu(self, bar)     # 窗口
        self._menubar = bar                 # Backstage 关掉时要还原菜单栏
        self.config(menu=bar)

    # -- 编辑相关状态
    def choose_color(self, which):
        cur = self.fg_hex if which == "fg" else self.bg_hex
        rgb, val = colorchooser.askcolor(color=cur, title="选择前景色" if which == "fg" else "选择背景色")
        if not val:
            return
        if which == "fg":
            self.fg_hex = val.upper()
        else:
            self.bg_hex = val.upper()
        self.refresh_swatches()
        self.status(f"{'前景' if which == 'fg' else '背景'}色 → {val.upper()}")

    def swap_colors(self):
        self.fg_hex, self.bg_hex = self.bg_hex, self.fg_hex
        self.refresh_swatches()
        self.status(f"交换颜色：前景 {self.fg_hex} 背景 {self.bg_hex}")

    def default_colors(self):
        self.fg_hex, self.bg_hex = "#000000", "#FFFFFF"
        self.refresh_swatches()
        self.status("已恢复默认黑/白")

    def refresh_swatches(self):
        for tab in self.docs:
            try:
                tab.sw_fg.configure(bg=self.fg_hex)
                tab.sw_bg.configure(bg=self.bg_hex)
            except Exception:
                pass

    def current_brush(self):
        b = dict(self.brushes[max(0, min(self.brush_index, len(self.brushes) - 1))])
        b.update(getattr(self, "brush_ov", {}) or {})     # 选项栏改过的参数优先
        return b

    def refresh_options(self):
        try:
            self.options.sync()
        except Exception:
            pass

    def refresh_brush_label(self):
        b = self.current_brush()
        text = f"画笔 {b['name']}  {int(b['size'])}px  硬度 {int(b['hardness']*100)}%"
        for tab in self.docs:
            try:
                tab.lbl_brush.configure(text=text)
            except Exception:
                pass
        bp = getattr(self, "brush_panel", None)     # 画笔预设面板跟着刷新选中态
        if bp is not None:
            try:
                bp.reload()
            except Exception:
                pass

    def current_pattern_name(self):
        if not self.patterns:
            return "（无）"
        return self.patterns[max(0, min(self.pattern_index, len(self.patterns) - 1))]["name"]

    def pattern_image_by_name(self, name):
        for p in self.patterns:
            if p["name"] == name:
                return p["image"]
        return None

    def current_pattern_image(self):
        if not self.patterns:
            return None
        return self.patterns[max(0, min(self.pattern_index, len(self.patterns) - 1))]["image"]

    def _keys(self):
        binds = {
            "<Control-n>": self.new_document, "<Control-o>": self.open_document,
            "<Control-w>": self.close_current, "<Control-Shift-w>": self.close_all,
            "<Control-s>": self.save_current, "<Control-Alt-s>": self.save_all,
            "<Control-Shift-s>": lambda: self.save_current(as_new=True),
            "<Control-i>": self.import_current, "<Control-e>": self.export_current,
            "<Control-p>": self.print_current, "<Control-q>": self.quit_app,

        }
        for k, v in binds.items():
            self.bind_all(k, lambda e, f=v: (f(), "break")[1])

        def _guard(fn):
            def go(e=None):
                w = self.focus_get()
                if isinstance(w, (tk.Entry, ttk.Entry, tk.Text, ttk.Combobox, ttk.Spinbox)):
                    return None
                fn()
                return "break"
            return go

        for k, fn in {
            "<Control-a>": lambda: PM.need_tab(self, PM.sel_all),
            "<Control-Shift-I>": lambda: PM.need_tab(self, PM.sel_invert),
            "<Control-Shift-D>": lambda: PM.need_tab(self, PM.sel_reselect),
            "<Control-0>": lambda: PM.need_tab(self, PM.zoom_fit),
            "<Control-plus>": lambda: PM.need_tab(self, lambda t: t.zoom(1.25)),
            "<Control-equal>": lambda: PM.need_tab(self, lambda t: t.zoom(1.25)),
            "<Control-minus>": lambda: PM.need_tab(self, lambda t: t.zoom(0.8)),
            "<Control-r>": lambda: PM.need_tab(self, lambda t: (
                PM.view_of(t).__setitem__("rulers", not PM.view_of(t)["rulers"]),
                PM.redraw_overlays(t))),
            "<Control-f>": lambda: PM.need_tab(self, lambda t: PSF.run_last_filter(self, t)),
            # 格式刷：Ctrl+Shift+Alt+B 把复制的格式刷到当前选中图层（Word/PPT 的快捷键习惯）
            "<Control-Shift-Alt-B>": lambda: PM.need_tab(self, EDU.apply_format),
            "<Control-Shift-Alt-b>": lambda: PM.need_tab(self, EDU.apply_format),
            "<Control-Alt-Shift-B>": lambda: PM.need_tab(self, EDU.apply_format),
            "<Control-Alt-Shift-b>": lambda: PM.need_tab(self, EDU.apply_format),
            # 调试：Ctrl+Alt+F11 把功能区/工具栏每个按钮的绝对坐标 dump 到 ~/btns.txt
            "<Control-Alt-F11>": self.dump_buttons,
        }.items():
            self.bind_all(k, _guard(fn))
        EDU.bind_keys(self)
        LUI.bind_keys(self)
        PIU.bind_keys(self)

    # -- 工具
    def set_ribbon(self, on):
        """Backstage 打开时上面那条选项卡整条收掉，返回时再摆回来。"""
        try:
            if on:
                self.ribbon.pack(side="top", fill="x", before=self.options)
            else:
                self.ribbon.pack_forget()
        except Exception:
            pass

    def toggle_backstage(self):
        """标签条上的「文件」块 → 铺满整窗的文件页。"""
        bs = getattr(self, "backstage", None)
        if bs is not None:
            bs.toggle()

    def current(self):
        sel = self.nb.select()
        if not sel:
            return None
        return self.nametowidget(sel)

    def set_transform_widget(self, on, tool_cn="移动工具"):
        """移动工具选项条「显示变换控件」的落地实现。"""
        tab = self.current()
        if tab is None:
            if not on:
                return
            self.status("显示变换控件：还没有打开的文档")
            return
        if not on:
            EDU.widget_end(tab)
            return
        if tool_cn and tool_cn != "移动工具":
            return
        EDU.widget_start(tab)

    def status(self, text):
        if not getattr(self, "_notify_on", True):
            return
        self.statusbar.configure(text=text)
        seq = getattr(self, "_status_seq", 0) + 1
        self._status_seq = seq
        ms = int(getattr(self, "_status_ms", 0) or 0)
        if ms > 0:                      # 首选项 ▸ 通知：提示停留时间到了就回「就绪」
            def _clear():
                if getattr(self, "_status_seq", 0) == seq:
                    self.statusbar.configure(text="就绪")
            self.after(ms, _clear)

    def refresh_titles(self):
        self.update_caption()
        for tab in self.docs:
            try:
                self.nb.tab(tab, text=tab.title())
            except Exception:
                pass

    def add_doc(self, psd, path=None, select=True):

        tab = DocumentTab(self.nb, self, psd, path)
        try:
            self._attach_layers(tab)
        except Exception:
            pass
        try:                     # 从 PSD 里取回路径与存储选区
            import psdpersist as _PS
            _PS.load_into(tab, psd)
        except Exception:
            pass
        try:          # 首选项 ▸ 工作区：记住上次使用的工具
            if CFG.get(self.cfg, "workspace.remember_tool", True):
                want = CFG.get(self.cfg, "workspace.last_tool", "")
                if want:
                    import psdtoolbox as _TB
                    for grp in _TB.GROUPS:
                        for t in grp:
                            if t.get("id") == want:
                                tab.set_tool(t)
                                raise StopIteration
        except StopIteration:
            pass
        except Exception:
            pass
        # 打开就带上同目录的 .psdstyles.json（样式 + 锁定）
        try:
            if path:
                tab.styles, tab.locks = LAY.load_styles(path)
                try:
                    import psdmask as _MK
                    tab.masks = _MK.load(path)
                except Exception:
                    tab.masks = {}
                tab.refresh()
                tab.load_source(None)
        except Exception:
            pass
        self.docs.append(tab)
        self.nb.add(tab, text=tab.title())
        try:
            PM.refresh_window_docs(self)
        except Exception:
            pass
        try:                                   # 新标签延用工具箱当前选中的工具
            EDU.set_tool(tab, self.toolbox.current_tool())
        except Exception:
            pass
        if select:
            self.nb.select(tab)
        return tab

    def find_open(self, path):
        if not path:
            return None
        real = os.path.realpath(path)
        for t in self.docs:
            if t.path and os.path.realpath(t.path) == real:
                return t
        return None

    # -- 菜单动作
    def new_document(self):
        dlg = NewDialog(self)
        dlg.wait()
        if not dlg.result:
            return
        mode, size, bg = dlg.result
        try:
            psd = make_document(mode, size, bg)
        except Exception as e:
            messagebox.showerror("新建失败", f"{type(e).__name__}: {e}")
            return
        self.add_doc(psd, None)
        self.status(f"新建 {size[0]}×{size[1]} {mode} {bg}底")

    def _fix_startup_zoom_studio(self):
        """开机时用来兜一次缩放：窗口先小后大，画布可能被算成很小一块。"""
        try:
            for tab in self.nb.winfo_children():
                if isinstance(tab, DocumentTab):
                    tab._fix_startup_zoom()
        except Exception:
            pass

    def open_document(self):
        path = filedialog.askopenfilename(
            filetypes=[("Photoshop 文档", "*.psd *.psb"), ("全部", "*")]
        )
        if not path:
            return
        existing = self.find_open(path)
        if existing:
            self.nb.select(existing)
            self.status(f"{os.path.basename(path)} 已在选项卡中")
            return
        try:
            psd = PSDImage.open(path)
        except Exception as e:
            messagebox.showerror("打开失败", f"{type(e).__name__}: {e}")
            return
        self.add_doc(psd, path)

    def close_current(self):
        tab = self.current()
        if not tab:
            return
        if tab.dirty:
            ans = messagebox.askyesnocancel("未保存的修改", f"{tab.title()} 有未保存的修改，保存吗？")
            if ans is None:
                return
            if ans and not tab.do_save():
                return
        self.docs.remove(tab)
        self.nb.forget(tab)
        tab.destroy()

    def close_all(self):
        for tab in list(self.docs):
            self.nb.select(tab)
            if tab.dirty:
                ans = messagebox.askyesnocancel("未保存的修改", f"{tab.title()} 有未保存的修改，保存吗？")
                if ans is None:
                    return
                if ans and not tab.do_save():
                    return
            self.docs.remove(tab)
            self.nb.forget(tab)
            tab.destroy()

    def save_current(self, as_new=False):
        tab = self.current()
        if tab:
            tab.do_save(force_dialog=as_new or not tab.path)

    def save_all(self):
        for tab in self.docs:
            if tab.dirty or not tab.path:
                self.nb.select(tab)
                if not tab.do_save(force_dialog=not tab.path):
                    return

    def import_current(self):
        tab = self.current()
        if tab:
            tab.do_import()

    def export_current(self):
        tab = self.current()
        if tab:
            tab.do_export()

    def print_current(self):
        tab = self.current()
        if tab:
            tab.do_print()

    def quit_app(self):
        try:                              # 关之前先把设置写盘，别等 destroy 之后
            self.docks._write()           # 停靠布局先落盘（save_layout 是 400ms 防抖，退出会来不及）
        except Exception:
            pass
        try:
            CFG.save_now(self)
        except Exception:
            pass
        self.close_all()
        if not self.docs:
            self.destroy()


def main():
    argv = sys.argv[1:]
    theme, files, skip = None, [], False
    for i, a in enumerate(argv):
        if skip:
            skip = False
            continue
        if a == "--theme":
            theme = argv[i + 1] if i + 1 < len(argv) else None
            skip = True
            continue
        if a.startswith("--theme="):
            theme = a.split("=", 1)[1]
            continue
        if a.startswith("--"):
            continue
        files.append(a)
    app = Studio()
    try:                             # 安卓/Termux：Ctrl+Z 不再挂起，后台不握锁也尽量别被冻
        _PLAT.guard_termux_signals(app)
        if not os.environ.get("PHOTOFORGE_NO_WAKELOCK"):
            _PLAT.wake_lock(True)
    except Exception:
        pass
    try:
        import tkinter.font as _tkfont
        _fam = _PLAT.ui_family(app)
        if _fam and _fam != "TkDefaultFont":
            for _name in ("TkDefaultFont", "TkTextFont", "TkMenuFont", "TkHeadingFont"):
                try:
                    _tkfont.nametofont(_name).configure(family=_fam)
                except Exception:
                    pass
    except Exception:
        pass
    _install_dialog_layer(app)       # 必须在建主窗之后：patch 生效于其后创建的所有对话框
    if theme:
        try:
            OPT.apply_tab_theme(app, theme, note=False)
        except Exception:
            pass
    app.adobe_guard = AG.attach(app)          # 实时检测 Adobe 系产品，命中即模态拦截
    for p in files:
        if os.path.exists(p):
            try:
                app.add_doc(PSDImage.open(p), p)
            except Exception as e:
                print(f"打开失败 {p}: {e}", file=sys.stderr)
    try:                                   # 一切都备好了再让启动卡收尾，主窗才露脸
        app._finish_splash()
    except Exception:
        pass
    app.mainloop()


if __name__ == "__main__":
    main()
