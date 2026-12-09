#!/usr/bin/env python3
"""psdedit_ui —— 编辑菜单的界面层（对话框、工具栏、选区/画笔交互、菜单装配）

psdstudio.py 只负责把这里的 build_edit_menu / build_toolbar / bind_keys 挂上去。
"""
import os
import math
import time
import copy
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, colorchooser, simpledialog

import numpy as np
from PIL import Image, ImageDraw, ImageTk

import psdedit as E
import psdgradient_ui as GDU
from psd_tools.api.layers import PixelLayer
import abrread as AR
import psdlayers as LAY
import psdlayers_ui as LUI
import psdtoolkit as TK

# ---------- 拖拽期实时预览（橡皮边擦边看、移动边拖边看） ----------
_LIVE_TAG = "livepreview"


def _live_clear(tab):
    try:
        tab.canvas.delete(_LIVE_TAG)
    except Exception:
        pass
    tab._live_on = False
    tab._live_done = False
    tab._live_imgs = []
    tab._live_arr = None
    tab._live_below = None
    tab._live_layer = None


def _live_begin(tab, layer):
    _live_clear(tab)
    try:
        im, left, top = E.layer_pixels(layer)
    except Exception:
        return False
    if im is None:
        return False
    full = Image.new("RGBA", tab.psd.size, (0, 0, 0, 0))
    full.paste(im.convert("RGBA"), (int(left), int(top)))
    tab._live_arr = np.asarray(full, np.uint8).copy()
    tab._live_on = True
    tab._live_layer = layer
    tab._live_off = (int(left), int(top))
    tab._live_below = None
    return True


def _live_below_img(tab):
    layer = getattr(tab, "_live_layer", None)
    if layer is None:
        return None
    if tab._live_below is not None:
        return tab._live_below
    vis = True
    try:
        vis = layer.is_visible()
        layer.visible = False
        tab._live_below = LAY.render(tab.psd, tab.styles,
                                     masks=getattr(tab, "masks", None)).convert("RGBA")
    finally:
        try:
            layer.visible = vis
        except Exception:
            pass
    return tab._live_below


def _live_put(tab, bbox, lay_crop=None):
    """把 bbox 这一块按「下层合成 + 当前图层」拼出来贴回画布。"""
    if not getattr(tab, "_live_on", False):
        return
    x0, y0, x1, y1 = [int(round(v)) for v in bbox]
    x0, y0 = max(x0, 0), max(y0, 0)
    x1, y1 = min(x1, tab.psd.width), min(y1, tab.psd.height)
    if x1 - x0 < 1 or y1 - y0 < 1:
        return
    below = _live_below_img(tab)
    if below is None:
        return
    b = below.crop((x0, y0, x1, y1))
    if lay_crop is not None:
        lay = lay_crop
    else:
        lay = Image.fromarray(tab._live_arr[y0:y1, x0:x1], "RGBA")
    out = Image.alpha_composite(b, lay)
    sc = tab.scale
    if abs(sc - 1.0) > 1e-6:
        out = out.resize((max(int(round((x1 - x0) * sc)), 1), max(int(round((y1 - y0) * sc)), 1)),
                         Image.NEAREST)
    w, h = out.size
    tile = Image.new("RGBA", (w, h), (58, 58, 58, 255))
    cell = max(int(round(8 * min(sc, 1.0))), 4)
    light = Image.new("RGBA", (cell, cell), (86, 86, 86, 255))
    for yy in range(0, h, cell):
        for xx in range(0, w, cell):
            if ((xx // cell) + (yy // cell)) % 2 == 0:
                tile.paste(light, (xx, yy))
    photo = ImageTk.PhotoImage(Image.alpha_composite(tile, out))
    tab._live_imgs.append(photo)
    tab.canvas.create_image(x0 * sc + tab.ox, y0 * sc + tab.oy, anchor="nw",
                            image=photo, tags=_LIVE_TAG)


def _live_dab(tab, p0, p1, erase):
    """实时落笔：完全照搬 stroke_alpha 的笔尖/间距/flow/opacity 公式，只算这一小段。"""
    brush = tab.studio.current_brush()
    size = float(brush.get("size", 20))
    opacity = float(brush.get("opacity", 1.0))
    flow = float(brush.get("flow", 1.0))
    spacing = float(brush.get("spacing", 25))
    tip, d, dh = E.tip_from_brush(brush)
    spots = E._stamp_sequence([(float(p0[0]), float(p0[1])), (float(p1[0]), float(p1[1]))],
                              max(size * spacing / 100.0, 1.0))
    if not spots:
        spots = [(float(p0[0]), float(p0[1]))]
    h, w = tab.psd.height, tab.psd.width
    xs = [sp[0] for sp in spots]
    ys = [sp[1] for sp in spots]
    x0 = int(round(min(xs) - d / 2.0)) - 2
    y0 = int(round(min(ys) - dh / 2.0)) - 2
    x1 = int(round(max(xs) + d / 2.0)) + 2
    y1 = int(round(max(ys) + dh / 2.0)) + 2
    x0, y0 = max(x0, 0), max(y0, 0)
    x1, y1 = min(x1, w), min(y1, h)
    if x1 <= x0 or y1 <= y0:
        return
    acc = np.zeros((y1 - y0, x1 - x0), np.float32)
    for (x, y) in spots:
        ix0 = int(round(x - d / 2.0))
        iy0 = int(round(y - dh / 2.0))
        rx0, ry0 = max(ix0, x0), max(iy0, y0)
        rx1, ry1 = min(ix0 + d, x1), min(iy0 + dh, y1)
        if rx1 <= rx0 or ry1 <= ry0:
            continue
        piece = tip[ry0 - iy0:ry1 - iy0, rx0 - ix0:rx1 - ix0]
        np.maximum(acc[ry0 - y0:ry1 - y0, rx0 - x0:rx1 - x0], piece * flow,
                   out=acc[ry0 - y0:ry1 - y0, rx0 - x0:rx1 - x0])
    acc = np.clip(acc * opacity, 0, 1)
    arr = tab._live_arr
    region = arr[y0:y1, x0:x1].astype(np.float32)
    if erase:
        region[..., 3] *= (1.0 - acc)
    else:
        c = np.array(current_color(tab.studio, "fg")[:3], np.float32)
        a0 = region[..., 3] / 255.0
        region[..., :3] = region[..., :3] * (1 - acc[..., None]) + c * acc[..., None]
        region[..., 3] = np.clip(a0 + acc * (1 - a0), 0, 1) * 255.0
    arr[y0:y1, x0:x1] = np.clip(region, 0, 255).astype(np.uint8)
    tab._live_done = True
    _live_put(tab, (x0, y0, x1, y1))


def _live_move(tab, ddx, ddy):
    off = tab._live_off
    w, h = tab.psd.size
    x0, y0 = off[0], off[1]
    x1, y1 = off[0] + w, off[1] + h
    bx0, by0 = x0 + min(0, ddx), y0 + min(0, ddy)
    bx1, by1 = x1 + max(0, ddx), y1 + max(0, ddy)
    bx0, by0 = max(bx0, 0), max(by0, 0)
    bx1, by1 = min(bx1, tab.psd.width), min(by1, tab.psd.height)
    if bx1 - bx0 < 1 or by1 - by0 < 1:
        return
    w, h = tab.psd.size
    sx0, sy0 = bx0 - int(round(ddx)), by0 - int(round(ddy))
    out = np.zeros((by1 - by0, bx1 - bx0, 4), np.uint8)
    ax0, ay0 = max(sx0, 0), max(sy0, 0)
    ax1, ay1 = min(sx0 + (bx1 - bx0), w), min(sy0 + (by1 - by0), h)
    if ax1 > ax0 and ay1 > ay0:
        out[ay0 - sy0:ay1 - sy0, ax0 - sx0:ax1 - sx0] = tab._live_arr[ay0:ay1, ax0:ax1]
    _live_put(tab, (bx0, by0, bx1, by1), lay_crop=Image.fromarray(out, "RGBA"))

DEFAULT_BRUSH = {"name": "柔边圆 20", "size": 20, "hardness": 0.6,
                 "opacity": 1.0, "flow": 1.0, "spacing": 25}


# ---------- 小工具 ----------

def polish(dlg):
    """所有对话框：Esc 关闭 + 只留一个 + 相对主窗口错开落位。

    主窗是 overrideredirect（自绘标题栏），而 X11 的 override-redirect 窗口默认
    永远压在普通窗口之上 —— 普通 Toplevel 即使 lift() 也会被主窗遮住，用户点完
    只看到“没反应”。所以对话框同样走 overrideredirect，跟主窗同层，后映射的在上。
    """
    try:
        host = dlg.master
        prev = getattr(host, "_edit_dlg", None)
        if prev is not None and prev is not dlg:
            try:
                prev.destroy()
            except Exception:
                pass
        host._edit_dlg = dlg
        dlg.bind("<Escape>", lambda e: dlg.destroy())
        dlg.update_idletasks()
        mx = dlg.master.winfo_rootx()
        my = dlg.master.winfo_rooty()
        mw = dlg.master.winfo_width() or 1280
        mh = dlg.master.winfo_height() or 872
        px = mx + max(0, (mw - dlg.winfo_reqwidth()) // 2)
        py = my + max(0, (mh - dlg.winfo_reqheight()) // 3)
        # 无边框窗口只给 "+x+y" 时 X11 常常不认，窗口会落到 0,0（被当成“没弹出来”）；
        # 把尺寸一起给，wm geometry 才真的移动它。
        dw = max(dlg.winfo_reqwidth(), 220)
        dh = max(dlg.winfo_reqheight(), 90)
        dlg.geometry("%dx%d+%d+%d" % (dw, dh, max(px, 0), max(py, 0)))
        dlg.lift()
        dlg.focus_force()
        # 拖动：按住对话框任意空白处拖（没有系统标题栏可抓）
        dlg._drag = None

        def _press(e):
            dlg._drag = (e.x_root - dlg.winfo_rootx(), e.y_root - dlg.winfo_rooty())

        def _move(e):
            if dlg._drag:
                dlg.geometry("+%d+%d" % (e.x_root - dlg._drag[0], e.y_root - dlg._drag[1]))

        def _release(e):
            dlg._drag = None

        dlg.bind("<Button-1>", _press, add="+")
        dlg.bind("<B1-Motion>", _move, add="+")
        dlg.bind("<ButtonRelease-1>", _release, add="+")
    except Exception:
        pass


def hex_of(color):
    return "#%02X%02X%02X" % tuple(int(c) for c in color[:3])


def rgba_of(hexs, alpha=255):
    hexs = hexs.lstrip("#")
    return (int(hexs[0:2], 16), int(hexs[2:4], 16), int(hexs[4:6], 16), alpha)


def active_layer(tab):
    sel = tab.tree.selection()
    lay = tab.nodes.get(sel[0]) if sel else None
    if lay is not None and not lay.is_group() and lay in list(tab.psd):
        return lay
    for l2 in tab.psd:                # 兜底：没有有效选中时取最上面的普通图层（和 PS 一致）
        if not l2.is_group():
            return l2
    return None


def select_layer(tab, layer):
    for iid, lay in tab.nodes.items():
        if lay is layer:
            tab.tree.selection_set(iid)
            tab.tree.see(iid)
            return True
    return False


def after_edit(tab, layer=None, structural=False, note=""):
    tab._pix_gen = getattr(tab, "_pix_gen", 0) + 1     # 缩略图缓存失效
    tab.mark_dirty()
    tab.refresh()                      # 编辑后图层对象可能被替换，树必须重建
    if layer is not None and select_layer(tab, layer):
        pass
    tab.load_source(None)
    try:                      # 树选中会把视图切到单层，这里再把视图拉回合成
        tab.after(40, lambda: tab.winfo_exists() and tab.load_source(None))
    except Exception:
        pass
    if note:
        try:      # 首选项 ▸ 界面：状态栏显示操作耗时
            import psdconfig as _CFG
            t0 = getattr(tab, "_op_t0", None)
            if _CFG.get(None, "interface.status_elapsed", True) and t0:
                note += "  ·  %.0f ms" % ((time.perf_counter() - t0) * 1000)
        except Exception:
            pass
        tab.studio.status(note)


# ---------- 撤销 / 重做 ----------

UNDO_MAX = 10                       # 步数上限
UNDO_BYTES = 240 * 1024 * 1024      # 内存上限（平板 Termux 只有几 G，快照是整份 PSD）

# 函数名 -> 历史记录里显示的动作名（挂不上就退回函数名/「操作」）
_ACTION_NAMES = {
    "on_press": "画笔",
    "apply_fill": "填充", "apply_stroke": "描边",
    "clear_selection": "清除选区", "delete_selection": "删除选区",
    "paste_clipboard": "粘贴", "paste": "粘贴",
    "do_crop": "裁剪", "do_transform": "自由变换", "xform_commit": "变换",
    "raster_text": "栅格化文字", "raster_text_ext": "栅格化文字",
    "commit": "图像调整", "ok": "调整", "open_adjust": "调整",
    "do_auto": "自动色调", "do_flip": "翻转", "do_rotate": "旋转",
    "do_mode": "转换模式", "apply_palette": "索引色", "do_depth": "位深",
    "do_reveal": "应用图像", "paint": "渐变", "_go": "滤镜",
    "_release_retouch": "修复画笔", "_release_pat_stamp": "图案图章",
    "_release_content_move": "内容感知移动", "_release_tone": "减淡/加深",
    "_release_color_replace": "颜色替换", "_release_mixer": "混合画笔",
    "_release_history": "历史画笔", "_release_frame": "画框",
    "_release_shape": "自定形状", "_release_patch": "修补",
    "_release_3d": "3D", "_release_mat_drop": "材质",
    "_release_magic_eraser": "魔术橡皮", "_pencil_paint": "铅笔",
    "_pen_method": "钢笔", "_do_persp": "透视", "_bg_erase": "背景橡皮",
    "_press_bucket": "油漆桶", "_press_magic_eraser": "魔术橡皮",
}


def action_label(tab, depth=2):
    """从调用栈里猜这一步叫什么：优先看动作函数名，其次看当前工具。"""
    try:
        import sys
        nm = sys._getframe(depth).f_code.co_name
    except Exception:
        nm = ""
    if nm in _ACTION_NAMES:
        base = _ACTION_NAMES[nm]
        if nm == "on_press":                 # 画笔类是共用的按下回调，再补上工具名
            tool = ""
            try:
                tool = str(getattr(tab.studio, "tool", "") or "")
            except Exception:
                tool = ""
            return tool or base
        return base
    if nm and not nm.startswith("<"):
        return nm.lstrip("_")
    return "操作"


def push_undo(tab):
    tab._op_t0 = time.perf_counter()
    try:
        import psdhistory as H
        H.push(tab, action_label(tab))
    except Exception as e:
        tab.studio.status(f"撤销栈写入失败：{e}")


def _after_hist(tab, note):
    tab.studio.status(note)
    try:
        tab.studio.history_panel.reload()
    except Exception:
        pass


def do_undo(tab):
    import psdhistory as H
    if not H.can_undo(tab):
        tab.studio.status("没有可撤销的操作")
        return
    try:
        H.undo(tab)
        _after_hist(tab, f"已撤销，当前第 {tab.hpos} 步")
    except Exception as e:
        messagebox.showerror("撤销失败", f"{type(e).__name__}: {e}")


def do_redo(tab):
    import psdhistory as H
    if not H.can_redo(tab):
        tab.studio.status("没有可重做的操作")
        return
    try:
        H.redo(tab)
        _after_hist(tab, f"已重做，当前第 {tab.hpos} 步")
    except Exception as e:
        messagebox.showerror("重做失败", f"{type(e).__name__}: {e}")


# ---------- 格式刷 ----------

def _fmt_of(tab, layer):
    """抽一份“格式”快照：混合模式 / 不透明度 / 可见性 / 剪贴 / 图层样式 / 文字样式。"""
    if layer is None:
        return None
    f = {"src": layer.name}
    try:
        f["blend"] = str(getattr(layer, "blend_mode", "NORMAL")).split(".")[-1]
    except Exception:
        f["blend"] = "NORMAL"
    try:
        f["opacity"] = int(getattr(layer, "opacity", 255))
    except Exception:
        f["opacity"] = 255
    try:
        f["visible"] = bool(layer.is_visible())
    except Exception:
        f["visible"] = True
    try:
        f["clipping"] = bool(getattr(layer, "clipping", False))
    except Exception:
        f["clipping"] = False
    # 图层样式（fx）：sidecar 里按路径存
    try:
        p = LUI.path_of(tab, layer)
        st = (getattr(tab, "styles", None) or {}).get(p)
        if st:
            f["style"] = copy.deepcopy(st)
            f["style_path"] = p
    except Exception:
        pass
    # 文字样式（图形工具那一套）
    ts = getattr(tab, "text_style", None)
    if ts:
        f["text"] = dict(ts)
    return f


def fmt_desc(f):
    if not f:
        return "无"
    bits = []
    bits.append({v: k for k, v in LAY._PSD_ENUM.items()}.get(f.get("blend", "NORMAL"), f.get("blend") or "正常")
                if f.get("blend") else "正常")
    op = int(f.get("opacity", 255))
    if op < 255:
        bits.append(f"{op/255*100:.0f}%")
    if not f.get("visible", True):
        bits.append("隐藏")
    if f.get("clipping"):
        bits.append("剪贴")
    if f.get("style"):
        bits.append("fx")
    if f.get("text"):
        bits.append("文字样式")
    return " / ".join(bits)


def copy_format(tab, quiet=False):
    """把当前选中图层的格式抓进剪贴板（格式刷的第一击）。"""
    lay = active_layer(tab)
    if lay is None:
        tab.studio.status("格式刷：请先选中一个图层")
        return
    f = _fmt_of(tab, lay)
    tab.studio.format_clip = f
    if not quiet:
        tab.studio.status(f"格式刷：已复制「{f['src']}」的格式（{fmt_desc(f)}）· "
                          f"选中目标后按 Ctrl+Shift+Alt+B 应用")


def apply_format(tab):
    """把剪贴板里的格式刷到当前选中图层（格式刷的第二击 / 快捷键）。"""
    f = getattr(tab.studio, "format_clip", None)
    lay = active_layer(tab)
    if lay is None:
        tab.studio.status("格式刷：请先选中要刷格式的图层")
        return
    if not f:
        copy_format(tab)
        return
    if lay.name == f.get("src") and len(list(tab.psd)) == 1:
        tab.studio.status("格式刷：源和目标同一个图层")
        return
    changed = []
    try:
        if f.get("blend"):
            from psd_tools.constants import BlendMode
            lay.blend_mode = getattr(BlendMode, f["blend"])
            changed.append("混合模式")
    except Exception:
        pass
    try:
        lay.opacity = int(f.get("opacity", 255))
        changed.append("不透明度")
    except Exception:
        pass
    try:
        lay.visible = bool(f.get("visible", True))
        changed.append("可见性")
    except Exception:
        pass
    try:
        if hasattr(lay, "clipping"):
            lay.clipping = bool(f.get("clipping", False))
            changed.append("剪贴")
    except Exception:
        pass
    if f.get("style"):
        try:
            p = LUI.path_of(tab, lay)
            tab.styles = getattr(tab, "styles", None) or {}
            tab.styles[p] = copy.deepcopy(f["style"])
            changed.append("图层样式")
        except Exception:
            pass
    if f.get("text"):
        try:
            tab.text_style = dict(f["text"])
            changed.append("文字样式")
        except Exception:
            pass
    LUI.after_layer_change(tab, "")
    tab.studio.status(f"格式刷：已把「{f.get('src')}」的格式刷到「{lay.name}」"
                      f"（{'/'.join(changed) if changed else '无可刷项'}）")
    try:
        tab.studio.sync_context_tab(lay)
    except Exception:
        pass


def format_brush(tab):
    """工具栏上那一击：手里没格式就复制，手里有格式就刷到当前层（Office 的两次点击）。"""
    f = getattr(tab.studio, "format_clip", None)
    lay = active_layer(tab)
    if f and lay is not None and lay.name != f.get("src"):
        apply_format(tab)
    else:
        copy_format(tab)


# ---------- 剪贴板 ----------

def copy_selection(tab, merged=False, cut=False):
    if not tab.img:
        return False
    box = E.sel_box(tab.sel, tab.psd.size)
    if box[2] <= box[0] or box[3] <= box[1]:
        tab.studio.status("选区为空")
        return False
    src = tab.img
    if not merged:
        lay = active_layer(tab)
        if lay is not None:
            im, left, top = E.layer_pixels(lay)
            if im is not None:
                canvas = Image.new("RGBA", tab.psd.size, (0, 0, 0, 0))
                canvas.paste(im, (left, top))
                src = canvas
    piece = E.crop_region(src, box)
    tab.studio.clipboard.put(piece, "剪切" if cut else ("复制合并" if merged else "复制"), box[:2])
    if cut:
        if not clear_selection(tab, silent=True):
            return False
    tab.studio.status(f"已{'剪切' if cut else '复制'} {piece.width}×{piece.height} → {tab.studio.clipboard.info()}")
    return True


def deselect(tab, note=True):
    tab.sel = None
    tab.selarr = None
    tab.sel_pts = None
    tab.canvas.delete("selrect")
    if note:
        tab.studio.status("已取消选择")


def clear_selection(tab, silent=False):
    lay = active_layer(tab)
    if lay is not None and not LUI.guard(tab, lay):
        return False
    if lay is None:
        if not silent:
            tab.studio.status("请先选中一个像素图层再清除")
        return False
    im, left, top = E.layer_pixels(lay)
    if im is None:
        return False
    push_undo(tab)
    arr = np.array(im)
    mask = sel_slice(canvas_sel_of(tab), tuple(tab.psd.size),
                     arr.shape, left, top)
    arr[..., 3] = np.where(mask, 0, arr[..., 3])
    new = E.replace_layer(tab.psd, lay, Image.fromarray(arr, "RGBA"), left, top)
    after_edit(tab, new, note="已清除选区像素")
    return True


def paste_clipboard(tab):
    clip = tab.studio.clipboard.image
    if clip is None:
        tab.studio.status("剪贴板为空")
        return False
    push_undo(tab)
    if tab.sel:
        left, top = E.sel_box(tab.sel, tab.psd.size)[:2]
    else:
        left = max((tab.psd.width - clip.width) // 2, 0)
        top = max((tab.psd.height - clip.height) // 2, 0)
    lay = E.add_pixel_layer(tab.psd, clip, left, top, E.next_layer_name(tab.psd, "粘贴层"))
    after_edit(tab, lay, structural=True, note=f"已粘贴 {clip.width}×{clip.height} → {lay.name}")
    return True


# ---------- 填充 / 描边 ----------

def current_color(studio, which):
    return rgba_of(studio.fg_hex if which == "fg" else studio.bg_hex)


def apply_fill(tab, content="前景色", opacity=1.0, mode="正常", pattern=None, limit_sel=True):
    lay = active_layer(tab)
    if not LUI.guard(tab, lay):
        return False
    push_undo(tab)
    mask = canvas_sel_of(tab) if limit_sel else None
    if mask is None:
        mask = np.ones((tab.psd.height, tab.psd.width), bool) if limit_sel else None
    if content == "前景色":
        color = current_color(tab.studio, "fg")
    elif content == "背景色":
        color = current_color(tab.studio, "bg")
    elif content == "白色":
        color = (255, 255, 255, 255)
    elif content == "黑色":
        color = (0, 0, 0, 255)
    elif content == "50% 灰色":
        color = (128, 128, 128, 255)
    elif content == "自定义…":
        rgb = ask_color(tab, "#FFFFFF", "填充颜色")
        if not rgb:
            return False
        color = tuple(int(v) for v in rgb) + (255,)
    else:
        color = (0, 0, 0, 255)
    pat = pattern
    new, _ = E.paint_into_layer(tab.psd, lay, mask, color, opacity, mode, pattern=pat)
    structural = lay is None
    after_edit(tab, new, structural=structural,
              note=f"填充 {content}{'（图案）' if pat else ''} {int(opacity*100)}% {mode}")
    return True


def apply_stroke(tab, width=3, position="外部", color=(0, 0, 0, 255),
                 opacity=1.0, mode="正常", limit_sel=True):
    lay = active_layer(tab)
    if not LUI.guard(tab, lay):
        return False
    if lay is None:
        base_box = E.sel_box(tab.sel, tab.psd.size) if (limit_sel and tab.sel) else (0, 0, *tab.psd.size)
        if base_box[2] <= base_box[0] or base_box[3] <= base_box[1]:
            tab.studio.status("选区为空，无法描边")
            return False
    push_undo(tab)
    mask = canvas_sel_of(tab) if limit_sel else None
    if mask is None:
        mask = np.ones((tab.psd.height, tab.psd.width), bool) if limit_sel else None
    band = E.fill_mask(mask, width, position)
    if not band.any():
        tab.studio.status("描边宽度算出来是空的，检查选区")
        return False
    new, _ = E.paint_into_layer(tab.psd, lay, band, color, opacity, mode)
    after_edit(tab, new, structural=lay is None,
              note=f"描边 {width}px {position} {int(opacity*100)}%")
    return True


# ---------- 图案 / 画笔预设 ----------

def define_pattern(tab):
    if not tab.img:
        return False
    name = simpledialog.askstring("定义图案", "图案名称：", initialvalue=f"图案 {len(tab.studio.patterns)+1}", parent=tab)
    if not name:
        return False
    box = E.sel_box(tab.sel, tab.psd.size)
    if box[2] <= box[0] or box[3] <= box[1]:
        tab.studio.status("选区为空，无法定义图案")
        return False
    piece = E.crop_region(tab.img, box)
    tab.studio.patterns.append({"name": name, "image": E.pattern_from_image(piece)})
    tab.studio.status(f"已定义图案「{name}」{piece.width}×{piece.height}")
    return True


def define_brush(tab):
    box = E.sel_box(tab.sel, tab.psd.size)
    w = max(box[2] - box[0], 1)
    name = simpledialog.askstring("定义画笔预设", "画笔名称：", initialvalue=f"画笔 {len(tab.studio.brushes)+1}", parent=tab)
    if not name:
        return False
    tab.studio.brushes.append({"name": name, "size": float(w), "hardness": 1.0,
                               "opacity": 1.0, "flow": 1.0, "spacing": 10})
    tab.studio.status(f"已定义画笔「{name}」，直径 {w}px")
    return True


# ---------- 变换 ----------

def do_transform(tab, scale=None, angle=None, flip_h=False, flip_v=False):
    lay = active_layer(tab)
    if lay is not None and not LUI.guard(tab, lay):
        return False
    if lay is None:
        tab.studio.status("请先选中一个像素图层再变换")
        return False
    push_undo(tab)
    try:
        new = E.transform_pixels(tab.psd, lay, scale=scale, angle=angle, flip_h=flip_h, flip_v=flip_v)
    except Exception as e:
        messagebox.showerror("变换失败", f"{type(e).__name__}: {e}")
        return False
    after_edit(tab, new, note=f"变换完成：{new.bbox}")
    return True


def ask_color(parent, initial="#000000", title="选择颜色"):
    """统一取色入口：首选项选「Adobe（PS 风格）」就走自绘拾色器，否则用系统对话框。"""
    try:
        import psdconfig as CFG
        mode = CFG.get(None, "general.color_picker", "系统")
    except Exception:
        mode = "系统"
    if "Adobe" in str(mode):
        try:
            import psdcolorpicker as CP
            rgb, _hx = CP.ask_color(parent, initial, title)
            return rgb
        except Exception:
            pass
    return colorchooser.askcolor(color=initial, parent=parent, title=title)[0]


# ---------- 画布交互：选区与画笔 ----------

FONT_CANDIDATES = (os.path.expanduser("~/.local/share/fonts/msyh.ttc"),
                   "/system/fonts/NotoSansCJK-Regular.ttc",
                   os.path.expanduser("~/.local/share/fonts/MiSansVF.ttf"),
                   "/system/fonts/DroidSansFallback.ttf")


def _font_path():
    for p in FONT_CANDIDATES:
        if os.path.exists(p):
            return p
    return None


def start_text(tab, event):
    """文字工具在画布上点一下：就地开一个多行输入框，回车换行、Ctrl+Enter 落成图层。"""
    studio = tab.studio
    old = getattr(tab, "_text_entry", None)
    if old is not None:
        # 上一次的输入框还有字：先按 PS 的习惯就地提交，别把内容丢了
        fn = getattr(old, "_text_commit", None)
        try:
            if fn is not None and old.get("1.0", "end-1c").strip():
                fn()
        except Exception:
            pass
        try:
            old.destroy()
        except Exception:
            pass
        tab._text_entry = None
    scale = max(tab.scale, 1e-6)
    dx, dy = canvas_to_doc(tab, event.x, event.y)
    fnt = ("Microsoft YaHei UI", 13)
    try:                                # 首选项 ▸ 文字：默认字体/字号
        import psdconfig as _CFG
        fnt = (_CFG.get(None, "type.font", "Microsoft YaHei UI") or "Microsoft YaHei UI",
               int(_CFG.get(None, "type.size", 13) or 13))
    except Exception:
        pass
    box = tk.Text(tab.canvas, font=fnt, bg="#FFFFFF", fg=studio.fg_hex,
                  relief="solid", bd=1, insertwidth=2, wrap="none",
                  height=1, width=20, padx=4, pady=2, undo=True)
    box.place(x=event.x, y=event.y, width=max(160, int(260 * min(scale, 2.0))), height=30)

    # 随内容长宽自适应：行数变高度，最长行变宽度（不自动折行，跟 PS 的段落框一致）
    def _grow(_=None):
        try:
            from tkinter import font as _f
            m = _f.Font(font=box.cget("font"))
            lines = box.get("1.0", "end-1c").split("\n")
            lh = m.metrics("linespace")
            wide = max([m.measure(ln) for ln in lines] + [110]) + 30
            box.place_configure(width=max(160, wide),
                                height=max(30, len(lines) * lh + 16))
        except Exception:
            pass

    box.bind("<KeyRelease>", _grow, add="+")
    # 刚 place 的控件还没 mapped，立刻 focus_force 会落空，得等它真出现
    tab.canvas.update_idletasks()
    box.focus_force()
    tab.after(60, lambda: (box.winfo_exists() and box.focus_force()))
    box.mark_set("insert", "end-1c")
    tab._text_entry = box

    def commit(_=None):
        text = box.get("1.0", "end-1c")
        try:
            box.destroy()
        except Exception:
            pass
        tab._text_entry = None
        if text.strip():
            raster_text(tab, text, dx, dy, scale)
        return "break"

    def cancel(_=None):
        try:
            box.destroy()
        except Exception:
            pass
        tab._text_entry = None
        studio.status("已取消文字输入")
        return "break"

    # 回车 = 换行（Text 默认行为）；Ctrl+Enter / Kp_Enter 才提交
    box._text_commit = commit
    box.bind("<Control-Return>", commit)
    box.bind("<Control-KP_Enter>", commit)
    box.bind("<Escape>", cancel)
    studio.status("文字工具：回车换行，Ctrl+Enter 落图，Esc 取消")


def raster_text(tab, text, dx, dy, scale=1.0):
    """把一串字（可以多行）画成像素图层，字号按画布缩放反推，屏幕上是 18px 的观感。"""
    if getattr(tab, "_text_vert", False) or getattr(tab, "_text_mask", False):
        vert, mask = bool(getattr(tab, "_text_vert", False)), bool(getattr(tab, "_text_mask", False))
        tab._text_vert = False
        tab._text_mask = False
        return TK.raster_text_ext(tab, text, dx, dy, scale, vertical=vert, as_mask=mask)
    size = max(10, int(round(18 / max(scale, 1e-6))))
    fp = _font_path()
    try:
        from PIL import ImageFont
        font = ImageFont.truetype(fp, size) if fp else ImageFont.load_default()
    except Exception:
        from PIL import ImageFont
        font = ImageFont.load_default()
    spacing = max(2, int(round(size * 0.38)))       # 行距，和 PS 默认的行距观感接近
    probe = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    try:
        bbox = probe.multiline_textbbox((0, 0), text, font=font, spacing=spacing, align="left")
    except Exception:
        bbox = (0, 0, size * max(len(x) for x in text.split("\n")), size * len(text.split("\n")))
    pad = 4
    w = max(1, bbox[2] - bbox[0] + pad * 2)
    h = max(1, bbox[3] - bbox[1] + pad * 2)
    canvas_img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(canvas_img)
    d.multiline_text((pad - bbox[0], pad - bbox[1]), text, font=font,
                     fill=tab.studio.fg_hex, spacing=spacing, align="left")
    try:
        push_undo(tab)
    except Exception:
        pass
    first = text.split("\n")[0]
    name = (first[:12] or "文字") + ("…" if len(first) > 12 else "")
    lay = PixelLayer.frompil(canvas_img, tab.psd, name,
                             top=int(dy) + bbox[1] - pad, left=int(dx) + bbox[0] - pad)
    tab.psd.append(lay)
    try:
        tab.mark_dirty()
    except Exception:
        tab.dirty = True
    tab.refresh()
    tab.studio.status(f"已落文字图层「{name}」 · 字号 {size}px · {len(text)} 字 · {len(text.split(chr(10)))} 行")
    try:
        tab.studio.sync_context_tab(lay)
    except Exception:
        pass


def canvas_to_doc(tab, x, y):
    return ((x - tab.ox) / max(tab.scale, 1e-6), (y - tab.oy) / max(tab.scale, 1e-6))


def canvas_sel_of(tab):
    """当前的选区块/掩膜，没选区就返回 None（=整层）。"""
    size = tuple(tab.psd.size)                    # (W, H)
    if getattr(tab, "selarr", None) is not None:
        if tab.selarr.shape[:2] == (size[1], size[0]):
            return tab.selarr
        tab.selarr = None                          # 画布/图像尺寸变过，旧掩膜作废
    if tab.sel:
        return E.sel_mask(size, tab.sel)
    return None


def sel_slice(mask, size, arr_shape, left, top):
    """把整画布掩膜裁成图层像素尺寸；尺寸/偏移对不上时补零，绝不让形状错位。"""
    h, w = arr_shape[:2]
    if mask is None:
        return np.ones((h, w), bool)
    H, W = size[1], size[0]
    if mask.shape != (H, W):
        full = np.zeros((H, W), bool)
        hh, ww = min(H, mask.shape[0]), min(W, mask.shape[1])
        full[:hh, :ww] = mask[:hh, :ww]
        mask = full
    sub = np.zeros((h, w), bool)
    y0, y1 = max(0, top), min(H, top + h)
    x0, x1 = max(0, left), min(W, left + w)
    if y1 > y0 and x1 > x0:
        sub[y0 - top:y1 - top, x0 - left:x1 - left] = mask[y0:y1, x0:x1]
    return sub


ANTS_PERIOD = 8          # 黑白各 4px 一个周期
ANTS_MS = 90             # 相位推进间隔，约 11 帧/秒


def sel_mode_of(tab):
    """选项栏里的选区运算模式：新选区 / 添加到选区 / 从选区减去 / 与选区交叉。"""
    cn = (getattr(tab, "tool_def", None) or {}).get("cn", "")
    opts = getattr(getattr(tab, "studio", None), "tool_opts", {}) or {}
    return (opts.get(cn) or {}).get("选区模式", "新选区")


def feather_of(tab):
    cn = (getattr(tab, "tool_def", None) or {}).get("cn", "")
    opts = getattr(getattr(tab, "studio", None), "tool_opts", {}) or {}
    try:
        return int((opts.get(cn) or {}).get("羽化", 0) or 0)
    except Exception:
        return 0


def feather_mask(tab, m):
    """选项栏羽化半径 > 0 时，把硬边掩膜柔化一圈。"""
    r = feather_of(tab)
    if r <= 0 or m is None:
        return m
    try:
        from psdmenus import _morph
        return np.asarray(_morph(np.asarray(m, bool), r, "feather"), bool)
    except Exception:
        return m


def mask_bbox(m):
    ys, xs = np.where(np.asarray(m, bool))
    if len(xs) == 0:
        return None
    return (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1)


def combine_sel_mask(tab, newmask):
    """按选项栏模式把新画的选区并进已有选区。"""
    mode = sel_mode_of(tab)
    if mode == "新选区" or newmask is None:
        return newmask
    old = getattr(tab, "_sel_prev", None)      # 按下时备份的原选区（预览会覆盖 sel）
    if old is None:
        old = getattr(tab, "selarr", None)
    if old is None and getattr(tab, "sel", None):
        old = E.sel_mask(tab.psd.size, tab.sel)
    if old is None:
        return newmask
    old = np.asarray(old, bool)
    new = np.asarray(newmask, bool)
    if mode == "添加到选区":
        return np.logical_or(old, new)
    if mode == "从选区减去":
        return np.logical_and(old, np.logical_not(new))
    return np.logical_and(old, new)          # 与选区交叉


# ---------------- 变换选区（选择 ▸ 变换选区） ----------------
_HANDLE_AXES = {          # 手柄 → (改 x, 改 y, 锚点方向)
    "nw": (1, 1, (1, 1)), "n": (0, 1, (0, 1)), "ne": (1, 1, (-1, 1)),
    "e": (1, 0, (-1, 0)), "se": (1, 1, (-1, -1)), "s": (0, 1, (0, -1)),
    "sw": (1, 1, (1, -1)), "w": (1, 0, (1, 0)),
}


def _xform_geom(tab):
    """返回 (bbox 中心, 旋转角, sx, sy, 平移)。"""
    xf = tab.xform
    b = xf["bbox"]
    return ((b[0] + b[2]) / 2.0, (b[1] + b[3]) / 2.0), math.radians(xf["angle"]), xf["sx"], xf["sy"], xf["tx"], xf["ty"]


def _xform_map(tab, x, y):
    """文档坐标 → 变换后的文档坐标。"""
    import math
    (cx, cy), th, sx, sy, tx, ty = _xform_geom(tab)
    c, s = math.cos(th), math.sin(th)
    dx, dy = x - cx, y - cy
    return (cx + tx + sx * c * dx - sy * s * dy,
            cy + ty + sx * s * dx + sy * c * dy)


def _xform_corners(tab):
    b = tab.xform["bbox"]
    return [_xform_map(tab, x, y) for x, y in
            ((b[0], b[1]), (b[2], b[1]), (b[2], b[3]), (b[0], b[3]))]


def _xform_handles(tab):
    b = tab.xform["bbox"]
    doc = {"nw": (b[0], b[1]), "n": ((b[0] + b[2]) / 2, b[1]), "ne": (b[2], b[1]),
           "e": (b[2], (b[1] + b[3]) / 2), "se": (b[2], b[3]),
           "s": ((b[0] + b[2]) / 2, b[3]), "sw": (b[0], b[3]),
           "w": (b[0], (b[1] + b[3]) / 2)}
    return {k: _xform_map(tab, *v) for k, v in doc.items()}


def _xform_draw(tab):
    cv = tab.canvas
    cv.delete("xform")
    if not getattr(tab, "xform", None):
        return
    pts = [(x * tab.scale + tab.ox, y * tab.scale + tab.oy) for x, y in _xform_corners(tab)]
    cv.create_polygon(pts, outline="#00E5FF", fill="", dash=(4, 3), width=2, tags="xform")
    for k, (x, y) in _xform_handles(tab).items():
        hx, hy = x * tab.scale + tab.ox, y * tab.scale + tab.oy
        cv.create_rectangle(hx - 5, hy - 5, hx + 5, hy + 5, fill="#FFFFFF",
                            outline="#1A1A1A", width=1, tags=("xform", "xform_h", "xform_" + k))
    (cx, cy), th, sx, sy, tx, ty = _xform_geom(tab)
    mx, my = _xform_map(tab, cx, cy)
    cv.create_line(mx * tab.scale + tab.ox - 6, my * tab.scale + tab.oy,
                   mx * tab.scale + tab.ox + 6, my * tab.scale + tab.oy,
                   fill="#00E5FF", tags="xform")
    cv.create_line(mx * tab.scale + tab.ox, my * tab.scale + tab.oy - 6,
                   mx * tab.scale + tab.ox, my * tab.scale + tab.oy + 6,
                   fill="#00E5FF", tags="xform")


def widget_start(tab, silent=False):
    """移动工具「显示变换控件」：常驻显示 8 点变换框。

    有选区 → 框住选区；没有选区 → 框住当前图层可见像素，拖动后变换整层像素。
    """
    if tab is None:
        return
    if getattr(tab, "xform", None):
        _xform_draw(tab)
        tab.canvas.lift("xform")
        return
    m = getattr(tab, "selarr", None)
    if m is None and getattr(tab, "sel", None):
        try:
            m = E.sel_mask(tab.psd.size, tab.sel)
        except Exception:
            m = None
    if m is not None and np.asarray(m, bool).any():
        xform_start(tab, silent=True)
        if not silent:
            tab.studio.status("变换控件已显示（框住选区）：拉方块=缩放 · 框内拖动=移动 · Enter 应用")
        return
    lay = active_layer(tab)
    if lay is None or lay.is_group():
        tab.studio.status("显示变换控件：先选中一个像素图层")
        return
    im, left, top = E.layer_pixels(lay)
    if im is None:
        tab.studio.status("显示变换控件：这个图层没有像素")
        return
    a = np.asarray(im)[..., 3]
    ys, xs = np.nonzero(a > 0)
    if len(xs):
        bb = (int(left) + int(xs.min()), int(top) + int(ys.min()),
              int(left) + int(xs.max()) + 1, int(top) + int(ys.max()) + 1)
    else:
        w, h = tab.psd.size
        bb = (0, 0, w, h)
    tab.xform = {"mask": None, "mode": "layer", "layer": lay, "bbox": bb,
                 "sx": 1.0, "sy": 1.0, "angle": 0.0, "tx": 0.0, "ty": 0.0,
                 "drag": None}
    tab.sel_drag = False
    _xform_draw(tab)
    tab.canvas.lift("xform")
    if silent:
        return
    tab.studio.status(f"变换控件已显示（{bb[2] - bb[0]}×{bb[3] - bb[1]}）：拉方块=缩放 · "
                      f"框内拖动=移动 · 框外拖动=旋转 · Enter 应用 · Esc 关闭")


def refresh_transform_widget(tab):
    """换图层后把变换框跟到新图层（开关是开着的才做）。"""
    if tab is None:
        return
    opts = getattr(getattr(tab, "studio", None), "tool_opts", {}).get("移动工具", {})
    if not opts.get("显示变换控件"):
        return
    if getattr(tab, "xform", None):
        if tab.xform.get("drag"):
            return
        xform_cancel(tab, silent=True)
    widget_start(tab, silent=True)


def widget_end(tab):
    if tab is None:
        return
    if getattr(tab, "xform", None):
        xform_cancel(tab, silent=True)
        tab.studio.status("变换控件已隐藏")


_xform_status = ("变换选区：框内拖动=移动 · 拉白色手柄=缩放 · 框外/按住 Alt 拖动=旋转"
                 " · Enter 应用 · Esc 取消")


def xform_start(tab, silent=False):
    if tab is None:
        return
    if getattr(tab, "xform", None):
        xform_cancel(tab)
    m = getattr(tab, "selarr", None)
    if m is None and getattr(tab, "sel", None):
        m = E.sel_mask(tab.psd.size, tab.sel)
    if m is None or not np.asarray(m, bool).any():
        tab.studio.status("先画一个选区，再变换选区")
        return
    bb = mask_bbox(m)
    if bb is None:
        tab.studio.status("选区是空的，没法变换")
        return
    tab.xform = {"mask": np.asarray(m, bool).copy(), "bbox": bb, "sx": 1.0, "sy": 1.0,
                 "angle": 0.0, "tx": 0.0, "ty": 0.0, "drag": None}
    tab.sel_drag = False
    _xform_draw(tab)
    if not silent:
        tab.studio.status(_xform_status)


def xform_cancel(tab, silent=False):
    if not getattr(tab, "xform", None):
        return
    tab.canvas.delete("xform")
    tab.xform = None
    try:
        tab.canvas.configure(cursor="crosshair")
    except Exception:
        pass
    if not silent:
        tab.studio.status("已取消变换选区")


def xform_commit(tab):
    xf = getattr(tab, "xform", None)
    if not xf:
        return
    import math
    (cx, cy), th, sx, sy, tx, ty = _xform_geom(tab)
    c, s = math.cos(th), math.sin(th)
    A = np.array([[sx * c, -sy * s], [sx * s, sy * c]])
    C = np.array([cx, cy])
    T = np.array([cx + tx, cy + ty])
    M = np.eye(3)
    M[:2, :2] = A
    M[:2, 2] = T - A @ C
    try:
        inv = np.linalg.inv(M)
    except Exception:
        tab.studio.status("变换矩阵不可逆，已取消")
        xform_cancel(tab)
        return
    w, h = tab.psd.size
    if xf.get("mode") == "layer":                 # 变换控件：变换整层像素
        lay = xf.get("layer")
        if lay is None or lay.is_group() or lay not in list(tab.psd):
            lay = active_layer(tab)
        if lay is None:
            tab.studio.status("图层不在了，变换取消")
            xform_cancel(tab, silent=True)
            return
        lim, left, top = E.layer_pixels(lay)
        if lim is None:
            tab.studio.status("这个图层没有像素可变换")
            xform_cancel(tab, silent=True)
            return
        base = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        base.paste(lim, (int(left), int(top)))
        data = (inv[0, 0], inv[0, 1], inv[0, 2], inv[1, 0], inv[1, 1], inv[1, 2])
        try:
            out = base.transform((w, h), Image.AFFINE, data, resample=Image.BICUBIC)
        except Exception as e:
            tab.studio.status(f"变换失败：{type(e).__name__} {e}")
            xform_cancel(tab, silent=True)
            return
        al = np.asarray(out)[..., 3]
        ys, xs = np.nonzero(al > 0)
        if not len(xs):
            tab.studio.status("变换后图层落到了画布外，已取消")
            xform_cancel(tab, silent=True)
            return
        nb = (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1)
        crop = out.crop(nb)
        push_undo(tab)
        new_lay = E.replace_layer(tab.psd, lay, crop, nb[0], nb[1])
        tab.canvas.delete("xform")
        tab.xform = None
        try:
            tab.canvas.configure(cursor="crosshair")
        except Exception:
            pass
        after_edit(tab, new_lay, note=f"图层变换已应用  {nb[2] - nb[0]}×{nb[3] - nb[1]}  "
                                      f"缩放 {sx * 100:.0f}%/{sy * 100:.0f}%  旋转 {xf['angle']:.0f}°")
        return
    im = Image.fromarray((np.asarray(xf["mask"], bool) * 255).astype(np.uint8), "L")
    data = (inv[0, 0], inv[0, 1], inv[0, 2], inv[1, 0], inv[1, 1], inv[1, 2])
    try:
        out = im.transform((w, h), Image.AFFINE, data, resample=Image.BILINEAR)
    except Exception as e:
        tab.studio.status(f"变换失败：{type(e).__name__} {e}")
        xform_cancel(tab)
        return
    m2 = np.asarray(out) > 127
    tab.canvas.delete("xform")
    tab.xform = None
    if not m2.any():
        tab.selarr = None
        tab.sel = None
        tab.sel_pts = None
        tab.canvas.delete("selrect")
        stop_ants(tab)
        tab.studio.status("变换后选区落到了画布外，已清空选区")
        return
    bb = mask_bbox(m2)
    tab.selarr = m2
    tab.sel = bb
    tab.sel_pts = None
    tab._sel_prev = None
    redraw_selection(tab)
    tab.studio.status(f"变换选区已应用  {bb[2]-bb[0]}×{bb[3]-bb[1]}  "
                      f"缩放 {sx * 100:.0f}%/{sy * 100:.0f}%  旋转 {xf['angle']:.0f}°  "
                      f"（{int(m2.sum())} px）")


def _xform_press(tab, event):
    xf = tab.xform
    hit = None
    for k, (hx, hy) in _xform_handles(tab).items():
        cx, cy = hx * tab.scale + tab.ox, hy * tab.scale + tab.oy
        if abs(event.x - cx) <= 12 and abs(event.y - cy) <= 12:
            hit = k
            break
    dx, dy = canvas_to_doc(tab, event.x, event.y)
    (cx, cy), th, sx, sy, tx, ty = _xform_geom(tab)
    if hit:
        xf["drag"] = {"kind": "scale", "h": hit, "p0": (dx, dy),
                      "s0": (sx, sy, tx, ty)}
        return
    inside = _xform_hit_inside(tab, dx, dy)
    alt = bool(event.state & 0x0001)
    if inside and not alt:
        xf["drag"] = {"kind": "move", "p0": (dx, dy), "t0": (tx, ty)}
        tab.canvas.configure(cursor="fleur")
        return
    ang0 = math.atan2(dy - cy - ty, dx - cx - tx)
    xf["drag"] = {"kind": "rotate", "a0": ang0, "angle0": xf["angle"]}
    tab.canvas.configure(cursor="exchange")


def _xform_hit_inside(tab, dx, dy):
    pts = _xform_corners(tab)
    n = len(pts)
    inside = False
    j = n - 1
    for i in range(n):
        xi, yi = pts[i]
        xj, yj = pts[j]
        if (yi > dy) != (yj > dy) and dx < (xj - xi) * (dy - yi) / (yj - yi + 1e-12) + xi:
            inside = not inside
        j = i
    return inside


def _xform_motion(tab, event):
    xf = tab.xform
    d = xf.get("drag")
    if not d:
        return
    import math
    dx, dy = canvas_to_doc(tab, event.x, event.y)
    (cx, cy), th, sx, sy, tx, ty = _xform_geom(tab)
    if d["kind"] == "move":
        xf["tx"] = d["t0"][0] + (dx - d["p0"][0])
        xf["ty"] = d["t0"][1] + (dy - d["p0"][1])
    elif d["kind"] == "rotate":
        a1 = math.atan2(dy - cy - ty, dx - cx - tx)
        deg = math.degrees(a1 - d["a0"]) + d["angle0"]
        if event.state & 0x0001:                      # Shift 吸附 15°
            deg = round(deg / 15.0) * 15.0
        xf["angle"] = deg
    else:
        b = xf["bbox"]
        hw = (b[2] - b[0]) / 2.0 or 1e-6
        hh = (b[3] - b[1]) / 2.0 or 1e-6
        ux, uy, (ax, ay) = _HANDLE_AXES[d["h"]]
        s0x, s0y, t0x, t0y = d["s0"]
        c, s = math.cos(th), math.sin(th)
        anchor = (cx + t0x + s0x * ax * hw * c - s0y * ay * hh * s,
                  cy + t0y + s0x * ax * hw * s + s0y * ay * hh * c)
        gx, gy = dx - anchor[0], dy - anchor[1]
        lx = c * gx + s * gy
        ly = -s * gx + c * gy
        if ux:
            xf["sx"] = max(0.02, abs(lx) / (2 * hw))
        if uy:
            xf["sy"] = max(0.02, abs(ly) / (2 * hh))
        nx = (anchor[0] + (dx if ux else anchor[0])) / 2.0
        ny = (anchor[1] + (dy if uy else anchor[1])) / 2.0
        xf["tx"], xf["ty"] = nx - cx, ny - cy
    _xform_draw(tab)
    tab.studio.status(f"变换选区  缩放 {xf['sx'] * 100:.0f}% × {xf['sy'] * 100:.0f}%  "
                      f"旋转 {xf['angle']:.1f}°  位移 {xf['tx']:+.0f},{xf['ty']:+.0f}")


def _xform_release(tab, event):
    if not getattr(tab, "xform", None):
        return
    if tab.xform.get("drag"):
        tab.xform["drag"] = None
        try:
            tab.canvas.configure(cursor="crosshair")
        except Exception:
            pass



def _sel_paths(tab):
    """选区边界的画布坐标闭合路径（掩膜用真实轮廓，加/减/交也能照形状走）。"""
    if getattr(tab, "selarr", None) is not None:
        m = np.asarray(tab.selarr, bool)
        try:
            from skimage import measure
            paths = []
            # 先补 1px 空白边：掩膜贴着画布边缘时 find_contours 会给开放曲线，
            # 补边后必定闭合，坐标再减回去
            mp = np.pad(m, 1, mode="constant")
            w, h = tab.psd.size
            x1, y1 = tab.ox + w * tab.scale, tab.oy + h * tab.scale
            for c in measure.find_contours(mp.astype(np.float32), 0.5):
                pts = []
                for y, x in c:
                    px = min(max(float(x - 1) * tab.scale + tab.ox, tab.ox), x1)
                    py = min(max(float(y - 1) * tab.scale + tab.oy, tab.oy), y1)
                    pts.append((px, py))
                if len(pts) > 2:
                    paths.append(pts + [pts[0]])
            if paths:
                return paths
        except Exception:
            pass
        bb = mask_bbox(m)
        if bb is None:
            return []
        a = (bb[0] * tab.scale + tab.ox, bb[1] * tab.scale + tab.oy)
        b = (bb[2] * tab.scale + tab.ox, bb[3] * tab.scale + tab.oy)
        return [[a, (b[0], a[1]), b, (a[0], b[1]), a]]
    if getattr(tab, "sel_pts", None):
        pts = [(x * tab.scale + tab.ox, y * tab.scale + tab.oy) for x, y in tab.sel_pts]
        return [pts + [pts[0]]] if len(pts) > 2 else []
    if not getattr(tab, "sel", None):
        return []
    x0, y0, x1, y1 = tab.sel
    a = (x0 * tab.scale + tab.ox, y0 * tab.scale + tab.oy)
    b = (x1 * tab.scale + tab.ox, y1 * tab.scale + tab.oy)
    if getattr(tab, "sel_shape", "rect") == "ellipse":
        import math
        cx, cy = (a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0
        rx, ry = abs(b[0] - a[0]) / 2.0, abs(b[1] - a[1]) / 2.0
        n = 96
        return [[(cx + rx * math.cos(2 * math.pi * i / n),
                  cy + ry * math.sin(2 * math.pi * i / n)) for i in range(n + 1)]]
    return [[a, (b[0], a[1]), b, (a[0], b[1]), a]]


def _ants_runs(paths, phase, on=4.0, period=8.0):
    """把闭合路径按 4px 实 / 4px 空切开，返回若干条黑色短折线坐标。"""
    import math
    runs = []
    for pts in paths:
        cur = []
        acc = 0.0
        for i in range(len(pts) - 1):
            x0, y0 = pts[i]
            x1, y1 = pts[i + 1]
            d = math.hypot(x1 - x0, y1 - y0)
            if d <= 0:
                continue
            s = 0.0
            while s < d:
                g = (acc + s + phase) % period
                if g < on:
                    e = min(d - s, on - g)
                    ax, ay = x0 + (x1 - x0) * s / d, y0 + (y1 - y0) * s / d
                    bx, by = x0 + (x1 - x0) * (s + e) / d, y0 + (y1 - y0) * (s + e) / d
                    if not cur:
                        cur = [(ax, ay)]
                    cur.append((bx, by))
                    s += e
                else:
                    if len(cur) > 1:
                        runs.append(cur)
                    cur = []
                    s += min(d - s, period - g)
            acc += d
        if len(cur) > 1:
            runs.append(cur)
    return runs


def _ants_frame(tab, phase):
    """按当前相位把黑色虚线画上画布（白底线由 redraw_selection 画）。"""
    paths = getattr(tab, "_ants_paths", None)
    if not paths:
        return False
    tab.canvas.delete("ants_dyn")
    runs = _ants_runs(paths, phase)
    for run in runs[:600]:
        flat = [c for p in run for c in p]
        tab.canvas.create_line(flat, fill="#000000", width=1, tags=("selrect", "ants_dyn"))
    return True


def start_ants(tab):
    if getattr(tab, "_ants_job", None):
        return
    tab._ants_phase = getattr(tab, "_ants_phase", 0)

    def tick():
        tab._ants_job = None
        try:
            if not (getattr(tab, "sel", None) or getattr(tab, "selarr", None) is not None):
                return
            tab._ants_phase = (tab._ants_phase + 1) % ANTS_PERIOD
            if not _ants_frame(tab, tab._ants_phase):
                return
            tab._ants_job = tab.canvas.after(ANTS_MS, tick)
        except Exception:
            tab._ants_job = None

    _ants_frame(tab, tab._ants_phase)
    tab._ants_job = tab.canvas.after(ANTS_MS, tick)


def stop_ants(tab):
    job = getattr(tab, "_ants_job", None)
    if job:
        try:
            tab.canvas.after_cancel(job)
        except Exception:
            pass
    tab._ants_job = None


def redraw_selection(tab):
    tab.canvas.delete("selrect")
    paths = _sel_paths(tab)
    tab._ants_paths = paths
    if not paths:
        stop_ants(tab)
        return
    for pts in paths:                    # 白底：黑虚线落在深色画面也看得见
        flat = [c for p in pts for c in p]
        tab.canvas.create_line(flat, fill="#FFFFFF", width=1, tags=("selrect", "ants_base"))
    start_ants(tab)


def tool_kind(tab):
    d = getattr(tab, "tool_def", None)
    if d:
        return d.get("kind", "none")
    return {"选区": "rect", "画笔": "brush", "图章": "stamp"}.get(tab.tool_var.get(), "none")


PAINT_CURSOR = {"brush": "dotbox", "eraser": "dotbox", "stamp": "dotbox"}   # 绘画类光标，首选项里可改


def set_tool(tab, tool):
    """工具箱切换工具：记下定义，同时把旧的四选一变量同步成等效值。"""
    tab.tool_def = tool
    kind = tool.get("kind")
    tab.tool_var.set({"rect": "选区", "ellipse": "选区", "row": "选区", "col": "选区",
                      "lasso": "选区", "poly": "选区",
                      "brush": "画笔", "stamp": "图章", "eraser": "画笔"}.get(kind, kind))
    if getattr(tab, "lbl_tool", None) is not None:
        tab.lbl_tool.configure(text=tool["cn"])
    tab.canvas.configure(cursor={
        "hand": "fleur", "zoom": "crosshair", "move": "fleur",
        "pencil": "pencil", "color-replace": "crosshair", "mixer": "dotbox",
        "pattern-stamp": "dotbox", "blur": "dotbox", "sharpen": "dotbox",
        "smudge": "dotbox", "dodge": "dotbox", "burn": "dotbox", "sponge": "dotbox",
        "spot-heal": "dotbox", "heal": "dotbox", "history-brush": "dotbox",
        "art-history": "dotbox", "bg-eraser": "dotbox", "magic-eraser": "crosshair",
        "bucket": "crosshair", "pen": "crosshair", "free-pen": "crosshair",
        "curve-pen": "crosshair", "add-anchor": "crosshair", "del-anchor": "crosshair",
        "convert-anchor": "crosshair", "path-select": "hand2", "direct-select": "hand2",
        "object-select": "crosshair", "quick-select": "dotbox", "wand": "crosshair",
        "magnetic-lasso": "crosshair", "persp-crop": "crosshair", "slice": "crosshair",
        "slice-select": "hand2", "frame": "crosshair", "sdropper": "crosshair",
        "sampler": "crosshair", "ruler": "crosshair", "note": "xterm", "count": "crosshair",
        "patch": "hand2", "content-move": "fleur", "red-eye": "dotbox",
        "mat-drop": "crosshair",
        **{f"shape-{k}": "crosshair" for k in ("rect", "round", "ellipse", "polygon",
                                               "line", "custom")},
        **{"3d-rotate": "fleur", "3d-scroll": "fleur", "3d-pan": "fleur", "3d-orbit": "fleur"},
        "brush": PAINT_CURSOR["brush"], "eraser": PAINT_CURSOR["eraser"], "stamp": PAINT_CURSOR["stamp"],
        "dropper": "crosshair", "rect": "crosshair", "ellipse": "crosshair",
        "row": "crosshair", "col": "crosshair",
        "lasso": "crosshair", "poly": "crosshair", "crop": "crosshair",
        "gradient": "crosshair",
    }.get(kind, "arrow"))


def _sample_color(tab, dx, dy):
    """吸管：从当前合成结果取色。"""
    try:
        im = LAY.render(tab.psd, tab.styles, masks=getattr(tab, "masks", None))
        x, y = int(dx), int(dy)
        if 0 <= x < im.width and 0 <= y < im.height:
            px = im.getpixel((x, y))
            if len(px) == 3:
                px = px + (255,)
            if px[3] == 0:
                return (255, 255, 255, 255)
            a = px[3] / 255.0
            rgb = tuple(int(round(px[i] * a + 255 * (1 - a))) for i in range(3))
            return rgb + (255,)
    except Exception:
        pass
    return None


def _snap(tab, x, y):
    """参考线/网格 ▸ 对齐网格：开启后坐标吸到网格线交点。"""
    try:
        import psdconfig as _CFG
        if not _CFG.get(None, "guides.snap", False):
            return x, y
        g = max(1, int(_CFG.get(None, "guides.grid_size", 50) or 50))
    except Exception:
        return x, y
    return int(round(x / float(g)) * g), int(round(y / float(g)) * g)


def hit_layer(tab, x, y):
    """按像素透明度命中图层（移动工具「自动选择图层」用）。"""
    try:
        layers = list(tab.psd)
    except Exception:
        return None
    for lay in reversed(layers):
        if getattr(lay, "visible", True) is False:
            continue
        try:
            im, left, top = E.layer_pixels(lay)
        except Exception:
            continue
        if im is None:
            continue
        px, py = int(x - left), int(y - top)
        if 0 <= px < im.width and 0 <= py < im.height:
            try:
                if im.convert("RGBA").getpixel((px, py))[3] > 0:
                    return lay
            except Exception:
                pass
    return None


def on_press(tab, event):
    tab.canvas.focus_set()
    if getattr(tab, "xform", None):        # 变换选区模式下，画布事件交给变换框
        _xform_press(tab, event)
        return
    kind = tool_kind(tab)
    dx, dy = canvas_to_doc(tab, event.x, event.y)
    dx, dy = _snap(tab, dx, dy)
    alt = bool(event.state & 0x0001)

    tid = (getattr(tab, "tool_def", None) or {}).get("id", "") or ""
    if tid.startswith("type"):              # 文字工具：横/直排、普通/蒙版都走 psdtoolkit
        TK.start_text(tab, event)
        return

    if TK.handles(kind):                    # 工具箱里新接入的那批工具（选择/修复/路径/形状/3D…）
        if TK.press(tab, event, dx, dy, alt):
            return

    if kind == "hand":
        tab.pan_drag = (event.x, event.y, tab.ox, tab.oy)
        return
    if kind == "zoom":
        tab.zoom(0.8 if alt else 1.25, event.x, event.y)
        tab.studio.status(f"缩放 {tab.scale * 100:.0f}%")
        return
    if kind == "dropper":                   # 吸管
        col = _sample_color(tab, dx, dy)
        if col is None:
            tab.studio.status("取色失败：这一块没有像素")
            return
        hexs = "#%02X%02X%02X" % col[:3]
        if alt:
            tab.studio.bg_hex = hexs
            tab.studio.status(f"背景色 {hexs}")
        else:
            tab.studio.fg_hex = hexs
            tab.studio.status(f"前景色 {hexs}")
        tab.studio.refresh_swatches()
        try:
            tab.studio.toolbox.refresh_colors()
        except Exception:
            pass
        return
    if kind == "move":                      # 移动图层
        try:      # 首选项 ▸ 工具：自动选择图层
            import psdconfig as _CFG
            if _CFG.get(None, "tools.auto_select", False):
                hitted = hit_layer(tab, dx, dy)
                if hitted is not None:
                    select_layer(tab, hitted)
        except Exception:
            pass
        lay = active_layer(tab)
        if lay is None or not LUI.guard(tab, lay):
            return
        push_undo(tab)
        tab.move_drag = (dx, dy, lay)
        _live_begin(tab, lay)
        return
    if kind in ("rect", "ellipse", "row", "col"):   # 选框（含单行/单列）
        tab.sel_anchor = (dx, dy)
        tab.sel_drag = True
        tab.sel_shape = kind
        if sel_mode_of(tab) == "新选区":     # 加/减/交 模式要保住原选区，释放时再合并
            tab.selarr = None
            tab.sel_pts = None
            tab._sel_prev = None
        else:
            old = getattr(tab, "selarr", None)
            if old is None and getattr(tab, "sel", None):
                old = E.sel_mask(tab.psd.size, tab.sel)
            tab._sel_prev = None if old is None else np.asarray(old, bool).copy()
        return
    if kind == "poly":                      # 多边形套索：逐点单击
        tab.sel_pts = list(getattr(tab, "sel_pts", []) or [])
        if tab.sel_pts and len(tab.sel_pts) > 2:
            sx, sy = tab.sel_pts[0]
            if abs(dx - sx) < 6 and abs(dy - sy) < 6:      # 点回起点 → 闭合
                close_poly(tab)
                return
        tab.sel_pts.append((dx, dy))
        tab.selarr = None
        tab.sel_drag = False
        pv = [(x * tab.scale + tab.ox, y * tab.scale + tab.oy) for x, y in tab.sel_pts]
        tab.canvas.delete("selrect")
        tab.canvas.create_line(pv, fill="#00E5FF", dash=(5, 3), tags="selrect")
        tab.canvas.create_oval(event.x - 2, event.y - 2, event.x + 2, event.y + 2,
                               outline="#00E5FF", tags="selrect")
        return
    if kind == "lasso":                     # 自由套索
        tab.sel_pts = [(dx, dy)]
        tab.sel_drag = True
        tab.sel_shape = "lasso"
        tab.selarr = None
        tab.canvas.delete("selrect")
        return
    if kind == "crop":                      # 裁剪
        tab.crop_drag = (dx, dy)
        tab.sel_drag = True
        tab.sel_shape = "rect"
        return
    if kind == "gradient":                  # 渐变：按下定起点，拖出方向，松手才落图
        lay = active_layer(tab)
        if lay is not None and not LUI.guard(tab, lay):
            return
        tab.grad_drag = (dx, dy)
        tab.canvas.delete("gradpreview")
        return
    if kind in ("brush", "stamp", "eraser"):
        tid0 = (getattr(tab, "tool_def", None) or {}).get("id", "")
        if getattr(tab, "mask_edit", None) is not None:
            import psdmask as _MK
            m = (getattr(tab, "masks", None) or {}).get(tab.mask_edit)
            if m is None:
                tab.studio.status("蒙版已被删除，已退出编辑")
                tab.mask_edit = None
            else:
                try:
                    import psdhistory as _H
                    import time as _t
                    tab._op_t0 = _t.perf_counter()
                    _H.push(tab, "蒙版涂抹")
                except Exception:
                    push_undo(tab)
                tab.paint_points = [(dx, dy)]
                tab.paint_layer = getattr(tab, "mask_edit_layer", None)
                return
        if kind == "stamp" and tid0 == "clone-stamp" and (event.state & 0x0001):
            tab.clone_src = (dx, dy)
            tab.clone_off = None            # 重新取样 → 下一笔重新对齐
            tab.studio.status("仿制图章：仿制源已设在 %d,%d（Alt 再点可重设）" % (dx, dy))
            tab.canvas.delete("clone_mark")
            tab.canvas.create_line(dx * tab.scale + tab.ox - 6, dy * tab.scale + tab.oy,
                                   dx * tab.scale + tab.ox + 6, dy * tab.scale + tab.oy,
                                   fill="#00E5FF", width=1, tags="clone_mark")
            tab.canvas.create_line(dx * tab.scale + tab.ox, dy * tab.scale + tab.oy - 6,
                                   dx * tab.scale + tab.ox, dy * tab.scale + tab.oy + 6,
                                   fill="#00E5FF", width=1, tags="clone_mark")
            return
        if kind == "stamp" and tid0 == "clone-stamp" and getattr(tab, "clone_src", None) is None:
            tab.studio.status("仿制图章：先按住 Alt 在画面上点一下取样，再开始涂")
            return
        lay = active_layer(tab)
        if lay is not None and not LUI.guard(tab, lay):
            return
        if kind == "eraser" and lay is None:
            tab.studio.status("先选一个图层再擦")
            return
        if lay is None:
            psd_name = E.next_layer_name(tab.psd, "画笔层")
            lay = E.add_pixel_layer(tab.psd, Image.new("RGBA", tab.psd.size, (0, 0, 0, 0)),
                                    0, 0, psd_name)
            tab.refresh()
            select_layer(tab, lay)
        push_undo(tab)
        tab.paint_points = [(dx, dy)]
        tab.paint_layer = lay
        if kind == "stamp" and tid0 == "clone-stamp":
            if getattr(tab, "clone_off", None) is None:
                sx, sy = tab.clone_src
                tab.clone_off = (dx - sx, dy - sy)      # 第一笔定偏移，之后一直跟着走
            tab.clone_start = (dx, dy)
        if kind == "eraser":
            _live_begin(tab, lay)
        return
    tab.studio.status(f"{tab.tool_def['cn']}：这个工具还没接画布（先做个占位）")


def close_poly(tab):
    pts = list(getattr(tab, "sel_pts", []) or [])
    if len(pts) < 3:
        tab.sel_pts = None
        tab.canvas.delete("selrect")
        return
    m = E.poly_mask(tab.psd.size, pts)
    if not m.any():
        tab.sel_pts = None
        tab.canvas.delete("selrect")
        tab.studio.status("多边形没围出面积，已取消")
        return
    ys, xs = np.where(m)
    tab.selarr = m
    tab.sel = (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1)
    redraw_selection(tab)
    tab.studio.status(f"选区 {len(pts)} 个顶点  {tab.sel[2]-tab.sel[0]}×{tab.sel[3]-tab.sel[1]}")


def on_motion_paint(tab, event):
    if getattr(tab, "xform", None):
        _xform_motion(tab, event)
        return
    kind = tool_kind(tab)
    if TK.handles(kind):
        ddx, ddy = canvas_to_doc(tab, event.x, event.y)
        if TK.motion(tab, event, ddx, ddy, kind):
            return
    if kind in ("hand", "move") and getattr(tab, "pan_drag", None):
        x0, y0, ox0, oy0 = tab.pan_drag
        tab.ox, tab.oy = ox0 + event.x - x0, oy0 + event.y - y0
        tab.render()
        return

    if kind in ("rect", "ellipse", "crop") and getattr(tab, "sel_drag", False):
        dx, dy = canvas_to_doc(tab, event.x, event.y)
        x0, y0 = tab.sel_anchor if kind != "crop" else tab.crop_drag
        tab.sel = (min(x0, dx), min(y0, dy), max(x0, dx), max(y0, dy))
        redraw_selection(tab)
        return

    if kind in ("row", "col") and getattr(tab, "sel_drag", False):
        dx, dy = canvas_to_doc(tab, event.x, event.y)
        w, h = tab.psd.size
        tab.canvas.delete("selpreview")
        if kind == "row":
            y = min(max(dy, 0), h) * tab.scale + tab.oy
            tab.canvas.create_line(tab.ox, y, w * tab.scale + tab.ox, y, fill="#00E5FF",
                                   width=1, dash=(4, 3), tags="selpreview")
        else:
            x = min(max(dx, 0), w) * tab.scale + tab.ox
            tab.canvas.create_line(x, tab.oy, x, h * tab.scale + tab.oy, fill="#00E5FF",
                                   width=1, dash=(4, 3), tags="selpreview")
        tab.studio.status(f"{'单行' if kind == 'row' else '单列'} y={int(dy)} x={int(dx)}")
        return

    if kind == "lasso" and getattr(tab, "sel_drag", False):
        dx, dy = canvas_to_doc(tab, event.x, event.y)
        tab.sel_pts.append((dx, dy))
        pv = [(x * tab.scale + tab.ox, y * tab.scale + tab.oy) for x, y in tab.sel_pts]
        tab.canvas.delete("selrect")
        tab.canvas.create_line(pv, fill="#00E5FF", dash=(5, 3), tags="selrect")
        return

    if kind == "gradient" and getattr(tab, "grad_drag", None):
        x0, y0 = tab.grad_drag
        dx, dy = canvas_to_doc(tab, event.x, event.y)
        p0 = (x0 * tab.scale + tab.ox, y0 * tab.scale + tab.oy)
        p1 = (dx * tab.scale + tab.ox, dy * tab.scale + tab.oy)
        tab.canvas.delete("gradpreview")
        tab.canvas.create_line(*p0, *p1, fill="#FFFFFF", width=1, dash=(6, 4),
                               tags="gradpreview")
        tab.canvas.create_line(*p0, *p1, fill="#00E5FF", width=1, dash=(6, 4),
                               tags="gradpreview")
        r = 4
        for (px, py) in (p0, p1):
            tab.canvas.create_oval(px - r, py - r, px + r, py + r, outline="#00E5FF",
                                   width=2, tags="gradpreview")
        return

    if kind == "move" and getattr(tab, "move_drag", None) and getattr(tab, "_live_on", False):
        x0, y0, _lay = tab.move_drag
        dx, dy = canvas_to_doc(tab, event.x, event.y)
        _live_move(tab, dx - x0, dy - y0)
        return

    if kind in ("brush", "stamp", "eraser") and getattr(tab, "paint_points", None):
        dx, dy = canvas_to_doc(tab, event.x, event.y)
        last = tab.paint_points[-1]
        tab.paint_points.append((dx, dy))
        if kind == "eraser" and getattr(tab, "_live_on", False):
            _live_dab(tab, last, (dx, dy), erase=True)
            return
        brush = tab.studio.current_brush()
        wpx = max(int(brush["size"] * tab.scale), 1)
        col = "#FFFFFF" if kind == "eraser" else tab.studio.fg_hex
        tab.canvas.create_line(last[0] * tab.scale + tab.ox, last[1] * tab.scale + tab.oy,
                               dx * tab.scale + tab.ox, dy * tab.scale + tab.oy,
                               fill=col, width=wpx, capstyle="round", tags="stroke")
        return


def on_release(tab, event):
    if getattr(tab, "xform", None):
        _xform_release(tab, event)
        return
    kind = tool_kind(tab)
    if TK.handles(kind):
        ddx, ddy = canvas_to_doc(tab, event.x, event.y)
        if TK.release(tab, event, ddx, ddy, kind):
            return

    if kind == "hand" and getattr(tab, "pan_drag", None):
        tab.pan_drag = None
        return

    if kind == "move" and getattr(tab, "move_drag", None):
        _live_clear(tab)
        x0, y0, lay = tab.move_drag
        tab.move_drag = None
        dx, dy = canvas_to_doc(tab, event.x, event.y)
        ddx, ddy = dx - x0, dy - y0
        if abs(ddx) < 0.4 and abs(ddy) < 0.4:
            return
        try:
            new = E.move_layer_pixels(tab.psd, lay, ddx, ddy)
        except Exception as e:
            messagebox.showerror("移动失败", f"{type(e).__name__}: {e}")
            return
        after_edit(tab, new, note=f"移动 {ddx:+.0f},{ddy:+.0f}px")
        return

    if kind == "gradient" and getattr(tab, "grad_drag", None):
        x0, y0 = tab.grad_drag
        tab.grad_drag = None
        tab.canvas.delete("gradpreview")
        dx, dy = canvas_to_doc(tab, event.x, event.y)
        w, h = tab.psd.size
        if abs(dx - x0) < 1.5 and abs(dy - y0) < 1.5:
            dx, dy = x0, y0 + h                # 只点了一下：当整幅竖向拉满
        o = (tab.studio.tool_opts or {}).get("渐变工具", {})
        g = getattr(tab.studio, "grad", None)
        if o.get("反向"):
            g = g.copy() if g else None
            if g:
                g.reverse = not g.reverse
        try:
            GDU.paint(tab, (x0, y0), (dx, dy), grad=g,
                      kind=o.get("类型", "线性"),
                      opacity=float(o.get("不透明度", 100)) / 100.0,
                      mode=o.get("模式", "正常"))
        except Exception as e:
            messagebox.showerror("渐变失败", f"{type(e).__name__}: {e}")
        return

    if getattr(tab, "sel_drag", False):
        tab.sel_drag = False
        if kind == "crop":
            box = getattr(tab, "sel", None)
            tab.sel = None
            tab.canvas.delete("selrect")
            tab.crop_drag = None
            if box and box[2] - box[0] >= 2 and box[3] - box[1] >= 2:
                do_crop(tab, box)
            else:
                tab.studio.status("裁剪框太小，已取消")
            return
        if kind in ("row", "col"):          # 单行 / 单列：单击或拖动落一条 1px 选区
            dx, dy = canvas_to_doc(tab, event.x, event.y)
            w, h = tab.psd.size
            m = np.zeros((h, w), bool)
            if kind == "row":
                yi = min(max(int(round(dy)), 0), h - 1)
                m[yi, :] = True
                label, coord = "单行", f"y={yi}"
            else:
                xi = min(max(int(round(dx)), 0), w - 1)
                m[:, xi] = True
                label, coord = "单列", f"x={xi}"
            tab.canvas.delete("selpreview")
            mode = sel_mode_of(tab)
            if mode != "新选区":
                merged = combine_sel_mask(tab, m)
                bb = mask_bbox(merged)
                if bb is None:
                    tab.sel = None
                    tab.selarr = None
                    tab.sel_pts = None
                    tab.canvas.delete("selrect")
                    stop_ants(tab)
                    tab.studio.status(f"{label}选区{mode}后已为空")
                    tab._sel_prev = None
                    return
                tab.selarr = np.asarray(merged, bool)
                tab.sel = bb
                tab.sel_pts = None
                redraw_selection(tab)
                tab.studio.status(f"{label}选区 · {mode}  {coord}  （{int(tab.selarr.sum())} px）")
            else:
                tab.selarr = m
                tab.sel = mask_bbox(m)
                tab.sel_pts = None
                redraw_selection(tab)
                tab.studio.status(f"{label}选区 · {mode}  {coord}  {w}×1" if kind == "row"
                                  else f"{label}选区 · {mode}  {coord}  1×{h}")
            tab.sel_shape = None
            tab._sel_prev = None
            return
        if kind == "lasso":
            pts = list(getattr(tab, "sel_pts", []) or [])
            tab.sel_pts = None
            if len(pts) >= 3:
                m = E.poly_mask(tab.psd.size, pts)
                m = feather_mask(tab, m)
                if np.asarray(m).any():
                    mode = sel_mode_of(tab)
                    if mode != "新选区":
                        merged = combine_sel_mask(tab, m)
                        bb = mask_bbox(merged)
                        if bb is None:
                            tab.sel = None
                            tab.selarr = None
                            tab.sel_pts = None
                            tab.canvas.delete("selrect")
                            stop_ants(tab)
                            tab.studio.status(f"套索选区{mode}后已为空")
                            return
                        tab.selarr = np.asarray(merged, bool)
                        tab.sel = bb
                        tab.sel_pts = pts if mode == "新选区" else None
                        redraw_selection(tab)
                        tab.studio.status(f"套索选区 · {mode}  {bb[2]-bb[0]}×{bb[3]-bb[1]}  "
                                          f"（{int(tab.selarr.sum())} px）")
                        return
                    tab.selarr = m
                    tab.sel_pts = pts
                    tab.sel = mask_bbox(m)
                    redraw_selection(tab)
                    tab.studio.status(f"套索选区 {tab.sel[2]-tab.sel[0]}×{tab.sel[3]-tab.sel[1]}")
                    return
            tab.canvas.delete("selrect")
            tab.studio.status("套索没围出面积，已取消")
            return

        box = E.sel_box(tab.sel, tab.psd.size)
        if box[2] - box[0] < 2 or box[3] - box[1] < 2:
            tab.sel = None
            tab.canvas.delete("selrect")
            tab.studio.status("选区太小，已取消")
            return
        shape = "椭圆" if kind == "ellipse" else "矩形"
        raw = (E.ellipse_mask(tab.psd.size, box) if kind == "ellipse"
               else E.sel_mask(tab.psd.size, box))
        raw = feather_mask(tab, raw)
        prev = getattr(tab, "_sel_prev", None)
        mode = sel_mode_of(tab)
        if mode != "新选区":
            merged = combine_sel_mask(tab, raw)
            bb = mask_bbox(merged)
            if bb is None:
                tab.sel = None
                tab.selarr = None
                tab.sel_pts = None
                tab.canvas.delete("selrect")
                stop_ants(tab)
                tab.studio.status(f"{shape}选区{mode}后已为空")
                return
            tab.selarr = np.asarray(merged, bool)
            tab.sel = bb
            tab.sel_pts = None
            redraw_selection(tab)
            tab.studio.status(f"{shape}选区 · {mode}  {bb[0]},{bb[1]} → {bb[2]},{bb[3]}  "
                              f"{bb[2]-bb[0]}×{bb[3]-bb[1]}  （{int(tab.selarr.sum())} px）")
            tab._sel_prev = None
            return
        tab.sel = box
        tab.selarr = raw if kind == "ellipse" else None
        tab.sel_pts = None
        tab._sel_prev = None
        redraw_selection(tab)
        tab.studio.status(f"{shape}选区 {box[0]},{box[1]} → {box[2]},{box[3]}  "
                          f"{box[2]-box[0]}×{box[3]-box[1]}")
        return

    if getattr(tab, "mask_edit", None) is not None and getattr(tab, "paint_points", None):
        import psdmask as _MK
        points = tab.paint_points
        tab.paint_points = None
        tab.paint_layer = None
        tab.canvas.delete("stroke")
        m = (getattr(tab, "masks", None) or {}).get(tab.mask_edit)
        if m is None:
            tab.mask_edit = None
            tab.studio.status("蒙版已不存在，已退出编辑")
            tab.refresh()
            return
        brush = tab.studio.current_brush()
        # PS 语义：在蒙版上涂黑=隐藏，涂白=显示；按前景色明度决定落哪一头
        if kind == "eraser":
            value = 255
        else:
            fg = current_color(tab.studio, "fg")
            value = 255 if (0.299 * fg[0] + 0.587 * fg[1] + 0.114 * fg[2]) >= 128 else 0
        _MK.paint(tab, m, points, brush, value, canvas_sel=canvas_sel_of(tab))
        tab._pix_gen = getattr(tab, "_pix_gen", 0) + 1
        tab.mark_dirty()
        try:                                  # 面板里那一小格缩略图立刻跟上
            tab.panel.refresh_mask_cell(tab.mask_edit)
        except Exception:
            pass
        try:
            tab.load_source(None)
        except Exception:
            tab.refresh()
        tab.studio.status(f"蒙版{'擦回显示（白）' if value else '涂抹隐藏（黑）'}  {len(points)} 点"
                          f"  {m.kind}")
        return

    if getattr(tab, "paint_points", None):
        live_arr = tab._live_arr if (kind == "eraser" and getattr(tab, "_live_done", False)) else None
        _live_clear(tab)
        points = tab.paint_points
        tab.paint_points = None
        tab.canvas.delete("stroke")
        tab.render()
        brush = tab.studio.current_brush()
        _tid = (getattr(tab, "tool_def", None) or {}).get("id", "")
        pattern = (tab.studio.current_pattern_image()
                   if (kind == "stamp" and _tid == "pattern-stamp") else None)
        mask = canvas_sel_of(tab)
        try:
            if live_arr is not None:
                # 直接拿拖拽时预览的那张图提交，所见即所得
                lay = tab.paint_layer
                left, top = int(lay.left), int(lay.top)
                w, h = lay.width, lay.height
                crop = Image.fromarray(live_arr, "RGBA").crop((left, top, left + w, top + h))
                new = E.replace_layer(tab.psd, lay, crop, left, top)
            elif kind == "eraser":
                new = E.erase_stroke(tab.psd, tab.paint_layer, points, brush, canvas_sel=mask)
            elif kind == "stamp" and _tid == "clone-stamp":
                new = E.clone_stroke(tab.psd, tab.paint_layer, points, brush,
                                     tab.clone_off, canvas_sel=mask)
            else:
                new = E.brush_stroke(tab.psd, tab.paint_layer, points, brush,
                                     current_color(tab.studio, "fg"), pattern=pattern,
                                     canvas_sel=mask)
        except Exception as e:
            messagebox.showerror("绘制失败", f"{type(e).__name__}: {e}")
            return
        verb = {"eraser": "擦除", "stamp": "图章"}.get(kind, "画笔")
        after_edit(tab, new, note=f"{verb}完成，{len(points)} 个采样点")
        return


def do_crop(tab, box):
    try:
        push_undo(tab)
        E.crop_document(tab.psd, box)
    except Exception as e:
        messagebox.showerror("裁剪失败", f"{type(e).__name__}: {e}")
        return
    tab.sel = None
    tab.selarr = None
    tab.sel_pts = None
    tab.canvas.delete("selrect")
    after_edit(tab, None, note=f"裁剪到 {tab.psd.width}×{tab.psd.height}")


# ---------- 工具栏 ----------

def build_toolbar(tab):
    bar = ttk.Frame(tab)
    bar.pack(side="top", fill="x", before=tab.winfo_children()[0])
    tab.tool_var = tk.StringVar(value="选区")
    tab.tool_def = None
    tab.selarr = None
    tab.sel_pts = None
    tab.sel_shape = "rect"
    ttk.Label(bar, text="当前工具").pack(side="left", padx=(8, 2))
    tab.lbl_tool = ttk.Label(bar, text="矩形选框工具", foreground="#1f4e9c")
    tab.lbl_tool.pack(side="left", padx=(0, 8))

    tab.sw_fg = tk.Canvas(bar, width=20, height=20, bg=tab.studio.fg_hex, highlightthickness=1,
                          highlightbackground="#888")
    tab.sw_fg.pack(side="left", padx=(10, 0))
    tab.sw_fg.bind("<Button-1>", lambda e: tab.studio.choose_color("fg"))
    tab.sw_bg = tk.Canvas(bar, width=20, height=20, bg=tab.studio.bg_hex, highlightthickness=1,
                          highlightbackground="#888")
    tab.sw_bg.pack(side="left", padx=(2, 10))
    tab.sw_bg.bind("<Button-1>", lambda e: tab.studio.choose_color("bg"))

    tab.lbl_brush = ttk.Label(bar, text="画笔 —")
    tab.lbl_brush.pack(side="left", padx=6)
    ttk.Button(bar, text="画笔预设…", command=lambda: BrushDialog(tab.studio)).pack(side="left", padx=2)
    ttk.Button(bar, text="图章预设…", command=lambda: PatternDialog(tab.studio, stamp=True)).pack(side="left", padx=2)
    ttk.Button(bar, text="取消选择", command=lambda: deselect(tab)).pack(side="left", padx=(10, 2))
    tab.studio.refresh_brush_label()


# ---------- 对话框 ----------

class FillDialog(tk.Toplevel):
    def __init__(self, tab, preset_pattern=None):
        super().__init__(tab)
        self.title("填充")
        self.tab = tab
        self.resizable(False, False)
        self.result = None
        f = ttk.Frame(self, padding=12)
        f.pack(fill="both", expand=True)

        ttk.Label(f, text="内容").grid(row=0, column=0, sticky="w", pady=3)
        self.cb = ttk.Combobox(f, state="readonly", width=18,
                               values=["前景色", "背景色", "白色", "黑色", "50% 灰色", "图案", "自定义…"])
        self.cb.set("前景色")
        self.cb.grid(row=0, column=1, pady=3)

        ttk.Label(f, text="图案").grid(row=1, column=0, sticky="w", pady=3)
        self.cb_pat = ttk.Combobox(f, state="readonly", width=18,
                                   values=[p["name"] for p in tab.studio.patterns] or ["（无）"])
        self.cb_pat.set(tab.studio.current_pattern_name())
        self.cb_pat.grid(row=1, column=1, pady=3)

        ttk.Label(f, text="不透明度 %").grid(row=2, column=0, sticky="w", pady=3)
        self.e_op = ttk.Entry(f, width=8)
        self.e_op.insert(0, "100")
        self.e_op.grid(row=2, column=1, sticky="w", pady=3)

        ttk.Label(f, text="混合模式").grid(row=3, column=0, sticky="w", pady=3)
        self.cb_mode = ttk.Combobox(f, state="readonly", width=18, values=E.BLEND_MODES)
        self.cb_mode.set("正常")
        self.cb_mode.grid(row=3, column=1, pady=3)

        ttk.Label(f, text="应用范围").grid(row=4, column=0, sticky="w", pady=3)
        self.cb_scope = ttk.Combobox(f, state="readonly", width=18, values=["选区（或无选区=整层）", "整个图层"])
        self.cb_scope.set("选区（或无选区=整层）")
        self.cb_scope.grid(row=4, column=1, pady=3)

        btns = ttk.Frame(f)
        btns.grid(row=5, column=0, columnspan=2, pady=(10, 0), sticky="e")
        ttk.Button(btns, text="取消", command=self.destroy).pack(side="right", padx=4)
        ttk.Button(btns, text="确定", command=self.ok).pack(side="right")
        self.grab_set()
        polish(self)
        polish(self)

    def ok(self):
        try:
            op = float(self.e_op.get()) / 100.0
        except ValueError:
            messagebox.showerror("数值无效", "不透明度要填 0–100", parent=self)
            return
        self.result = {"content": self.cb.get(), "opacity": max(min(op, 1.0), 0.0),
                       "mode": self.cb_mode.get(), "limit_sel": not self.cb_scope.get().startswith("整个"),
                       "pattern_name": self.cb_pat.get()}
        self.destroy()


class StrokeDialog(tk.Toplevel):
    def __init__(self, tab):
        super().__init__(tab)
        self.title("描边")
        self.tab = tab
        self.result = None
        f = ttk.Frame(self, padding=12)
        f.pack(fill="both", expand=True)

        ttk.Label(f, text="宽度 px").grid(row=0, column=0, sticky="w", pady=3)
        self.e_w = ttk.Entry(f, width=8)
        self.e_w.insert(0, "3")
        self.e_w.grid(row=0, column=1, pady=3)

        ttk.Label(f, text="位置").grid(row=1, column=0, sticky="w", pady=3)
        self.cb_pos = ttk.Combobox(f, state="readonly", width=12, values=E.POSITIONS)
        self.cb_pos.set("外部")
        self.cb_pos.grid(row=1, column=1, pady=3)

        ttk.Label(f, text="颜色").grid(row=2, column=0, sticky="w", pady=3)
        self.cb_col = ttk.Combobox(f, state="readonly", width=12, values=["前景色", "背景色", "自定义…"])
        self.cb_col.set("前景色")
        self.cb_col.grid(row=2, column=1, pady=3)

        ttk.Label(f, text="不透明度 %").grid(row=3, column=0, sticky="w", pady=3)
        self.e_op = ttk.Entry(f, width=8)
        self.e_op.insert(0, "100")
        self.e_op.grid(row=3, column=1, sticky="w", pady=3)

        ttk.Label(f, text="混合模式").grid(row=4, column=0, sticky="w", pady=3)
        self.cb_mode = ttk.Combobox(f, state="readonly", width=12, values=E.BLEND_MODES)
        self.cb_mode.set("正常")
        self.cb_mode.grid(row=4, column=1, pady=3)

        btns = ttk.Frame(f)
        btns.grid(row=5, column=0, columnspan=2, pady=(10, 0), sticky="e")
        ttk.Button(btns, text="取消", command=self.destroy).pack(side="right", padx=4)
        ttk.Button(btns, text="确定", command=self.ok).pack(side="right")
        self.grab_set()
        polish(self)
        polish(self)

    def ok(self):
        try:
            w = int(self.e_w.get())
            op = float(self.e_op.get()) / 100.0
        except ValueError:
            messagebox.showerror("数值无效", "宽度填整数、不透明度填 0–100", parent=self)
            return
        col = None
        if self.cb_col.get() == "前景色":
            col = current_color(self.tab.studio, "fg")
        elif self.cb_col.get() == "背景色":
            col = current_color(self.tab.studio, "bg")
        else:
            rgb = ask_color(self, "#000000", "描边颜色")
            if not rgb:
                return
            col = tuple(int(v) for v in rgb) + (255,)
        self.result = {"width": max(w, 1), "position": self.cb_pos.get(), "color": col,
                       "opacity": max(min(op, 1.0), 0.0), "mode": self.cb_mode.get()}
        self.destroy()


class TransformDialog(tk.Toplevel):
    def __init__(self, tab):
        super().__init__(tab)
        self.title("自由变换")
        self.result = None
        f = ttk.Frame(self, padding=12)
        f.pack(fill="both", expand=True)
        ttk.Label(f, text="缩放 %").grid(row=0, column=0, sticky="w", pady=3)
        self.e_s = ttk.Entry(f, width=10)
        self.e_s.insert(0, "100")
        self.e_s.grid(row=0, column=1, pady=3)
        ttk.Label(f, text="旋转 度").grid(row=1, column=0, sticky="w", pady=3)
        self.e_a = ttk.Entry(f, width=10)
        self.e_a.insert(0, "0")
        self.e_a.grid(row=1, column=1, pady=3)
        self.v_h = tk.BooleanVar(value=False)
        self.v_v = tk.BooleanVar(value=False)
        ttk.Checkbutton(f, text="水平翻转", variable=self.v_h).grid(row=2, column=0, columnspan=2, sticky="w", pady=2)
        ttk.Checkbutton(f, text="垂直翻转", variable=self.v_v).grid(row=3, column=0, columnspan=2, sticky="w", pady=2)
        btns = ttk.Frame(f)
        btns.grid(row=4, column=0, columnspan=2, pady=(10, 0), sticky="e")
        ttk.Button(btns, text="取消", command=self.destroy).pack(side="right", padx=4)
        ttk.Button(btns, text="确定", command=self.ok).pack(side="right")
        self.grab_set()
        polish(self)
        polish(self)

    def ok(self):
        try:
            s = float(self.e_s.get()) / 100.0
            a = float(self.e_a.get())
        except ValueError:
            messagebox.showerror("数值无效", "缩放、旋转都要填数字", parent=self)
            return
        if not (0.01 <= s <= 8.0):
            messagebox.showerror("范围超限", "缩放请填 1–800 之间的百分比", parent=self)
            return
        self.result = {"scale": s if abs(s - 1.0) > 1e-6 else None,
                       "angle": a if abs(a) > 1e-6 else None,
                       "flip_h": self.v_h.get(), "flip_v": self.v_v.get()}
        self.destroy()


class BrushDialog(tk.Toplevel):
    def __init__(self, studio):
        super().__init__(studio)
        self.title("画笔预设")
        self.studio = studio
        self.resizable(False, False)
        f = ttk.Frame(self, padding=10)
        f.pack(fill="both", expand=True)

        self.lst = tk.Listbox(f, height=10, width=34, exportselection=False)
        self.lst.pack(side="left", fill="both", expand=True)
        for b in studio.brushes:
            self.lst.insert("end", BrushDialog.row_label(b))
        self.lst.selection_set(studio.brush_index)
        self.geometry("560x330")

        right = ttk.Frame(f)
        right.pack(side="left", fill="y", padx=(10, 0))
        ttk.Label(right, text="直径 px").pack(anchor="w")
        self.e_size = ttk.Entry(right, width=8)
        self.e_size.pack(anchor="w", pady=2)
        ttk.Label(right, text="硬度 0–100").pack(anchor="w")
        self.e_hard = ttk.Entry(right, width=8)
        self.e_hard.pack(anchor="w", pady=2)
        ttk.Label(right, text="不透明度 %").pack(anchor="w")
        self.e_op = ttk.Entry(right, width=8)
        self.e_op.pack(anchor="w", pady=2)
        ttk.Label(right, text="间距 %").pack(anchor="w")
        self.e_sp = ttk.Entry(right, width=8)
        self.e_sp.pack(anchor="w", pady=2)
        self.lst.bind("<<ListboxSelect>>", self.load_sel)

        btns = ttk.Frame(f)
        btns.pack(side="bottom", fill="x", pady=(8, 0))
        ttk.Button(btns, text="从 ABR 载入…", command=self.load_abr).pack(side="left", padx=3)
        ttk.Button(btns, text="关闭", command=self.destroy).pack(side="right", padx=6)
        self.update_idletasks()
        self.geometry(f"{max(self.winfo_reqwidth(), 640)}x{self.winfo_reqheight()}")
        ttk.Button(btns, text="应用", command=self.apply).pack(side="right", padx=3)
        ttk.Button(btns, text="删除", command=self.delete).pack(side="right", padx=3)
        ttk.Button(btns, text="新建预设", command=self.add).pack(side="right", padx=3)
        self.load_sel()
        self.grab_set()
        polish(self)
        polish(self)

    def load_abr(self):
        path = filedialog.askopenfilename(
            parent=self, title="选择 Photoshop 画笔集",
            filetypes=[("Photoshop 画笔集", "*.abr"), ("所有文件", "*.*")])
        if not path:
            return
        try:
            recs = AR.load(path)
        except Exception as e:
            messagebox.showerror("ABR 载入失败", f"{type(e).__name__}: {e}", parent=self)
            return
        if not recs:
            messagebox.showinfo("没有笔尖", "这个 ABR 里没有可用的取样笔刷（可能只有计算笔刷）。", parent=self)
            return
        added = 0
        for r in recs:
            preset = AR.to_preset(r)
            self.studio.brushes.append(preset)
            self.lst.insert("end", BrushDialog.row_label(preset))
            added += 1
        self.lst.selection_clear(0, "end")
        self.lst.selection_set(self.lst.size() - 1)
        self.studio.brush_index = len(self.studio.brushes) - 1
        self.studio.refresh_brush_label()
        self.load_sel()
        try:
            AR.save_presets(self.studio.brushes, BrushDialog.preset_path())
        except Exception:
            pass
        self.studio.status(f"从 ABR 载入 {added} 支画笔（{os.path.basename(path)}）")

    @staticmethod
    def row_label(b):
        if b.get("tip") is not None:
            return f"{b['name']}  {int(b['size'] * b.get('ar', 1))}×{int(b['size'])}px 笔尖"
        return f"{b['name']}  {int(b['size'])}px 硬度{int(b['hardness'] * 100)}%"

    @staticmethod
    def preset_path():
        return os.path.expanduser("~/.psdstudio_brushes.npz")

    def reload_list(self):
        self.lst.delete(0, "end")
        for b in self.studio.brushes:
            self.lst.insert("end", BrushDialog.row_label(b))

    def load_sel(self, _=None):
        sel = self.lst.curselection()
        idx = sel[0] if sel else self.studio.brush_index
        b = self.studio.brushes[idx]
        if sel:                                  # 选中即切换当前画笔
            self.studio.brush_index = idx
            self.studio.refresh_brush_label()
        for e, key, mul in ((self.e_size, "size", 1), (self.e_hard, "hardness", 100),
                            (self.e_op, "opacity", 100), (self.e_sp, "spacing", 1)):
            e.delete(0, "end")
            e.insert(0, str(int(b[key] * mul)))

    def collect(self):
        b = {"name": "自定义", "size": float(self.e_size.get()), "hardness": float(self.e_hard.get()) / 100.0,
             "opacity": float(self.e_op.get()) / 100.0, "spacing": float(self.e_sp.get())}
        return b

    def apply(self):
        try:
            b = self.collect()
        except ValueError:
            messagebox.showerror("数值无效", "四个参数都要填数字", parent=self)
            return
        sel = self.lst.curselection()
        if sel:
            self.studio.brushes[sel[0]].update({"size": b["size"], "hardness": b["hardness"],
                                                "opacity": b["opacity"], "spacing": b["spacing"]})
            self.studio.brush_index = sel[0]
        self.studio.refresh_brush_label()
        self.studio.status(f"画笔：{self.studio.current_brush()['name']} {int(b['size'])}px")

    def add(self):
        try:
            b = self.collect()
        except ValueError:
            return
        name = simpledialog.askstring("新建预设", "名称：", initialvalue=f"自定义 {len(self.studio.brushes)+1}", parent=self)
        if not name:
            return
        b["name"] = name
        self.studio.brushes.append(b)
        self.lst.insert("end", BrushDialog.row_label(b))
        self.lst.selection_clear(0, "end")
        self.lst.selection_set("end")
        self.studio.brush_index = len(self.studio.brushes) - 1
        self.studio.refresh_brush_label()
        self.load_sel()

    def delete(self):
        if len(self.studio.brushes) <= 1:
            messagebox.showinfo("提示", "至少保留一个预设", parent=self)
            return
        sel = self.lst.curselection()
        if not sel:
            return
        i = sel[0]
        self.studio.brushes.pop(i)
        self.studio.brush_index = max(0, min(i, len(self.studio.brushes) - 1))
        self.lst.delete(i)
        self.load_sel()
        self.studio.refresh_brush_label()


class PatternDialog(tk.Toplevel):
    def __init__(self, studio, stamp=False):
        super().__init__(studio)
        self.title("图章预设" if stamp else "图案预设")
        self.studio = studio
        self.result = None
        f = ttk.Frame(self, padding=10)
        f.pack(fill="both", expand=True)
        self.lst = tk.Listbox(f, height=10, width=36, exportselection=False)
        self.lst.pack(side="left", fill="both", expand=True)
        self.geometry("560x330")
        self.reload()
        right = ttk.Frame(f)
        right.pack(side="left", fill="y", padx=(10, 0))
        ttk.Button(right, text="从文件载入…", command=self.load_file).pack(fill="x", pady=2)
        ttk.Button(right, text="设为当前", command=self.set_current).pack(fill="x", pady=2)
        ttk.Button(right, text="删除", command=self.delete).pack(fill="x", pady=2)
        btns = ttk.Frame(f)
        btns.pack(side="bottom", fill="x", pady=(8, 0))
        ttk.Button(btns, text="关闭", command=self.destroy).pack(side="right")
        self.grab_set()
        polish(self)
        polish(self)

    def reload(self):
        self.lst.delete(0, "end")
        for p in self.studio.patterns:
            self.lst.insert("end", f"{p['name']}  {p['image'].width}×{p['image'].height}")
        if self.studio.patterns:
            self.lst.selection_set(self.studio.pattern_index)

    def load_file(self):
        path = filedialog.askopenfilename(
            filetypes=[("图片", "*.png *.jpg *.jpeg *.bmp *.gif *.webp *.tif *.tiff"), ("全部", "*")], parent=self)
        if not path:
            return
        try:
            im = Image.open(path)
            im.load()
        except Exception as e:
            messagebox.showerror("载入失败", str(e), parent=self)
            return
        name = simpledialog.askstring("图案名称", "名称：", initialvalue=os.path.splitext(os.path.basename(path))[0], parent=self)
        if not name:
            return
        self.studio.patterns.append({"name": name, "image": E.pattern_from_image(im)})
        self.studio.pattern_index = len(self.studio.patterns) - 1
        self.reload()

    def set_current(self):
        sel = self.lst.curselection()
        if not sel:
            return
        self.studio.pattern_index = sel[0]
        self.studio.status(f"当前图案：{self.studio.patterns[sel[0]]['name']}")
        self.destroy()

    def delete(self):
        sel = self.lst.curselection()
        if not sel:
            return
        self.studio.patterns.pop(sel[0])
        self.studio.pattern_index = 0
        self.reload()


class HistoryDialog(tk.Toplevel):
    def __init__(self, tab):
        super().__init__(tab)
        self.title("历史记录")
        f = ttk.Frame(self, padding=10)
        f.pack(fill="both", expand=True)
        ttk.Label(f, text=f"可撤销 {len(tab.undo)} 步，可重做 {len(tab.redo)} 步").pack(anchor="w")
        box = tk.Listbox(f, height=10, width=40)
        box.pack(fill="both", expand=True, pady=6)
        for i, _ in enumerate(tab.undo, 1):
            box.insert("end", f"{i}. 历史状态（快照 {i}）")
        ttk.Button(f, text="关闭", command=self.destroy).pack(anchor="e")
        polish(self)


class PrefsDialog(tk.Toplevel):
    def __init__(self, studio):
        super().__init__(studio)
        self.title("首选项")
        rows = [
            ("撤销步数上限", "10 步（每步为整份 PSD 快照）"),
            ("画笔预设", f"{len(studio.brushes)} 个"),
            ("图案 / 图章预设", f"{len(studio.patterns)} 个"),
            ("剪贴板", studio.clipboard.info()),
            ("渲染后端", "X11 / Xvfb，Tk Canvas + PIL"),
            ("打印通道", "lp → termux-open(PDF)"),
            ("合成回退", "psd-tools 合成失败时按图层手动叠加（不含混合模式与样式）"),
        ]
        f = ttk.Frame(self, padding=12)
        f.pack(fill="both", expand=True)
        for i, (k, v) in enumerate(rows):
            ttk.Label(f, text=k).grid(row=i, column=0, sticky="w", pady=3, padx=(0, 12))
            ttk.Label(f, text=v).grid(row=i, column=1, sticky="w", pady=3)
        ttk.Button(f, text="关闭", command=self.destroy).grid(row=len(rows), column=1, sticky="e", pady=(10, 0))
        polish(self)


class ShortcutsDialog(tk.Toplevel):
    def __init__(self, studio):
        super().__init__(studio)
        self.title("键盘快捷键")
        rows = [
            ("撤销 / 重做", "Ctrl+Z / Ctrl+Shift+Z"),
            ("剪切 / 复制 / 复制合并 / 粘贴", "Ctrl+X / Ctrl+C / Ctrl+Shift+C / Ctrl+V"),
            ("清除选区像素", "Delete"),
            ("填充（对话框）", "Shift+F5"),
            ("前景色填充 / 背景色填充", "Alt+Backspace / Ctrl+Backspace"),
            ("描边…", "Ctrl+Alt+O"),
            ("自由变换…", "Ctrl+T"),
            ("水平翻转 / 垂直翻转", "Ctrl+Alt+H / Ctrl+Alt+V"),
            ("旋转 90° 顺 / 逆", "Ctrl+] / Ctrl+["),
            ("清除选区", "Ctrl+D 取消选区 / Del 清像素"),
            ("放大 / 缩小 / 适应窗口 / 100%", "滚轮/双指 · 0 适应 · 1 实际像素"),
        ]
        f = ttk.Frame(self, padding=12)
        f.pack(fill="both", expand=True)
        for i, (k, v) in enumerate(rows):
            ttk.Label(f, text=k).grid(row=i, column=0, sticky="w", pady=2, padx=(0, 14))
            ttk.Label(f, text=v).grid(row=i, column=1, sticky="w", pady=2)
        ttk.Button(f, text="关闭", command=self.destroy).grid(row=len(rows), column=1, sticky="e", pady=(10, 0))
        polish(self)


# ---------- 菜单装配 ----------

def _open_prefs(studio):
    import psdconfig_ui as CUI
    return CUI.open_prefs(studio)


def build_edit_menu(studio, bar):
    m = tk.Menu(bar, tearoff=0)
    m.add_command(label="撤销", accelerator="Ctrl+Z", command=lambda: with_tab(studio, do_undo))
    m.add_command(label="重做", accelerator="Ctrl+Shift+Z", command=lambda: with_tab(studio, do_redo))
    m.add_command(label="历史记录…", command=lambda: with_tab(studio, lambda t: HistoryDialog(t)))
    m.add_separator()
    m.add_command(label="剪切", accelerator="Ctrl+X", command=lambda: with_tab(studio, lambda t: copy_selection(t, cut=True)))
    m.add_command(label="复制", accelerator="Ctrl+C", command=lambda: with_tab(studio, copy_selection))
    m.add_command(label="复制合并", accelerator="Ctrl+Shift+C",
                  command=lambda: with_tab(studio, lambda t: copy_selection(t, merged=True)))
    m.add_command(label="粘贴", accelerator="Ctrl+V", command=lambda: with_tab(studio, paste_clipboard))
    m.add_command(label="清除选区像素", accelerator="Delete", command=lambda: with_tab(studio, clear_selection))
    m.add_command(label="清理剪贴板", command=lambda: (studio.clipboard.clear(), studio.status("剪贴板已清空")))
    m.add_command(label="格式刷 (Ctrl+Shift+Alt+B)", accelerator="Ctrl+Shift+Alt+B",
                  command=lambda: with_tab(studio, format_brush))
    m.add_separator()
    m.add_command(label="填充…", accelerator="Shift+F5", command=lambda: with_tab(studio, open_fill))
    m.add_command(label="前景色填充", accelerator="Alt+Backspace",
                  command=lambda: with_tab(studio, lambda t: apply_fill(t, "前景色")))
    m.add_command(label="背景色填充", accelerator="Ctrl+Backspace",
                  command=lambda: with_tab(studio, lambda t: apply_fill(t, "背景色")))
    m.add_command(label="图案填充…", command=lambda: with_tab(studio, lambda t: open_fill(t, pattern=True)))
    m.add_command(label="描边…", accelerator="Ctrl+Alt+O", command=lambda: with_tab(studio, open_stroke))
    m.add_separator()
    m.add_command(label="自由变换…", accelerator="Ctrl+T", command=lambda: with_tab(studio, open_transform))
    m.add_command(label="水平翻转", accelerator="Ctrl+Alt+H", command=lambda: with_tab(studio, lambda t: do_transform(t, flip_h=True)))
    m.add_command(label="垂直翻转", accelerator="Ctrl+Alt+V", command=lambda: with_tab(studio, lambda t: do_transform(t, flip_v=True)))
    m.add_command(label="旋转 90° 顺时针", accelerator="Ctrl+]", command=lambda: with_tab(studio, lambda t: do_transform(t, angle=90)))
    m.add_command(label="旋转 90° 逆时针", accelerator="Ctrl+[", command=lambda: with_tab(studio, lambda t: do_transform(t, angle=-90)))
    m.add_separator()
    m.add_command(label="首选项…", command=lambda: _open_prefs(studio))
    m.add_command(label="键盘快捷键", command=lambda: ShortcutsDialog(studio))
    m.add_command(label="旋转 180°", command=lambda: with_tab(studio, lambda t: do_transform(t, angle=180)))
    m.add_separator()
    m.add_command(label="定义图案…", command=lambda: with_tab(studio, define_pattern))
    m.add_command(label="定义画笔预设…", command=lambda: with_tab(studio, define_brush))
    m.add_command(label="画笔预设…", command=lambda: BrushDialog(studio))
    m.add_command(label="图章预设…", command=lambda: PatternDialog(studio, stamp=True))
    m.add_command(label="图案预设…", command=lambda: PatternDialog(studio))
    m.add_separator()
    m.add_command(label="前景色…", command=lambda: studio.choose_color("fg"))
    m.add_command(label="背景色…", command=lambda: studio.choose_color("bg"))
    m.add_command(label="交换前景/背景色", accelerator="X", command=studio.swap_colors)
    m.add_command(label="恢复默认黑/白", accelerator="D", command=studio.default_colors)
    # 功能区组名（按分隔线切出来的 7 组，顺序一一对应）
    m._group_titles = ["历史记录", "剪贴板", "填充与描边", "变换", "预设", "颜色", "设置"]
    bar.add_cascade(label="编辑", menu=m)
    return m


def with_tab(studio, fn):
    tab = studio.current()
    if tab is None:
        studio.status("没有打开的文档")
        return None
    return fn(tab)


def open_fill(tab, pattern=False):
    dlg = FillDialog(tab)
    if pattern:
        dlg.cb.set("图案")
    tab.wait_window(dlg)
    if not dlg.result:
        return False
    r = dlg.result
    pat = None
    if r["content"] == "图案":
        pat = tab.studio.pattern_image_by_name(r["pattern_name"])
        if pat is None:
            tab.studio.status("没有可用图案，先在「图案预设…」里载入")
            return False
    return apply_fill(tab, r["content"], r["opacity"], r["mode"], pattern=pat, limit_sel=r["limit_sel"])


def open_stroke(tab):
    dlg = StrokeDialog(tab)
    tab.wait_window(dlg)
    if not dlg.result:
        return False
    r = dlg.result
    return apply_stroke(tab, r["width"], r["position"], r["color"], r["opacity"], r["mode"])


def open_transform(tab):
    dlg = TransformDialog(tab)
    tab.wait_window(dlg)
    if not dlg.result:
        return False
    r = dlg.result
    return do_transform(tab, r["scale"], r["angle"], r["flip_h"], r["flip_v"])


def delete_path_key(tab):
    """Delete 键：钢笔/路径工具下删掉当前选中的那条路径。"""
    kind = tool_kind(tab)
    if kind not in ("pen", "free-pen", "curve-pen", "path-select", "direct-select"):
        return
    idx = getattr(tab, "_path_sel", None)
    if idx is None:
        idx = TK._st(tab).get("pen_cur")
    if idx is None:
        tab.studio.status("没有选中的路径（面板里点一条再按 Delete）")
        return
    tab._path_sel = idx
    TK._pen_method(tab, "del")


def bind_keys(studio):
    binds = {
        "<Delete>": lambda: with_tab(studio, delete_path_key),
        "<Control-z>": lambda: with_tab(studio, do_undo),
        "<Control-Shift-z>": lambda: with_tab(studio, do_redo),
        "<Control-x>": lambda: with_tab(studio, lambda t: copy_selection(t, cut=True)),
        "<Control-c>": lambda: with_tab(studio, copy_selection),
        "<Control-Shift-c>": lambda: with_tab(studio, lambda t: copy_selection(t, merged=True)),
        "<Control-v>": lambda: with_tab(studio, paste_clipboard),
        "<Delete>": lambda: with_tab(studio, clear_selection),
        "<Shift-F5>": lambda: with_tab(studio, open_fill),
        "<Alt-BackSpace>": lambda: with_tab(studio, lambda t: apply_fill(t, "前景色")),
        "<Control-BackSpace>": lambda: with_tab(studio, lambda t: apply_fill(t, "背景色")),
        "<Control-Alt-o>": lambda: with_tab(studio, open_stroke),
        "<Control-t>": lambda: with_tab(studio, open_transform),
        "<Control-Alt-h>": lambda: with_tab(studio, lambda t: do_transform(t, flip_h=True)),
        "<Control-Alt-v>": lambda: with_tab(studio, lambda t: do_transform(t, flip_v=True)),
        "<Control-bracketright>": lambda: with_tab(studio, lambda t: do_transform(t, angle=90)),
        "<Control-bracketleft>": lambda: with_tab(studio, lambda t: do_transform(t, angle=-90)),
        "<Control-d>": lambda: with_tab(studio, clear_sel_only),
        "<Control-k>": lambda: _open_prefs(studio),          # PS：Ctrl+K 打开首选项
        "<Return>": lambda: _pen_enter(studio),
    }
    def _wrap(f):
        def go(event=None):
            # 对话框开着时不抢快捷键，避免键盘输入/回车被填充、描边抢走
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


def _pen_enter(studio):
    """钢笔工具下回车 = 结束当前路径（保持开放）；别的工具里回车不抢。"""
    tab = studio.current()
    if tab is None:
        return
    kind = tool_kind(tab)
    if kind in ("pen", "curve-pen", "free-pen"):
        TK.end_path(tab)


def clear_sel_only(tab):
    tab.sel = None
    tab.selarr = None
    tab.sel_pts = None
    tab.canvas.delete("selrect")
    tab.studio.status("已取消选区")
