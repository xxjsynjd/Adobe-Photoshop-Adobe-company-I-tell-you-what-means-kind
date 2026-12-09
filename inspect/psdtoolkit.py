#!/usr/bin/env python3
"""psdtoolkit —— PhotoForge 工具箱内核

把工具箱里原本 "kind=none" 的占位工具真正接到画布上：
智能选择、裁剪/切片/图框、取样标注（取样器/标尺/注释/计数）、修复、历史画笔、
魔术橡皮/背景橡皮/油漆桶、模糊锐化涂抹/减淡加深海绵、钢笔与路径、形状、伪 3D 变形，
以及文字工具的直排与蒙版变体。像素计算全在这里，界面层 psdedit_ui 只负责转发事件。

约定：所有坐标都是文档坐标（canvas_to_doc 之后），返回值 True 表示事件已被本模块处理。
"""
import os
import math
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageChops, ImageFont

import psdedit as E

HANDLED = {
    # 选择
    "wand", "object-select", "quick-select", "magnetic-lasso",
    # 裁剪 / 切片 / 图框
    "persp-crop", "slice", "slice-select", "frame",
    # 取样与标注
    "sdropper", "sampler", "ruler", "note", "count",
    # 修复
    "spot-heal", "heal", "patch", "content-move", "red-eye",
    # 历史
    "history-brush", "art-history",
    # 擦除与填充
    "magic-eraser", "bg-eraser", "bucket", "mat-drop",
    # 画笔变体
    "pencil", "pattern-stamp", "color-replace", "mixer",
    # 调色笔
    "blur", "sharpen", "smudge", "dodge", "burn", "sponge",
    # 路径
    "pen", "free-pen", "curve-pen", "add-anchor", "del-anchor", "convert-anchor",
    "path-select", "direct-select",
    # 形状
    "shape-rect", "shape-round", "shape-ellipse", "shape-polygon",
    "shape-line", "shape-custom",
    # 伪 3D
    "3d-rotate", "3d-scroll", "3d-pan", "3d-orbit",
}


def handles(kind):
    return kind in HANDLED


# ---------------------------------------------------------------- 小工具

def _ui():
    import psdedit_ui as EDU
    return EDU


def _o(tab):
    cn = (getattr(tab, "tool_def", None) or {}).get("cn", "")
    return getattr(tab.studio, "tool_opts", {}).setdefault(cn, {})


def _num(o, key, dflt):
    try:
        return float(o.get(key, dflt))
    except Exception:
        return float(dflt)


def _flag(o, key, dflt=False):
    v = o.get(key, dflt)
    return bool(v)


def _st(tab):
    d = getattr(tab, "_tk", None)
    if d is None:
        d = {}
        tab._tk = d
    return d


def _status(tab, msg):
    try:
        tab.studio.status(msg)
    except Exception:
        pass


def _composite(tab):
    import psdlayers as LAY
    return LAY.render(tab.psd, getattr(tab, "styles", None))


def _active(tab):
    lay = _ui().active_layer(tab)
    if lay is None or lay.is_group():
        return None
    return lay


def _ensure_layer(tab, prefix="画笔层"):
    lay = _active(tab)
    if lay is not None:
        return lay
    lay = E.add_pixel_layer(tab.psd, Image.new("RGBA", tab.psd.size, (0, 0, 0, 0)), 0, 0,
                            E.next_layer_name(tab.psd, prefix))
    try:
        tab.refresh()
        _ui().select_layer(tab, lay)
    except Exception:
        pass
    return lay


def _ctx(tab):
    """当前图层的整画布像素 + 写回所需的位置信息。"""
    lay = _active(tab)
    if lay is None:
        return None
    base, left, top = E.layer_pixels(lay)
    if base is None:
        return None
    full = Image.new("RGBA", tab.psd.size, (0, 0, 0, 0))
    full.paste(base, (int(left), int(top)))
    return {"layer": lay, "left": int(left), "top": int(top), "size": base.size,
            "full": full, "w": tab.psd.width, "h": tab.psd.height}


def _put(tab, ctx, full, note):
    img = full.crop((ctx["left"], ctx["top"],
                     ctx["left"] + ctx["size"][0], ctx["top"] + ctx["size"][1]))
    new = E.replace_layer(tab.psd, ctx["layer"], img, ctx["left"], ctx["top"])
    _ui().after_edit(tab, new, note=note)
    return new


def _mask_of(tab, points, brush=None):
    brush = brush or tab.studio.current_brush()
    try:
        return E.stroke_alpha(tab.psd, points, brush, canvas_sel=_ui().canvas_sel_of(tab))
    except Exception:
        return None


def _ring(tab, x, y, radius_doc, color="#00E5FF"):
    tab.canvas.delete("tkring")
    r = max(radius_doc * tab.scale, 2)
    cx, cy = x * tab.scale + tab.ox, y * tab.scale + tab.oy
    tab.canvas.create_oval(cx - r, cy - r, cx + r, cy + r, outline=color, width=1,
                           dash=(4, 3), tags="tkring")


def commit_sel(tab, mask, label):
    """把掩膜按选项栏的四选一模式并进选区。"""
    EDU = _ui()
    mask = np.asarray(mask, bool)
    if mask.shape != (tab.psd.height, tab.psd.width):
        fixed = np.zeros((tab.psd.height, tab.psd.width), bool)
        hh = min(mask.shape[0], tab.psd.height)
        ww = min(mask.shape[1], tab.psd.width)
        fixed[:hh, :ww] = mask[:hh, :ww]
        mask = fixed
    if not mask.any():
        _status(tab, f"{label}：没有取到选区")
        return False
    mask = EDU.feather_mask(tab, mask)
    mode = EDU.sel_mode_of(tab)
    if mode != "新选区":
        merged = EDU.combine_sel_mask(tab, mask)
        bb = EDU.mask_bbox(merged)
        if bb is None:
            tab.sel = None
            tab.selarr = None
            tab.sel_pts = None
            tab.canvas.delete("selrect")
            EDU.stop_ants(tab)
            _status(tab, f"{label} · {mode} 后已为空")
            return True
        tab.selarr = np.asarray(merged, bool)
        tab.sel = bb
    else:
        tab.selarr = mask
        tab.sel = EDU.mask_bbox(mask)
    tab.sel_pts = None
    EDU.redraw_selection(tab)
    _status(tab, f"{label} · {mode}  {tab.sel[2]-tab.sel[0]}×{tab.sel[3]-tab.sel[1]}"
                  f"  （{int(np.sum(tab.selarr))} px）")
    return True


# ---------------------------------------------------------------- 连通与容差

def _arr(img):
    return np.asarray(img.convert("RGBA"), np.int16)


def _tol_mask(arr, x, y, tol, use_alpha=True):
    """与 (x,y) 像素相差不超过 tol 的掩膜（RGB 最大通道差）。"""
    h, w = arr.shape[:2]
    xi, yi = int(round(x)), int(round(y))
    if not (0 <= xi < w and 0 <= yi < h):
        return None
    seed = arr[yi, xi]
    if use_alpha and seed[3] == 0:
        m = arr[..., 3] <= 8
    else:
        d = np.abs(arr - seed)[..., :3].max(axis=2)
        m = d <= int(max(0, min(255, tol)))
        if use_alpha:
            m &= arr[..., 3] > 0
    return m


def _flood(mask, x, y):
    """扫描线填充：返回 mask 中与 (x,y) 连通的部分。"""
    h, w = mask.shape
    xi, yi = int(round(x)), int(round(y))
    out = np.zeros_like(mask, bool)
    if not (0 <= xi < w and 0 <= yi < h) or not mask[yi, xi]:
        ys, xs = np.where(mask)
        if len(xs) == 0:
            return out
        # 落点不在容差内时，取离落点最近的可填像素当种子
        d2 = (xs - xi) ** 2 + (ys - yi) ** 2
        k = int(np.argmin(d2))
        xi, yi = int(xs[k]), int(ys[k])
    stack = [(xi, yi)]
    while stack:
        x, y = stack.pop()
        if out[y, x] or not mask[y, x]:
            continue
        row = mask[y]
        orow = out[y]
        x0 = x
        while x0 > 0 and row[x0 - 1] and not orow[x0 - 1]:
            x0 -= 1
        x1 = x
        while x1 < w - 1 and row[x1 + 1] and not orow[x1 + 1]:
            x1 += 1
        orow[x0:x1 + 1] = True
        for ny in (y - 1, y + 1):
            if not (0 <= ny < h):
                continue
            seg = mask[ny, x0:x1 + 1] & ~out[ny, x0:x1 + 1]
            if not seg.any():
                continue
            idx = np.nonzero(seg)[0]
            cut = np.nonzero(np.diff(idx) > 1)[0]
            for s in np.r_[idx[0], idx[cut + 1]]:
                stack.append((x0 + int(s), ny))
    return out


def _inpaint(arr_rgb, mask, iters=90):
    """把 mask 内的像素用周边颜色扩散补上（真实填充，不是置灰）。"""
    h, w = mask.shape
    ys, xs = np.where(mask)
    if len(xs) == 0:
        return arr_rgb
    y0, y1 = max(ys.min() - 2, 0), min(ys.max() + 3, h)
    x0, x1 = max(xs.min() - 2, 0), min(xs.max() + 3, w)
    sub = arr_rgb[y0:y1, x0:x1].astype(np.float32)
    m = mask[y0:y1, x0:x1]
    know = (~m).astype(np.float32)
    if know.sum() == 0:
        return arr_rgb
    u = sub * know[..., None]
    mean = u.sum(axis=(0, 1)) / max(know.sum(), 1)
    u[m] = mean
    wgt = know.copy()
    wgt[m] = 1.0
    for _ in range(iters):
        num = np.zeros_like(u)
        den = np.zeros_like(wgt)
        for dy, dx in ((0, 1), (0, -1), (1, 0), (-1, 0)):
            num += np.roll(np.roll(u, dy, 0), dx, 1)
            den += np.roll(np.roll(wgt, dy, 0), dx, 1)
        filled = num / np.maximum(den, 1e-6)[..., None]
        u[m] = filled[m]
    out = arr_rgb.copy()
    out[y0:y1, x0:x1] = np.clip(u, 0, 255).astype(np.uint8)
    return out


# ---------------------------------------------------------------- 智能选择

def _press_wand(tab, x, y, tol, contiguous, all_layers):
    o = _o(tab)
    if all_layers:
        img = _composite(tab).convert("RGBA")
        arr = _arr(img)
        left = top = 0
    else:
        ctx = _ctx(tab)
        if ctx is None:
            _status(tab, "魔棒：先选一个像素图层")
            return True
        arr = _arr(ctx["full"])
        left, top = ctx["left"], ctx["top"]
    m = _tol_mask(arr, x - left, y - top, tol)
    if m is None:
        _status(tab, "魔棒：点在画面外了")
        return True
    if contiguous:
        m = _flood(m, x - left, y - top)
    if left or top:
        full = np.zeros((tab.psd.height, tab.psd.width), bool)
        y0, x0 = max(top, 0), max(left, 0)
        y1 = min(top + m.shape[0], tab.psd.height)
        x1 = min(left + m.shape[1], tab.psd.width)
        if y1 > y0 and x1 > x0:
            full[y0:y1, x0:x1] = m[y0 - top:y1 - top, x0 - left:x1 - left]
        m = full
    return commit_sel(tab, m, "魔棒")


def _press_object(tab, x, y):
    """对象选择：拖框 → 框内主色向外生长。"""
    st = _st(tab)
    st["obj_anchor"] = (x, y)
    st["drag"] = "object"
    return True


def _release_object(tab, x, y):
    st = _st(tab)
    a = st.pop("obj_anchor", None)
    st.pop("drag", None)
    if a is None:
        return True
    o = _o(tab)
    all_layers = _flag(o, "取样所有图层", False)
    tol = _num(o, "容差", 30)
    if all_layers:
        arr = _arr(_composite(tab))
        left = top = 0
    else:
        ctx = _ctx(tab)
        if ctx is None:
            _status(tab, "对象选择：先选一个像素图层")
            return True
        arr = _arr(ctx["full"])
        left, top = ctx["left"], ctx["top"]
    x0, x1 = sorted((int(a[0]) - left, int(x) - left))
    y0, y1 = sorted((int(a[1]) - top, int(y) - top))
    x0, x1 = max(x0, 0), min(x1, arr.shape[1])
    y0, y1 = max(y0, 0), min(y1, arr.shape[0])
    if x1 - x0 < 2 or y1 - y0 < 2:
        _status(tab, "对象选择：框太小")
        return True
    region = arr[y0:y1, x0:x1]
    vis = region[region[..., 3] > 0]
    if len(vis) == 0:
        _status(tab, "对象选择：框里没有像素")
        return True
    median = np.median(vis[:, :3], axis=0).astype(np.int16)
    d = np.abs(arr[..., :3] - median).max(axis=2)
    m = (d <= tol) & (arr[..., 3] > 0)
    m = _flood(m, (x0 + x1) // 2, (y0 + y1) // 2)
    if left or top:
        full = np.zeros((tab.psd.height, tab.psd.width), bool)
        y0b, x0b = max(top, 0), max(left, 0)
        y1b = min(top + m.shape[0], tab.psd.height)
        x1b = min(left + m.shape[1], tab.psd.width)
        full[y0b:y1b, x0b:x1b] = m[y0b - top:y1b - top, x0b - left:x1b - left]
        m = full
    return commit_sel(tab, m, "对象选择")


def _press_quick(tab, x, y):
    st = _st(tab)
    EDU = _ui()
    m = getattr(tab, "selarr", None)
    st["qs"] = np.zeros((tab.psd.height, tab.psd.width), bool) if m is None else np.asarray(m, bool).copy()
    st["qs_pts"] = [(x, y)]
    st["qs_size"] = max(float(tab.studio.current_brush().get("size", 20)), 4)
    _ring(tab, x, y, st["qs_size"] / 2)
    return True


def _motion_quick(tab, x, y):
    st = _st(tab)
    if "qs" not in st:
        return False
    st["qs_pts"].append((x, y))
    _ring(tab, x, y, st["qs_size"] / 2)
    # 落点附近取色相同的连通块并入
    ctx = _ctx(tab)
    if ctx is not None:
        arr = _arr(ctx["full"])
        left, top = ctx["left"], ctx["top"]
        lx, ly = int(x) - left, int(y) - top
        if 0 <= lx < arr.shape[1] and 0 <= ly < arr.shape[0]:
            o = _o(tab)
            m = _tol_mask(arr, lx, ly, _num(o, "容差", 32))
            if m is not None:
                r = max(int(st["qs_size"] / 2), 1)
                yy, xx = np.mgrid[0:arr.shape[0], 0:arr.shape[1]]
                disc = (xx - lx) ** 2 + (yy - ly) ** 2 <= r * r
                m = m & disc
                full = np.zeros((tab.psd.height, tab.psd.width), bool)
                y0b, x0b = max(top, 0), max(left, 0)
                y1b = min(top + m.shape[0], tab.psd.height)
                x1b = min(left + m.shape[1], tab.psd.width)
                if y1b > y0b and x1b > x0b:
                    full[y0b:y1b, x0b:x1b] = m[y0b - top:y1b - top, x0b - left:x1b - left]
                    st["qs"] |= full
    return True


def _release_quick(tab, x, y):
    st = _st(tab)
    m = st.pop("qs", None)
    st.pop("qs_pts", None)
    tab.canvas.delete("tkring")
    if m is None:
        return True
    return commit_sel(tab, m, "快速选择")


def _magnetic(tab, points, arr_rgb):
    """磁性套索：把点沿垂直方向吸到梯度最大的位置（真实的边缘吸附）。"""
    if len(points) < 2:
        return points
    g = np.asarray(Image.fromarray(arr_rgb.astype(np.uint8)).convert("L").filter(
        ImageFilter.FIND_EDGES), np.float32)
    out = []
    for i, (x, y) in enumerate(points):
        j0, j1 = max(i - 1, 0), min(i + 1, len(points) - 1)
        dx = points[j1][0] - points[j0][0]
        dy = points[j1][1] - points[j0][1]
        n = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / n, dx / n
        best, bp = -1, (x, y)
        for t in np.arange(-6, 6.01, 0.5):
            px, py = int(round(x + nx * t)), int(round(y + ny * t))
            if 0 <= py < g.shape[0] and 0 <= px < g.shape[1]:
                v = g[py, px]
                if v > best:
                    best, bp = v, (px, py)
        out.append(bp)
    return out


# ---------------------------------------------------------------- 裁剪 / 切片 / 图框

def _press_persp(tab, x, y):
    st = _st(tab)
    pts = st.setdefault("pc", [])
    if len(pts) >= 4:
        pts.clear()
    pts.append((x, y))
    tab.canvas.delete("pcrect")
    pv = [(px * tab.scale + tab.ox, py * tab.scale + tab.oy) for px, py in pts]
    for i in range(len(pv) - 1):
        tab.canvas.create_line(*pv[i], *pv[i + 1], fill="#00E5FF", dash=(5, 3), tags="pcrect")
    for px, py in pv:
        tab.canvas.create_oval(px - 4, py - 4, px + 4, py + 4, outline="#00E5FF", tags="pcrect")
    _status(tab, f"透视裁剪：已点 {len(pts)}/4 个角（顺时针点四个角，第 4 个点自动拉正）")
    if len(pts) == 4:
        _do_persp(tab, pts)
    return True


def _homography(src, dst):
    """求 3×3 单应矩阵，使 dst 点映射到 src 点（用于 PERSPECTIVE 的逆映射）。"""
    A = []
    b = []
    for (x, y), (u, v) in zip(src, dst):
        A.append([x, y, 1, 0, 0, 0, -u * x, -u * y])
        b.append(u)
        A.append([0, 0, 0, x, y, 1, -v * x, -v * y])
        b.append(v)
    sol, *_ = np.linalg.lstsq(np.asarray(A, float), np.asarray(b, float), rcond=None)
    a, bb, c, d, e, f, g, h = sol
    return np.array([[a, bb, c], [d, e, f], [g, h, 1.0]])


def _persp_coeffs(out_quad, src_quad):
    """PIL PERSPECTIVE 的 8 个系数：输出点 → 源点（transform 就是按这个方向取样的）。"""
    H = _homography(out_quad, src_quad)     # 输出坐标 → 源坐标
    return (H[0, 0], H[0, 1], H[0, 2], H[1, 0], H[1, 1], H[1, 2], H[2, 0], H[2, 1])


def _do_persp(tab, pts):
    st = _st(tab)
    tab.canvas.delete("pcrect")
    st.pop("pc", None)
    (ax, ay), (bx, by), (cx, cy), (dx, dy) = pts
    wtop = math.hypot(bx - ax, by - ay)
    wbot = math.hypot(cx - dx, cy - dy)
    hleft = math.hypot(dx - ax, dy - ay)
    hright = math.hypot(cy - by, cx - bx)
    W = max(int(round(max(wtop, wbot))), 2)
    Hh = max(int(round(max(hleft, hright))), 2)
    out_quad = [(0, 0), (W, 0), (W, Hh), (0, Hh)]
    coeffs = _persp_coeffs(out_quad, pts)
    _ui().push_undo(tab)
    for layer in list(tab.psd):
        base, left, top = E.layer_pixels(layer)
        if base is None:
            continue
        full = Image.new("RGBA", tab.psd.size, (0, 0, 0, 0))
        full.paste(base, (int(left), int(top)))
        warped = full.transform((W, Hh), Image.PERSPECTIVE, coeffs, Image.BICUBIC)
        E.replace_layer(tab.psd, layer, warped, 0, 0)
    tab.psd._record.header.width = int(W)
    tab.psd._record.header.height = int(Hh)
    tab.sel = None
    tab.selarr = None
    tab.sel_pts = None
    _ui().after_edit(tab, None, note=f"透视裁剪拉正为 {W}×{Hh}")


def _press_slice(tab, x, y):
    st = _st(tab)
    st["sl_anchor"] = (x, y)
    st["drag"] = "slice"
    return True


def _release_slice(tab, x, y):
    st = _st(tab)
    a = st.pop("sl_anchor", None)
    st.pop("drag", None)
    if a is None:
        return True
    x0, x1 = sorted((int(a[0]), int(x)))
    y0, y1 = sorted((int(a[1]), int(y)))
    w, h = tab.psd.size
    x0, x1 = max(0, min(x0, w)), max(0, min(x1, w))
    y0, y1 = max(0, min(y0, h)), max(0, min(y1, h))
    if x1 - x0 < 4 or y1 - y0 < 4:
        _status(tab, "切片太小，没建")
        return True
    tab.slices = list(getattr(tab, "slices", []) or [])
    tab.slices.append((x0, y0, x1, y1))
    tab.canvas.delete("tkprev")
    _draw_slices(tab)
    _status(tab, f"切片 {len(tab.slices)}：{x1-x0}×{y1-y0}，共 {len(tab.slices)} 块"
                 f"（选项栏「存储切片…」导出）")
    return True


def _slice_at(tab, x, y):
    for i, (x0, y0, x1, y1) in enumerate(getattr(tab, "slices", []) or []):
        if x0 <= x <= x1 and y0 <= y <= y1:
            return i
    return None


def _press_slice_select(tab, x, y):
    i = _slice_at(tab, x, y)
    if i is None:
        _status(tab, "这个位置没有切片")
        return True
    st = _st(tab)
    st["sl_sel"] = i
    st["sl_grab"] = (x, y, list(tab.slices[i]))
    tab.studio.status(f"选中切片 {i+1}/{len(tab.slices)}")
    return True


def _motion_slice_select(tab, x, y):
    st = _st(tab)
    g = st.get("sl_grab")
    if not g:
        return False
    x0g, y0g, box = g
    dx, dy = x - x0g, y - y0g
    x0, y0, x1, y1 = box
    w, h = tab.psd.size
    nx0 = max(0, min(int(x0 + dx), w - 2))
    ny0 = max(0, min(int(y0 + dy), h - 2))
    nx1 = max(nx0 + 4, min(int(x1 + dx), w))
    ny1 = max(ny0 + 4, min(int(y1 + dy), h))
    tab.slices[st["sl_sel"]] = (nx0, ny0, nx1, ny1)
    _draw_slices(tab)
    return True


def _release_slice_select(tab, x, y):
    st = _st(tab)
    st.pop("sl_grab", None)
    if "sl_sel" in st:
        box = tab.slices[st["sl_sel"]]
        _status(tab, f"切片 {st['sl_sel']+1} 移到 {box[0]},{box[1]}  {box[2]-box[0]}×{box[3]-box[1]}")
    return True


def export_slices(tab, folder=None):
    """把切片按 01.png… 存盘（真实裁切合成结果）。"""
    slices = getattr(tab, "slices", []) or []
    if not slices:
        _status(tab, "还没有切片，先用切片工具拖几块")
        return
    from tkinter import filedialog
    if folder is None:
        folder = filedialog.askdirectory(parent=tab.studio, title="切片存储到哪个文件夹")
        if not folder:
            return
    img = _composite(tab).convert("RGBA")
    made = 0
    for i, box in enumerate(slices, 1):
        try:
            piece = img.crop(tuple(int(v) for v in box))
            path = os.path.join(folder, f"{i:02d}.png")
            piece.save(path)
            made += 1
        except Exception as e:
            _status(tab, f"切片 {i} 存盘失败：{e}")
            return
    _status(tab, f"已存 {made} 个切片到 {folder}")


def _press_frame(tab, x, y):
    st = _st(tab)
    st["fr_anchor"] = (x, y)
    st["drag"] = "frame"
    return True


def _release_frame(tab, x, y):
    st = _st(tab)
    a = st.pop("fr_anchor", None)
    st.pop("drag", None)
    if a is None:
        return True
    x0, x1 = sorted((int(a[0]), int(x)))
    y0, y1 = sorted((int(a[1]), int(y)))
    if x1 - x0 < 6 or y1 - y0 < 6:
        _status(tab, "图框太小，没建")
        return True
    ctx = _ctx(tab)
    if ctx is None:
        _status(tab, "图框：先选一个装着图片的图层，再把框拖出来")
        return True
    o = _o(tab)
    fit = o.get("内容", "适应")
    src = ctx["full"].crop((
        max(int(x0) - ctx["left"], 0), max(int(y0) - ctx["top"], 0),
        min(int(x1) - ctx["left"], ctx["full"].width),
        min(int(y1) - ctx["top"], ctx["full"].height)))
    W, H = x1 - x0, y1 - y0
    scale = min(W / max(src.width, 1), H / max(src.height, 1)) if fit == "适应" else \
        max(W / max(src.width, 1), H / max(src.height, 1))
    new = src.resize((max(int(src.width * scale), 1), max(int(src.height * scale), 1)), E.RESAMPLE)
    canvas_img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ox, oy = (W - new.width) // 2, (H - new.height) // 2
    canvas_img.paste(new, (ox, oy))
    mask = Image.new("L", (W, H), 0)
    ImageDraw.Draw(mask).rectangle([0, 0, W - 1, H - 1], fill=255)
    canvas_img.putalpha(ImageChops.multiply(canvas_img.getchannel("A"), mask))
    full = Image.new("RGBA", tab.psd.size, (0, 0, 0, 0))
    full.paste(canvas_img, (x0, y0))
    _ui().push_undo(tab)
    _put(tab, ctx, full, f"图框 {W}×{H}：图层内容按「{fit}」装满")
    return True


# ---------------------------------------------------------------- 取样与标注

def _annots(tab):
    d = getattr(tab, "_annots", None)
    if d is None:
        d = {"samples": [], "rulers": [], "notes": [], "counts": []}
        tab._annots = d
    return d


def _press_sampler(tab, x, y):
    col = _ui()._sample_color(tab, x, y)
    if col is None:
        _status(tab, "取样器：这里没有像素")
        return True
    a = _annots(tab)["samples"]
    a.append((int(x), int(y), tuple(int(v) for v in col[:3])))
    draw_annots(tab)
    _status(tab, f"取样点 {len(a)}：x={int(x)} y={int(y)}  "
                 f"#%02X%02X%02X" % col[:3] + f"  RGB{tuple(int(v) for v in col[:3])}")
    return True


def clear_samples(tab):
    _annots(tab)["samples"] = []
    draw_annots(tab)
    _status(tab, "取样点已清除")


def _press_ruler(tab, x, y):
    st = _st(tab)
    st["ru"] = (x, y, x, y)
    return True


def _motion_ruler(tab, x, y):
    st = _st(tab)
    if "ru" not in st:
        return False
    x0, y0 = st["ru"][:2]
    st["ru"] = (x0, y0, x, y)
    tab.canvas.delete("tkprev")
    p0 = (x0 * tab.scale + tab.ox, y0 * tab.scale + tab.oy)
    p1 = (x * tab.scale + tab.ox, y * tab.scale + tab.oy)
    tab.canvas.create_line(*p0, *p1, fill="#00E5FF", width=2, tags="tkprev")
    L = math.hypot(x - x0, y - y0)
    ang = math.degrees(math.atan2(-(y - y0), x - x0))
    tab.canvas.create_text(p1[0] + 8, p1[1] - 8, anchor="sw", text=f"{L:.1f}px  {ang:.1f}°",
                           fill="#00E5FF", tags="tkprev")
    _status(tab, f"标尺：长 {L:.1f} px  角度 {ang:.1f}°  （{(x-x0)/max(tab.scale,1e-6):.0f} px 文档）")
    return True


def _release_ruler(tab, x, y):
    st = _st(tab)
    ru = st.pop("ru", None)
    tab.canvas.delete("tkprev")
    if not ru:
        return True
    x0, y0, x1, y1 = ru
    if math.hypot(x1 - x0, y1 - y0) < 3:
        return True
    _annots(tab)["rulers"].append((float(x0), float(y0), float(x1), float(y1)))
    draw_annots(tab)
    return True


def clear_rulers(tab):
    _annots(tab)["rulers"] = []
    draw_annots(tab)
    _status(tab, "标尺线已清除")


def _press_note(tab, x, y):
    from tkinter import simpledialog
    text = simpledialog.askstring("注释", "注释内容：", parent=tab.studio)
    if not text:
        _status(tab, "注释已取消")
        return True
    _annots(tab)["notes"].append((int(x), int(y), text.strip()))
    draw_annots(tab)
    _status(tab, f"已加注释「{text[:16]}」")
    return True


def clear_notes(tab):
    _annots(tab)["notes"] = []
    draw_annots(tab)
    _status(tab, "注释已清除")


def _press_count(tab, x, y):
    a = _annots(tab)["counts"]
    o = _o(tab)
    color = o.get("标记颜色", "#FF3B30")
    a.append((int(x), int(y), color))
    draw_annots(tab)
    _status(tab, f"计数 {len(a)}  （选项栏「清除计数」可归零）")
    return True


def clear_counts(tab):
    _annots(tab)["counts"] = []
    draw_annots(tab)
    _status(tab, "计数已归零")


def draw_annots(tab):
    """把取样点/标尺/注释/计数画到画布上（render 后被 psdstudio 重新调用）。"""
    cv = tab.canvas
    cv.delete("annots")
    s = max(tab.scale, 1e-6)
    a = _annots(tab)
    for i, (x, y, rgb) in enumerate(a["samples"], 1):
        cx, cy = x * s + tab.ox, y * s + tab.oy
        cv.create_line(cx - 6, cy, cx + 6, cy, fill="#00E5FF", width=1, tags="annots")
        cv.create_line(cx, cy - 6, cx, cy + 6, fill="#00E5FF", width=1, tags="annots")
        cv.create_text(cx + 8, cy - 8, anchor="sw", tags="annots", fill="#00E5FF",
                       text=f"{i}: #%02X%02X%02X" % tuple(rgb))
    for (x0, y0, x1, y1) in a["rulers"]:
        p0 = (x0 * s + tab.ox, y0 * s + tab.oy)
        p1 = (x1 * s + tab.ox, y1 * s + tab.oy)
        cv.create_line(*p0, *p1, fill="#FFB000", width=2, tags="annots")
        L = math.hypot(x1 - x0, y1 - y0)
        cv.create_text(p1[0] + 6, p1[1] - 6, anchor="sw", fill="#FFB000", tags="annots",
                       text=f"{L:.0f}px {math.degrees(math.atan2(-(y1-y0), x1-x0)):.0f}°")
    for (x, y, text) in a["notes"]:
        cx, cy = x * s + tab.ox, y * s + tab.oy
        cv.create_rectangle(cx, cy, cx + 14, cy + 14, fill="#FFE66D", outline="#C9A227",
                            tags="annots")
        cv.create_text(cx + 7, cy + 7, text="注", tags="annots", font=("", 8, "bold"))
        cv.create_text(cx + 18, cy + 7, anchor="w", text=text[:24], fill="#1F1F1F",
                       tags="annots")
    _draw_paths(tab)
    for i, (x, y, color) in enumerate(a["counts"], 1):
        cx, cy = x * s + tab.ox, y * s + tab.oy
        r = 8
        cv.create_oval(cx - r, cy - r, cx + r, cy + r, outline=color, width=2, tags="annots")
        cv.create_text(cx, cy, text=str(i), fill=color, tags="annots", font=("", 8, "bold"))
    _draw_slices(tab)


def _draw_slices(tab):
    cv = tab.canvas
    cv.delete("slices")
    s = max(tab.scale, 1e-6)
    for i, (x0, y0, x1, y1) in enumerate(getattr(tab, "slices", []) or [], 1):
        cv.create_rectangle(x0 * s + tab.ox, y0 * s + tab.oy, x1 * s + tab.ox, y1 * s + tab.oy,
                            outline="#00B7FF", dash=(6, 4), tags="slices")
        cv.create_text(x0 * s + tab.ox + 4, y0 * s + tab.oy + 2, anchor="nw", text=f"{i:02d}",
                       fill="#00B7FF", tags="slices")


# ---------------------------------------------------------------- 修复

def _press_retouch(tab, x, y, alt, kind):
    st = _st(tab)
    o = _o(tab)
    if kind == "heal" and alt:                 # Alt 取样
        st["heal_src"] = (x, y)
        _status(tab, f"修复画笔：已取样 {int(x)},{int(y)}")
        return True
    if kind == "patch":
        if getattr(tab, "sel", None) is None and getattr(tab, "selarr", None) is None:
            _status(tab, "修补：先用选框圈一块，再在选区里按住拖到干净的纹理上")
            return True
        st["patch_grab"] = (x, y)
        return True
    if kind == "content-move":
        if getattr(tab, "sel", None) is None and getattr(tab, "selarr", None) is None:
            _status(tab, "内容感知移动：先圈出要搬走的对象")
            return True
        st["cm_grab"] = (x, y)
        return True
    if kind == "heal" and "heal_src" not in st:
        _status(tab, "修复画笔：先按住 Alt 在干净处点一下取样")
        return True
    brush = tab.studio.current_brush()
    _ring(tab, x, y, brush.get("size", 20) / 2)
    st["rt_points"] = [(x, y)]
    st["rt_kind"] = kind
    return True


def _motion_retouch(tab, x, y):
    st = _st(tab)
    if "rt_points" not in st:
        return False
    st["rt_points"].append((x, y))
    brush = tab.studio.current_brush()
    _ring(tab, x, y, brush.get("size", 20) / 2)
    return True


def _release_retouch(tab, x, y):
    st = _st(tab)
    pts = st.pop("rt_points", None)
    kind = st.pop("rt_kind", None)
    tab.canvas.delete("tkring")
    if not pts or kind is None:
        return True
    ctx = _ctx(tab)
    if ctx is None:
        _status(tab, "先选一个像素图层")
        return True
    mask = _mask_of(tab, pts)
    if mask is None or not mask.any():
        return True
    o = _o(tab)
    arr = np.asarray(ctx["full"], np.uint8).copy()
    rgb = arr[..., :3]
    alpha = arr[..., 3]
    m = mask > 0.02
    if kind == "spot-heal" or kind == "red-eye":
        if kind == "red-eye":
            fixed = rgb.astype(np.int16)
            sel = m & (fixed[..., 0] > fixed[..., 1] * 1.5) & (fixed[..., 0] > fixed[..., 2] * 1.5)
            if not sel.any():
                _status(tab, "红眼：这一块没找到明显偏红的瞳孔")
                return True
            base = ((fixed[..., 1].astype(np.int32) + fixed[..., 2]) // 2).astype(np.int16)
            fixed[..., 0] = np.where(sel, base, fixed[..., 0])
            arr[..., :3] = np.clip(fixed, 0, 255).astype(np.uint8)
            _ui().push_undo(tab)
            _put(tab, ctx, Image.fromarray(arr, "RGBA"), f"红眼修正 {int(sel.sum())} px")
            return True
        # 污点修复：只在掩膜内做周边扩散
        rgb2 = _inpaint(rgb, m, iters=60)
        a2 = np.where(m, np.maximum(alpha, 255), alpha).astype(np.uint8)
        out = np.dstack([rgb2, a2])
        _ui().push_undo(tab)
        _put(tab, ctx, Image.fromarray(out, "RGBA"), f"污点修复 {int(m.sum())} px")
        return True
    if kind == "heal":
        src = st.get("heal_src") or (0, 0)
        dx, dy = int(src[0] - pts[0][0]), int(src[1] - pts[0][1])
        shifted = ImageChops.offset(ctx["full"], -dx, -dy)
        sarr = np.asarray(shifted, np.uint8).astype(np.float32)
        # 颜色校正：让取样区和目标区的均值对齐（这就是修复画笔和仿制的差别）
        tm = m & (alpha > 0)
        if tm.any():
            diff = rgb[tm].astype(np.float32).mean(axis=0) - sarr[..., :3][tm].mean(axis=0)
            sarr[..., :3] = np.clip(sarr[..., :3] + diff, 0, 255)
        out = rgb.astype(np.float32) * (1 - mask[..., None]) + \
            sarr[..., :3] * mask[..., None]
        a2 = np.maximum(alpha.astype(np.float32), mask * 255)
        _ui().push_undo(tab)
        _put(tab, ctx, Image.fromarray(np.dstack([np.clip(out, 0, 255), a2]).astype(np.uint8),
                                       "RGBA"), f"修复画笔 {int(m.size and m.sum())} px")
        return True
    return True


def _release_patch(tab, x, y):
    st = _st(tab)
    g = st.pop("patch_grab", None)
    if g is None:
        return True
    ctx = _ctx(tab)
    if ctx is None:
        return True
    sel = _ui().canvas_sel_of(tab)
    if sel is None:
        sel = np.zeros((tab.psd.height, tab.psd.width), bool)
        box = getattr(tab, "sel", None)
        if box:
            x0, y0, x1, y1 = [int(v) for v in box]
            sel[max(y0, 0):max(y1, 0), max(x0, 0):max(x1, 0)] = True
    if not sel.any():
        _status(tab, "修补：选区是空的")
        return True
    dx, dy = int(x - g[0]), int(y - g[1])
    if abs(dx) < 1 and abs(dy) < 1:
        _status(tab, "修补：拖到干净的纹理上再松手")
        return True
    shifted = np.asarray(ImageChops.offset(ctx["full"], -dx, -dy), np.uint8)
    arr = np.asarray(ctx["full"], np.uint8).astype(np.float32)
    s = shifted[..., :3].astype(np.float32)
    m3 = sel[..., None]
    out = arr[..., :3] * (1 - m3) + s * m3
    a = np.maximum(arr[..., 3], sel * 255)
    _ui().push_undo(tab)
    _put(tab, ctx, Image.fromarray(np.dstack([np.clip(out, 0, 255), a]).astype(np.uint8), "RGBA"),
         f"修补：从 ({int(g[0])},{int(g[1])}) 借纹理")
    return True


def _release_content_move(tab, x, y):
    st = _st(tab)
    g = st.pop("cm_grab", None)
    if g is None:
        return True
    ctx = _ctx(tab)
    if ctx is None:
        return True
    sel = _ui().canvas_sel_of(tab)
    if sel is None or not sel.any():
        _status(tab, "内容感知移动：选区是空的")
        return True
    dx, dy = x - g[0], y - g[1]
    if abs(dx) < 1 and abs(dy) < 1:
        _status(tab, "内容感知移动：拖开再松手")
        return True
    arr = np.asarray(ctx["full"], np.uint8).copy()
    content = arr.copy()
    content[~sel] = 0
    moved = np.asarray(ImageChops.offset(Image.fromarray(content, "RGBA"), int(dx), int(dy)),
                       np.uint8)
    hole = _inpaint(arr[..., :3], sel, iters=80)
    keep = moved[..., 3] > 0
    out = hole.astype(np.float32)
    a = arr[..., 3].copy()
    out[keep] = moved[..., :3][keep]
    a = np.maximum(a, moved[..., 3])
    _ui().push_undo(tab)
    _put(tab, ctx, Image.fromarray(np.dstack([np.clip(out, 0, 255), a]).astype(np.uint8), "RGBA"),
         f"内容感知移动 {int(dx):+},{int(dy):+}px（原位置已按周边补上）")
    return True


# ---------------------------------------------------------------- 历史画笔

def _history_image(tab, style=False):
    """取撤销栈里上一个历史状态的合成图（没有历史就用当前）。"""
    try:
        if getattr(tab, "hist", None) and tab.hpos > 0:
            blob = tab.hist[tab.hpos - 1]["blob"]
            psd = E.restore(blob)
            import psdlayers as LAY
            im = LAY.render(psd, getattr(tab, "styles", None)).convert("RGBA")
            if im.size != (tab.psd.width, tab.psd.height):
                im = im.resize((tab.psd.width, tab.psd.height), E.RESAMPLE)
        else:
            im = _composite(tab).convert("RGBA")
    except Exception:
        im = _composite(tab).convert("RGBA")
    if not style:
        return im
    # 艺术画笔：同一份历史像素，但按笔触风格化（压色阶 + 轻微模糊 + 颗粒）
    from PIL import ImageOps
    im2 = im.convert("RGB")
    im2 = ImageOps.posterize(im2, 4)
    im2 = im2.filter(ImageFilter.GaussianBlur(0.8))
    arr = np.asarray(im2, np.int16).astype(np.int16)
    rng = np.random.default_rng(7)
    noise = rng.integers(-14, 15, arr.shape, dtype=np.int16)
    arr = np.clip(arr + noise, 0, 255).astype(np.uint8)
    out = Image.fromarray(arr, "RGB").convert("RGBA")
    out.putalpha(im.getchannel("A"))
    return out


def _press_history(tab, x, y, style):
    st = _st(tab)
    st["hb_src"] = _history_image(tab, style)
    st["hb_points"] = [(x, y)]
    _ring(tab, x, y, tab.studio.current_brush().get("size", 20) / 2,
          color="#FF9F0A" if style else "#00E5FF")
    _status(tab, ("历史记录艺术画笔" if style else "历史记录画笔") +
            "：在要恢复的区域涂抹" + ("（带风格化笔触）" if style else ""))
    return True


def _motion_history(tab, x, y, style):
    st = _st(tab)
    if "hb_points" not in st:
        return False
    st["hb_points"].append((x, y))
    _ring(tab, x, y, tab.studio.current_brush().get("size", 20) / 2,
          color="#FF9F0A" if style else "#00E5FF")
    return True


def _release_history(tab, x, y, style):
    st = _st(tab)
    pts = st.pop("hb_points", None)
    src = st.pop("hb_src", None)
    tab.canvas.delete("tkring")
    if not pts or src is None:
        return True
    ctx = _ctx(tab)
    if ctx is None:
        _status(tab, "历史画笔：先选一个像素图层")
        return True
    mask = _mask_of(tab, pts)
    if mask is None or not mask.any():
        return True
    sarr = np.asarray(src, np.uint8)
    arr = np.asarray(ctx["full"], np.uint8).astype(np.float32)
    m3 = mask[..., None]
    out = arr[..., :3] * (1 - m3) + sarr[..., :3].astype(np.float32) * m3
    a = np.maximum(arr[..., 3], sarr[..., 3] * mask)
    _ui().push_undo(tab)
    _put(tab, ctx, Image.fromarray(np.dstack([np.clip(out, 0, 255), a]).astype(np.uint8), "RGBA"),
         ("艺术画笔恢复" if style else "历史记录恢复") +
         f" {int((mask > 0.02).sum())} px（源：上一历史状态）")


# ---------------------------------------------------------------- 橡皮 / 填充

def _press_magic_eraser(tab, x, y):
    ctx = _ctx(tab)
    if ctx is None:
        _status(tab, "魔术橡皮：先选一个像素图层")
        return True
    o = _o(tab)
    arr = _arr(ctx["full"])
    lx, ly = int(x) - ctx["left"], int(y) - ctx["top"]
    m = _tol_mask(arr, lx, ly, _num(o, "容差", 32), use_alpha=False)
    if m is None or not m.any():
        _status(tab, "魔术橡皮：这里没有像素")
        return True
    if _flag(o, "连续", True):
        m = _flood(m, lx, ly)
    full = np.asarray(ctx["full"], np.uint8).copy()
    full[m, 3] = 0
    _ui().push_undo(tab)
    _put(tab, ctx, Image.fromarray(full, "RGBA"), f"魔术橡皮擦掉 {int(m.sum())} px")
    return True


def _press_bg_eraser(tab, x, y):
    st = _st(tab)
    st["bge_color"] = _ui().current_color(tab.studio, "bg")[:3]
    return _bg_erase(tab, [(x, y)])


def _bg_erase(tab, pts):
    ctx = _ctx(tab)
    if ctx is None:
        return True
    st = _st(tab)
    col = st.get("bge_color") or (255, 255, 255)
    o = _o(tab)
    tol = _num(o, "容差", 30)
    arr = np.asarray(ctx["full"], np.uint8).copy()
    rgb = arr[..., :3].astype(np.int16)
    d = np.abs(rgb - np.asarray(col, np.int16)).max(axis=2)
    similar = d <= int(tol)
    mask = _mask_of(tab, pts)
    if mask is None:
        return True
    m = similar & (mask > 0.02) & (arr[..., 3] > 0)
    if not m.any():
        _status(tab, "背景橡皮擦：这一笔没碰到接近背景色的像素")
        return True
    arr[m, 3] = (arr[m, 3] * (1 - np.clip(mask[m], 0, 1))).astype(np.uint8)
    _ui().push_undo(tab)
    _put(tab, ctx, Image.fromarray(arr, "RGBA"), f"背景橡皮擦 {int(m.sum())} px")
    return True


def _press_bucket(tab, x, y):
    ctx = _ctx(tab, ) if _active(tab) is not None else None
    if ctx is None:
        lay = _ensure_layer(tab)
        try:
            tab.refresh()
        except Exception:
            pass
        ctx = _ctx(tab)
        if ctx is None:
            return True
    o = _o(tab)
    all_layers = _flag(o, "取样所有图层", False)
    if all_layers:
        arr = _arr(_composite(tab).convert("RGBA"))
        left = top = 0
    else:
        arr = _arr(ctx["full"])
        left, top = ctx["left"], ctx["top"]
    lx, ly = int(x) - left, int(y) - top
    m = _tol_mask(arr, lx, ly, _num(o, "容差", 32), use_alpha=False)
    if m is None:
        _status(tab, "油漆桶：这个位置不在画布内")
        return True
    if _flag(o, "连续", True):
        m = _flood(m, lx, ly)
    full = np.zeros((tab.psd.height, tab.psd.width), bool)
    y0, x0 = max(top, 0), max(left, 0)
    y1 = min(top + m.shape[0], tab.psd.height)
    x1 = min(left + m.shape[1], tab.psd.width)
    if y1 > y0 and x1 > x0:
        full[y0:y1, x0:x1] = m[y0 - top:y1 - top, x0 - left:x1 - left]
    if not full.any():
        _status(tab, "油漆桶：没找到可填的区域")
        return True
    content = o.get("填充", "前景色")
    pat = None
    if content == "图案":
        pat = tab.studio.current_pattern_image()
        if pat is None:
            _status(tab, "油漆桶：先载入一个图案")
            return True
    color = (_ui().current_color(tab.studio, "fg") if content != "背景色"
             else _ui().current_color(tab.studio, "bg"))
    _ui().push_undo(tab)
    E.paint_into_layer(tab.psd, ctx["layer"], full, color,
                       opacity=_num(o, "不透明度", 100) / 100.0,
                       mode=o.get("模式", "正常"), pattern=pat)
    new = None
    for l2 in tab.psd:
        if l2.name == ctx["layer"].name and not l2.is_group():
            new = l2
    _ui().after_edit(tab, new, note=f"油漆桶填充 {int(full.sum())} px（{content}，容差 {int(_num(o,'容差',32))}）")
    return True


def _press_mat_drop(tab, x, y):
    st = _st(tab)
    st["md_anchor"] = (x, y)
    st["drag"] = "mat"
    return True


def _release_mat_drop(tab, x, y):
    st = _st(tab)
    a = st.pop("md_anchor", None)
    st.pop("drag", None)
    if a is None:
        return True
    pat = tab.studio.current_pattern_image()
    if pat is None:
        _status(tab, "3D 材质拖放：先载入一个图案当材质")
        return True
    x0, x1 = sorted((int(a[0]), int(x)))
    y0, y1 = sorted((int(a[1]), int(y)))
    w, h = tab.psd.size
    x0, x1 = max(0, x0), min(max(x1, x0 + 2), w)
    y0, y1 = max(0, y0), min(max(y1, y0 + 2), h)
    m = np.zeros((h, w), bool)
    m[y0:y1, x0:x1] = True
    lay = _ensure_layer(tab)
    _ui().push_undo(tab)
    E.paint_into_layer(tab.psd, lay, m, (255, 255, 255, 255), opacity=1.0, pattern=pat)
    new = None
    for l2 in tab.psd:
        if l2.name == lay.name and not l2.is_group():
            new = l2
    _ui().after_edit(tab, new, note=f"材质已贴到 {x1-x0}×{y1-y0} 的区域（图案平铺）")
    return True


# ---------------------------------------------------------------- 画笔变体

def _pencil_paint(tab, ctx, pts):
    o = _o(tab)
    brush = dict(tab.studio.current_brush())
    brush["hardness"] = 1.0
    brush["spacing"] = 8
    mask = E.stroke_alpha(tab.psd, pts, brush, canvas_sel=_ui().canvas_sel_of(tab))
    if mask is None:
        return
    hard = mask > 0.55                            # 硬边：二值化，没有柔边灰阶
    color = np.asarray(_ui().current_color(tab.studio, "fg")[:3], np.uint8)
    arr = np.asarray(ctx["full"], np.uint8).astype(np.float32)
    arr[..., :3][hard] = color
    arr[..., 3][hard] = 255
    _ui().push_undo(tab)
    _put(tab, ctx, Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGBA"),
         f"铅笔（硬边）落笔 {int(hard.sum())} px")


def _press_pencil(tab, x, y):
    st = _st(tab)
    o = _o(tab)
    lay = _ensure_layer(tab, "铅笔层")
    st["pn_ctx"] = _ctx(tab)
    st["pn_points"] = [(x, y)]
    st["pn_auto"] = _flag(o, "自动抹除", False)
    st["pn_start"] = _ui()._sample_color(tab, x, y)
    _ring(tab, x, y, tab.studio.current_brush().get("size", 20) / 2)
    return True


def _motion_pencil(tab, x, y):
    st = _st(tab)
    if "pn_points" not in st:
        return False
    st["pn_points"].append((x, y))
    _ring(tab, x, y, tab.studio.current_brush().get("size", 20) / 2)
    return True


def _release_pencil(tab, x, y):
    st = _st(tab)
    pts = st.pop("pn_points", None)
    ctx = st.pop("pn_ctx", None)
    auto = st.pop("pn_auto", False)
    start = st.pop("pn_start", None)
    tab.canvas.delete("tkring")
    if not pts or ctx is None:
        return True
    if auto and start is not None:
        fg = _ui().current_color(tab.studio, "fg")[:3]
        if max(abs(start[i] - fg[i]) for i in range(3)) <= 24:
            _status(tab, "铅笔自动抹除：起笔压在接近前景色，这一笔改成橡皮")
            _bg_erase(tab, pts)
            return True
    _pencil_paint(tab, ctx, pts)
    return True


def _press_pat_stamp(tab, x, y):
    st = _st(tab)
    st["pst_points"] = [(x, y)]
    st["pst_ctx"] = _ctx(tab) or _ctx(tab)
    if st["pst_ctx"] is None:
        _ensure_layer(tab)
        st["pst_ctx"] = _ctx(tab)
    _ring(tab, x, y, tab.studio.current_brush().get("size", 20) / 2)
    return True


def _motion_pat_stamp(tab, x, y):
    st = _st(tab)
    if "pst_points" not in st:
        return False
    st["pst_points"].append((x, y))
    _ring(tab, x, y, tab.studio.current_brush().get("size", 20) / 2)
    return True


def _release_pat_stamp(tab, x, y):
    st = _st(tab)
    pts = st.pop("pst_points", None)
    ctx = st.pop("pst_ctx", None)
    tab.canvas.delete("tkring")
    if not pts or ctx is None:
        return True
    pat = tab.studio.current_pattern_image()
    if pat is None:
        _status(tab, "图案图章：先在图章预设里载入图案")
        return True
    _ui().push_undo(tab)
    new = E.brush_stroke(tab.psd, ctx["layer"], pts, tab.studio.current_brush(),
                         _ui().current_color(tab.studio, "fg"), pattern=pat,
                         canvas_sel=_ui().canvas_sel_of(tab))
    _ui().after_edit(tab, new, note=f"图案图章落笔 {len(pts)} 点（图案 "
                                    f"{pat.width}×{pat.height}）")
    return True


def _press_color_replace(tab, x, y):
    st = _st(tab)
    st["cr_points"] = [(x, y)]
    st["cr_from"] = _ui()._sample_color(tab, x, y)
    st["cr_ctx"] = _ctx(tab)
    if st["cr_ctx"] is None:
        _status(tab, "颜色替换：先选一个像素图层")
        return True
    _ring(tab, x, y, tab.studio.current_brush().get("size", 20) / 2)
    return True


def _motion_color_replace(tab, x, y):
    st = _st(tab)
    if "cr_points" not in st:
        return False
    st["cr_points"].append((x, y))
    _ring(tab, x, y, tab.studio.current_brush().get("size", 20) / 2)
    return True


def _release_color_replace(tab, x, y):
    st = _st(tab)
    pts = st.pop("cr_points", None)
    ctx = st.pop("cr_ctx", None)
    frm = st.pop("cr_from", None)
    tab.canvas.delete("tkring")
    if not pts or ctx is None:
        return True
    mask = _mask_of(tab, pts)
    if mask is None or not mask.any():
        return True
    o = _o(tab)
    tol = _num(o, "容差", 30)
    to_rgb = _ui().current_color(tab.studio, "fg")[:3]
    arr = np.asarray(ctx["full"], np.uint8).copy()
    rgb = arr[..., :3].astype(np.int16)
    if frm is None:
        frm = (255, 255, 255)
    d = np.abs(rgb - np.asarray(frm[:3], np.int16)).max(axis=2)
    hit = (d <= int(tol)) & (mask > 0.02) & (arr[..., 3] > 0)
    if not hit.any():
        _status(tab, "颜色替换：这一笔没碰到接近取样色的像素")
        return True
    # 只换色相/饱和度，保留原来的明暗（HSV 里 V 不动）
    sub = Image.fromarray(arr[..., :3], "RGB").convert("HSV")
    hsv = np.asarray(sub, np.uint8).astype(np.float32)
    to_hsv = np.asarray(Image.new("RGB", (1, 1), tuple(int(v) for v in to_rgb)).convert("HSV"),
                        np.uint8).reshape(-1, 3)[0].astype(np.float32)
    w = np.clip(mask, 0, 1)
    hch = hsv[..., 0] * (1 - w) + float(to_hsv[0]) * w
    sch = np.clip(hsv[..., 1] * (1 - w) + float(to_hsv[1]) * w, 0, 255)
    hsv[..., 0] = np.where(hit, hch, hsv[..., 0])
    hsv[..., 1] = np.where(hit, sch, hsv[..., 1])
    back = np.asarray(Image.fromarray(np.clip(hsv, 0, 255).astype(np.uint8), "HSV").convert("RGB"),
                      np.uint8)
    arr[..., :3][hit] = back[hit]
    _ui().push_undo(tab)
    _put(tab, ctx, Image.fromarray(arr, "RGBA"),
         f"颜色替换 {int(hit.sum())} px（保留明暗，容差 {int(tol)}）")
    return True


def _press_mixer(tab, x, y):
    st = _st(tab)
    st["mx_points"] = [(x, y)]
    st["mx_colors"] = [_ui()._sample_color(tab, x, y) or (255, 255, 255, 255)]
    st["mx_ctx"] = _ctx(tab)
    if st["mx_ctx"] is None:
        _status(tab, "混合画笔：先选一个像素图层")
        return True
    _ring(tab, x, y, tab.studio.current_brush().get("size", 20) / 2)
    return True


def _motion_mixer(tab, x, y):
    st = _st(tab)
    if "mx_points" not in st:
        return False
    st["mx_points"].append((x, y))
    st["mx_colors"].append(_ui()._sample_color(tab, x, y) or (255, 255, 255, 255))
    _ring(tab, x, y, tab.studio.current_brush().get("size", 20) / 2)
    return True


def _release_mixer(tab, x, y):
    st = _st(tab)
    pts = st.pop("mx_points", None)
    cols = st.pop("mx_colors", None)
    ctx = st.pop("mx_ctx", None)
    tab.canvas.delete("tkring")
    if not pts or not cols or ctx is None:
        return True
    full = ctx["full"]
    brush = tab.studio.current_brush()
    _ui().push_undo(tab)
    # 一段一段地用该处取样色落笔，笔迹沿线自然混色
    for i in range(1, len(pts)):
        seg = [pts[i - 1], pts[i]]
        col = tuple(int(v) for v in cols[i][:3]) + (255,)
        full = E.brush_stroke(tab.psd, ctx["layer"], seg, brush, col,
                              canvas_sel=_ui().canvas_sel_of(tab))
        ctx["layer"] = full
        ctx["full"] = Image.new("RGBA", tab.psd.size, (0, 0, 0, 0))
        base, left, top = E.layer_pixels(full)
        ctx["left"], ctx["top"] = int(left), int(top)
        ctx["full"].paste(base, (ctx["left"], ctx["top"]))
    _ui().after_edit(tab, ctx["layer"], note=f"混合画笔落笔 {len(pts)-1} 段（沿笔画取邻近颜色）")
    return True


# ---------------------------------------------------------------- 调色笔

TONE_DEFAULTS = {"大小": 40, "强度": 50, "模式": "中间调"}


def _press_tone(tab, x, y, kind):
    st = _st(tab)
    st["tn_points"] = [(x, y)]
    st["tn_kind"] = kind
    st["tn_ctx"] = _ctx(tab)
    if st["tn_ctx"] is None:
        _status(tab, "先选一个像素图层")
        return True
    o = _o(tab)
    size = _num(o, "大小", 40)
    _ring(tab, x, y, size / 2)
    return True


def _motion_tone(tab, x, y):
    st = _st(tab)
    if "tn_points" not in st:
        return False
    st["tn_points"].append((x, y))
    size = _num(_o(tab), "大小", 40)
    _ring(tab, x, y, size / 2)
    return True


def _tone_brush(tab):
    b = dict(tab.studio.current_brush())
    o = _o(tab)
    b["size"] = max(_num(o, "大小", 40), 2)
    b["hardness"] = 0.0
    b["spacing"] = 12
    return b


def _release_tone(tab, x, y):
    st = _st(tab)
    pts = st.pop("tn_points", None)
    kind = st.pop("tn_kind", None)
    ctx = st.pop("tn_ctx", None)
    tab.canvas.delete("tkring")
    if not pts or ctx is None or kind is None:
        return True
    o = _o(tab)
    strength = max(0.0, min(_num(o, "强度", 50) / 100.0, 1.0))
    mask = E.stroke_alpha(tab.psd, pts, _tone_brush(tab), canvas_sel=_ui().canvas_sel_of(tab))
    if mask is None or not mask.any():
        return True
    arr = np.asarray(ctx["full"], np.uint8).astype(np.float32)
    rgb = arr[..., :3]
    m3 = mask[..., None]
    if kind in ("blur", "sharpen"):
        base_img = Image.fromarray(arr.astype(np.uint8), "RGBA")
        if kind == "blur":
            r = max(_num(o, "半径", 6), 1)
            eff = np.asarray(base_img.filter(ImageFilter.GaussianBlur(r), ), np.float32)
        else:
            r = max(_num(o, "半径", 2), 1)
            eff = np.asarray(base_img.filter(ImageFilter.UnsharpMask(radius=r, percent=160,
                                                                     threshold=2)), np.float32)
        out_rgb = rgb * (1 - m3 * strength) + eff[..., :3] * (m3 * strength)
        note = f"{'模糊' if kind == 'blur' else '锐化'} 强度 {int(strength*100)}%"
    elif kind == "smudge":
        dx, dy = (pts[-1][0] - pts[0][0], pts[-1][1] - pts[0][1])
        n = max(math.hypot(dx, dy), 1e-6)
        step = max(_num(o, "大小", 40) / 6.0, 1.0)
        ox, oy = int(round(dx / n * step)), int(round(dy / n * step))
        eff = np.asarray(ImageChops.offset(Image.fromarray(arr.astype(np.uint8), "RGBA"), ox, oy),
                         np.float32)
        out_rgb = rgb * (1 - m3 * strength) + eff[..., :3] * (m3 * strength)
        note = f"涂抹 强度 {int(strength*100)}%（沿笔画拖色 {ox:+},{oy:+}）"
    elif kind in ("dodge", "burn"):
        lum = (0.299 * rgb[..., 0] + 0.587 * rgb[..., 1] + 0.114 * rgb[..., 2]) / 255.0
        mode = o.get("模式", "中间调")
        if mode == "阴影":
            wgt = np.clip(1.0 - 2.0 * lum, 0, 1)
        elif mode == "高光":
            wgt = np.clip(2.0 * lum - 1.0, 0, 1)
        else:
            wgt = np.clip(1.0 - np.abs(2.0 * lum - 1.0), 0, 1)
        k = (0.45 * strength) * mask * wgt
        f = (1.0 + k) if kind == "dodge" else (1.0 - k)
        out_rgb = np.clip(rgb * f[..., None], 0, 255)
        note = f"{'减淡' if kind == 'dodge' else '加深'} {mode} 强度 {int(strength*100)}%"
    else:                                   # sponge
        mode = o.get("模式", "饱和")
        hsv = np.asarray(Image.fromarray(rgb.astype(np.uint8), "RGB").convert("HSV"),
                         np.uint8).copy()
        sat = hsv[..., 1].astype(np.float32)
        f = 1.0 + (0.6 * strength) * mask if mode == "饱和" else 1.0 - (0.85 * strength) * mask
        hsv[..., 1] = np.clip(sat * f, 0, 255).astype(np.uint8)
        out_rgb = np.asarray(Image.fromarray(hsv, "HSV").convert("RGB"), np.float32)
        note = f"海绵 {mode} 强度 {int(strength*100)}%"
    arr[..., :3] = out_rgb
    _ui().push_undo(tab)
    _put(tab, ctx, Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGBA"),
         note + f"  {int((mask > 0.02).sum())} px")
    return True


# ---------------------------------------------------------------- 路径

def _paths(tab):
    p = getattr(tab, "_tk_paths", None)
    if p is None:
        p = []
        tab._tk_paths = p
    return p


def _flat_path(anchors, closed, n=14):
    pts = []
    if not anchors:
        return pts
    segs = list(range(len(anchors) - 1))
    if closed and len(anchors) > 2:
        segs.append(len(anchors) - 1)
    for i in segs:
        a = anchors[i]
        b = anchors[(i + 1) % len(anchors)]
        p0 = (a["x"], a["y"])
        p1 = a.get("hout", p0)
        p2 = b.get("hin", (b["x"], b["y"]))
        p3 = (b["x"], b["y"])
        for k in range(n):
            t = k / float(n)
            mt = 1 - t
            x = (mt ** 3 * p0[0] + 3 * mt ** 2 * t * p1[0] + 3 * mt * t ** 2 * p2[0] + t ** 3 * p3[0])
            y = (mt ** 3 * p0[1] + 3 * mt ** 2 * t * p1[1] + 3 * mt * t ** 2 * p2[1] + t ** 3 * p3[1])
            pts.append((x, y))
    if closed:
        pts.append(pts[0])
    else:
        pts.append((anchors[-1]["x"], anchors[-1]["y"]))
    return pts


def _path_mask(tab, pts, closed, width=None):
    w, h = tab.psd.size
    ss = 2
    img = Image.new("L", (w * ss, h * ss), 0)
    d = ImageDraw.Draw(img)
    sx = [(x * ss, y * ss) for x, y in pts]
    if width is None:
        if closed and len(sx) >= 3:
            d.polygon(sx, fill=255)
    else:
        d.line(sx, fill=255, width=max(int(width * ss), ss), joint="curve")
    img = img.resize((w, h), Image.LANCZOS)
    return np.asarray(img, np.uint8) > 96


def _draw_paths(tab):
    cv = tab.canvas
    cv.delete("paths")
    s = max(tab.scale, 1e-6)
    st = _st(tab)
    cur = st.get("pen_cur")
    sel = getattr(tab, "_path_sel", None)
    for i, path in enumerate(_paths(tab)):
        pts = _flat_path(path["anchors"], path.get("closed"))
        if len(pts) < 2:
            continue
        pv = [(x * s + tab.ox, y * s + tab.oy) for x, y in pts]
        tag = ("paths", "path_on" if i == cur else "path_idle")
        cv.create_line([c for p in pv for c in p], fill="#00E5FF" if i == cur else "#8AB4F8",
                       width=1, tags=tag, dash=(None if path.get("closed") else (4, 3)))
        if i == cur or i == sel:
            for a in path["anchors"]:
                ax, ay = a["x"] * s + tab.ox, a["y"] * s + tab.oy
                cv.create_rectangle(ax - 3, ay - 3, ax + 3, ay + 3, outline="#00E5FF",
                                    fill="#FFFFFF", tags="paths")
                if i == sel:
                    for hx, hy in (a.get("hin"), a.get("hout")):
                        if hx is None:
                            continue
                        hpx, hpy = hx * s + tab.ox, hy * s + tab.oy
                        cv.create_line(ax, ay, hpx, hpy, fill="#00E5FF", dash=(2, 2), tags="paths")
                        cv.create_oval(hpx - 2, hpy - 2, hpx + 2, hpy + 2, fill="#00E5FF",
                                       tags="paths")
    try:
        tab.studio.refresh_paths()
    except Exception:
        pass


def _nearest_anchor(tab, x, y):
    best = None
    for i, path in enumerate(_paths(tab)):
        for j, a in enumerate(path["anchors"]):
            d = math.hypot(a["x"] - x, a["y"] - y)
            if best is None or d < best[0]:
                best = (d, i, j)
    return best


def _nearest_anchor_of(tab, idx, x, y):
    path = _paths(tab)[idx] if _paths(tab) else None
    if not path:
        return None
    best = None
    for j, a in enumerate(path["anchors"]):
        d = math.hypot(a["x"] - x, a["y"] - y)
        if best is None or d < best[0]:
            best = (d, j)
    return best


def _press_pen(tab, x, y):
    st = _st(tab)
    paths = _paths(tab)
    cur = st.get("pen_cur")
    if cur is None or cur >= len(paths):
        paths.append({"anchors": [], "closed": False})
        cur = len(paths) - 1
        st["pen_cur"] = cur
    path = paths[cur]
    if len(path["anchors"]) >= 3:
        a0 = path["anchors"][0]
        if abs(x - a0["x"]) < 7 and abs(y - a0["y"]) < 7:
            path["closed"] = True
            st["pen_cur"] = None
            _draw_paths(tab)
            _status(tab, f"路径闭合：{len(path['anchors'])} 个锚点"
                         f"（选项栏：路径→选区 / 填充路径 / 描边路径）")
            return True
    path["anchors"].append({"x": x, "y": y, "hin": (x, y), "hout": (x, y)})
    st["pen_drag"] = (cur, len(path["anchors"]) - 1)
    _draw_paths(tab)
    _status(tab, f"钢笔：第 {len(path['anchors'])} 个锚点（拖一下拉出方向线，点回起点闭合）")
    return True


def _motion_pen(tab, x, y):
    st = _st(tab)
    d = st.get("pen_drag")
    if not d:
        return False
    cur, j = d
    path = _paths(tab)[cur]
    a = path["anchors"][j]
    a["hout"] = (x, y)
    a["hin"] = (2 * a["x"] - x, 2 * a["y"] - y)
    _draw_paths(tab)
    return True


def _release_pen(tab, x, y):
    _st(tab).pop("pen_drag", None)
    _draw_paths(tab)
    return True


def _pen_method(tab, how):
    """选项栏三个按钮：路径→选区 / 填充路径 / 描边路径 / 删除路径。"""
    st = _st(tab)
    paths = _paths(tab)
    idx = st.get("pen_cur")
    if idx is None or idx >= len(paths):
        sel = getattr(tab, "_path_sel", None)
        if sel is not None:
            idx = sel
        elif len(paths) == 1:              # 只有一条路径时不用先选，直接对它操作
            idx = 0
        elif paths:
            idx = len(paths) - 1
        else:
            _status(tab, "还没有路径：先用钢笔或自由钢笔勾一条")
            return
    path = _paths(tab)[idx]
    pts = _flat_path(path["anchors"], path.get("closed"))
    if len(pts) < 2:
        _status(tab, "这条路径点太少")
        return
    if how == "del":
        _paths(tab).pop(idx)
        tab._path_sel = None
        st["pen_cur"] = None
        _draw_paths(tab)
        _status(tab, "路径已删除")
        return
    if how == "sel":
        m = _path_mask(tab, pts, path.get("closed") or True)
        commit_sel(tab, m, "路径转选区")
        st["pen_cur"] = None
        return
    ctx = _ctx(tab)
    if ctx is None:
        _status(tab, "先选一个像素图层再填/描路径")
        return
    o = _o(tab)
    if how == "fill":
        m = _path_mask(tab, pts, True)
        full = np.asarray(ctx["full"], np.uint8).copy()
        color = _ui().current_color(tab.studio, "fg")
        full[m] = np.concatenate([np.asarray(color[:3], np.uint8), np.array([255], np.uint8)])
        _ui().push_undo(tab)
        _put(tab, ctx, Image.fromarray(full, "RGBA"), f"填充路径 {int(m.sum())} px")
    else:
        width = max(_num(o, "描边宽度", 3), 1)
        m = _path_mask(tab, pts, path.get("closed") or False, width=width)
        full = np.asarray(ctx["full"], np.uint8).copy()
        color = _ui().current_color(tab.studio, "fg")
        full[m] = np.concatenate([np.asarray(color[:3], np.uint8), np.array([255], np.uint8)])
        _ui().push_undo(tab)
        _put(tab, ctx, Image.fromarray(full, "RGBA"), f"描边路径宽 {width}px，{int(m.sum())} px")


def _press_free_pen(tab, x, y):
    st = _st(tab)
    st["fp_points"] = [(x, y)]
    _status(tab, "自由钢笔：按住沿着边缘拖")
    return True


def _motion_free_pen(tab, x, y):
    st = _st(tab)
    if "fp_points" not in st:
        return False
    st["fp_points"].append((x, y))
    tab.canvas.delete("tkprev")
    pv = [(px * tab.scale + tab.ox, py * tab.scale + tab.oy) for px, py in st["fp_points"]]
    tab.canvas.create_line([c for p in pv for c in p], fill="#00E5FF", tags="tkprev")
    return True


def _simplify(pts, eps=1.5):
    if len(pts) < 3:
        return list(pts)
    a, b = pts[0], pts[-1]
    dx, dy = b[0] - a[0], b[1] - a[1]
    n = math.hypot(dx, dy)
    far, fi = -1.0, 0
    for i in range(1, len(pts) - 1):
        px, py = pts[i]
        d = abs(dy * px - dx * py + b[0] * a[1] - b[1] * a[0]) / (n or 1.0)
        if d > far:
            far, fi = d, i
    if far > eps:
        return _simplify(pts[:fi + 1], eps)[:-1] + _simplify(pts[fi:], eps)
    return [a, b]


def _smooth_handles(anchors, closed=False):
    """Catmull-Rom → 贝塞尔手柄。"""
    n = len(anchors)
    for i, a in enumerate(anchors):
        prev = anchors[(i - 1) % n] if (closed or i > 0) else a
        nxt = anchors[(i + 1) % n] if (closed or i < n - 1) else a
        tx = (nxt["x"] - prev["x"]) / 6.0
        ty = (nxt["y"] - prev["y"]) / 6.0
        a["hin"] = (a["x"] - tx, a["y"] - ty)
        a["hout"] = (a["x"] + tx, a["y"] + ty)


def _release_free_pen(tab, x, y):
    st = _st(tab)
    pts = st.pop("fp_points", None)
    tab.canvas.delete("tkprev")
    if not pts or len(pts) < 3:
        _status(tab, "自由钢笔：这一笔太短")
        return True
    pts = _simplify(pts, 1.4)
    anchors = [{"x": px, "y": py, "hin": (px, py), "hout": (px, py)} for px, py in pts]
    closed = math.hypot(pts[0][0] - pts[-1][0], pts[0][1] - pts[-1][1]) < 20
    _smooth_handles(anchors, closed)
    _paths(tab).append({"anchors": anchors, "closed": closed})
    _draw_paths(tab)
    _status(tab, f"自由钢笔成路径：{len(anchors)} 个锚点{'（已闭合）' if closed else ''}")
    return True


def _press_curve_pen(tab, x, y):
    st = _st(tab)
    cur = st.get("pen_cur")
    paths = _paths(tab)
    if cur is None or cur >= len(paths):
        paths.append({"anchors": [], "closed": False})
        cur = len(paths) - 1
        st["pen_cur"] = cur
    path = paths[cur]
    if len(path["anchors"]) >= 3:
        a0 = path["anchors"][0]
        if abs(x - a0["x"]) < 7 and abs(y - a0["y"]) < 7:
            path["closed"] = True
            _smooth_handles(path["anchors"], True)
            st["pen_cur"] = None
            _draw_paths(tab)
            _status(tab, f"弯度钢笔闭合：{len(path['anchors'])} 个点（顺手把弧度抹平了）")
            return True
    path["anchors"].append({"x": x, "y": y, "hin": (x, y), "hout": (x, y)})
    _smooth_handles(path["anchors"], False)
    _draw_paths(tab)
    _status(tab, f"弯度钢笔：第 {len(path['anchors'])} 个点（自动平滑）")
    return True


def _split_segment(a, b, t):
    """把一段三次贝塞尔在 t 处切开，返回 (左段终点手柄, 右段起点手柄, 新锚点)。"""
    p0 = (a["x"], a["y"])
    p1 = a["hout"]
    p2 = b["hin"]
    p3 = (b["x"], b["y"])

    def lerp(u, v, k):
        return (u[0] + (v[0] - u[0]) * k, u[1] + (v[1] - u[1]) * k)

    p01 = lerp(p0, p1, t)
    p12 = lerp(p1, p2, t)
    p23 = lerp(p2, p3, t)
    p012 = lerp(p01, p12, t)
    p123 = lerp(p12, p23, t)
    mid = lerp(p012, p123, t)
    return p01, p23, mid


def _find_segment(tab, x, y):
    best = None
    for i, path in enumerate(_paths(tab)):
        anchors = path["anchors"]
        if len(anchors) < 2:
            continue
        for j in range(len(anchors) - 1):
            a, b = anchors[j], anchors[j + 1]
            pts = _flat_path([a, b], False)
            for k, (px, py) in enumerate(pts):
                d = math.hypot(px - x, py - y)
                if best is None or d < best[0]:
                    best = (d, i, j, k / float(len(pts)))
    return best


def _press_add_anchor(tab, x, y):
    hit = _find_segment(tab, x, y)
    if hit is None or hit[0] > 12:
        _status(tab, "添加锚点：点在路径上（12px 内）")
        return True
    _, i, j, t = hit
    path = _paths(tab)[i]
    a, b = path["anchors"][j], path["anchors"][j + 1]
    h1, h2, mid = _split_segment(a, b, max(min(t, 0.95), 0.05))
    a["hout"] = h1
    b["hin"] = h2
    new = {"x": mid[0], "y": mid[1], "hin": h1, "hout": h2}
    path["anchors"].insert(j + 1, new)
    tab._path_sel = i
    _draw_paths(tab)
    _status(tab, f"已在第 {j+1} 段插入锚点（共 {len(path['anchors'])} 个，形状不变）")
    return True


def _press_del_anchor(tab, x, y):
    near = _nearest_anchor(tab, x, y)
    if near is None or near[0] > 10:
        _status(tab, "删除锚点：点在一个锚点上（10px 内）")
        return True
    _, i, j = near
    path = _paths(tab)[i]
    path["anchors"].pop(j)
    if len(path["anchors"]) < 2:
        _paths(tab).pop(i)
        _status(tab, "锚点不够，整条路径删了")
    else:
        _status(tab, f"已删一个锚点，剩 {len(path['anchors'])} 个")
    tab._path_sel = i if len(path["anchors"]) >= 2 else None
    _draw_paths(tab)
    return True


def _press_convert_anchor(tab, x, y):
    near = _nearest_anchor(tab, x, y)
    if near is None or near[0] > 10:
        _status(tab, "转换点：点在一个锚点上（10px 内）")
        return True
    _, i, j = near
    path = _paths(tab)[i]
    a = path["anchors"][j]
    smooth = a.get("smooth", True)
    if smooth:                       # 平滑点 → 拐角点
        a["hin"] = (a["x"], a["y"])
        a["hout"] = (a["x"], a["y"])
        a["smooth"] = False
        _status(tab, f"锚点 {j+1}：平滑点 → 拐角点")
    else:
        _smooth_handles(path["anchors"], path.get("closed", False))
        for aa in path["anchors"]:
            aa["smooth"] = True
        _status(tab, f"锚点 {j+1}：拐角点 → 平滑点")
    tab._path_sel = i
    _draw_paths(tab)
    return True


def _press_path_select(tab, x, y):
    best = None
    for i, path in enumerate(_paths(tab)):
        pts = _flat_path(path["anchors"], path.get("closed"))
        if len(pts) < 2:
            continue
        for px, py in pts:
            d = math.hypot(px - x, py - y)
            if best is None or d < best[0]:
                best = (d, i)
    if best is None or best[0] > 14:
        tab._path_sel = None
        _draw_paths(tab)
        _status(tab, "路径选择：这点不在任何路径上")
        return True
    i = best[1]
    tab._path_sel = i
    st = _st(tab)
    st["ps_grab"] = (x, y, copy_anchors(_paths(tab)[i]["anchors"]))
    st["ps_idx"] = i
    _draw_paths(tab)
    _status(tab, f"选中路径 {i+1}/{len(_paths(tab))}，拖动可整体移动")
    return True


def copy_anchors(anchors):
    out = []
    for a in anchors:
        out.append({"x": a["x"], "y": a["y"], "hin": tuple(a.get("hin", (a["x"], a["y"]))),
                    "hout": tuple(a.get("hout", (a["x"], a["y"])),), "smooth": a.get("smooth", True)})
    for a2, src in zip(out, anchors):
        a2["hout"] = tuple(src.get("hout", (src["x"], src["y"])))
    return out


def _motion_path_select(tab, x, y):
    st = _st(tab)
    g = st.get("ps_grab")
    if not g:
        return False
    x0, y0, anchors = g
    dx, dy = x - x0, y - y0
    path = _paths(tab)[st["ps_idx"]]
    path["anchors"] = [{"x": a["x"] + dx, "y": a["y"] + dy,
                        "hin": (a["hin"][0] + dx, a["hin"][1] + dy),
                        "hout": (a["hout"][0] + dx, a["hout"][1] + dy),
                        "smooth": a.get("smooth", True)} for a in anchors]
    _draw_paths(tab)
    return True


def _release_path_select(tab, x, y):
    st = _st(tab)
    g = st.pop("ps_grab", None)
    if g:
        _status(tab, f"路径整体移动 {int(x-g[0]):+},{int(y-g[1]):+}px")
    return True


def _press_direct_select(tab, x, y):
    near = _nearest_anchor(tab, x, y)
    if near is None or near[0] > 10:
        _status(tab, "直接选择：点锚点（10px 内）拖；也可以拖方向线端点")
        return True
    d, i, j = near
    tab._path_sel = i
    path = _paths(tab)[i]
    a = path["anchors"][j]
    # 点在方向线端点上：改手柄；否则移锚点
    for key in ("hin", "hout"):
        hx, hy = a.get(key, (a["x"], a["y"]))
        if math.hypot(hx - x, hy - y) <= 8:
            _st(tab)["ds_grab"] = ("handle", i, j, key)
            _draw_paths(tab)
            _status(tab, f"拖方向线（{key}）")
            return True
    _st(tab)["ds_grab"] = ("anchor", i, j, None)
    _draw_paths(tab)
    return True


def _motion_direct_select(tab, x, y):
    st = _st(tab)
    g = st.get("ds_grab")
    if not g:
        return False
    what, i, j, key = g
    a = _paths(tab)[i]["anchors"][j]
    if what == "anchor":
        dx, dy = x - a["x"], y - a["y"]
        a["x"], a["y"] = x, y
        a["hin"] = (a["hin"][0] + dx, a["hin"][1] + dy)
        a["hout"] = (a["hout"][0] + dx, a["hout"][1] + dy)
    else:
        a[key] = (x, y)
        if a.get("smooth", True):         # 平滑点：另一侧手柄跟着对称
            other = "hout" if key == "hin" else "hin"
            a[other] = (2 * a["x"] - x, 2 * a["y"] - y)
    _draw_paths(tab)
    return True


def _release_direct_select(tab, x, y):
    st = _st(tab)
    g = st.pop("ds_grab", None)
    if g:
        _status(tab, "锚点已调整")
    return True


# ---------------------------------------------------------------- 形状

SHAPE_OPTS = {"填充": "前景色", "描边": "无", "描边宽度": 3, "半径": 16, "边数": 6}


def _press_shape(tab, x, y):
    _st(tab)["sh_anchor"] = (x, y)
    return True


def _motion_shape(tab, x, y):
    st = _st(tab)
    a = st.get("sh_anchor")
    if not a:
        return False
    x0, x1 = sorted((a[0], x))
    y0, y1 = sorted((a[1], y))
    tab.canvas.delete("tkprev")
    tab.canvas.create_rectangle(x0 * tab.scale + tab.ox, y0 * tab.scale + tab.oy,
                                x1 * tab.scale + tab.ox, y1 * tab.scale + tab.oy,
                                outline="#00E5FF", dash=(4, 3), tags="tkprev")
    return True


def _shape_img(kind, W, H, o, fg, bg, shift=False):
    ss = 3
    W2, H2 = max(int(W * ss), 3), max(int(H * ss), 3)
    img = Image.new("RGBA", (W2, H2), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    fill = None if o.get("填充") == "无" else (
        fg if o.get("填充") == "前景色" else bg)
    stroke = None if o.get("描边") == "无" else (
        fg if o.get("描边") == "前景色" else bg)
    wdt = max(int(_num(o, "描边宽度", 3) * ss), 1)
    kind = kind.replace("shape-", "")
    box = [0, 0, W2 - 1, H2 - 1]
    if kind == "rect":
        d.rectangle(box, fill=fill, outline=stroke, width=wdt if stroke else 0)
    elif kind == "round":
        r = max(int(_num(o, "半径", 16) * ss), 0)
        d.rounded_rectangle(box, radius=r, fill=fill, outline=stroke,
                            width=wdt if stroke else 0)
    elif kind == "ellipse":
        d.ellipse(box, fill=fill, outline=stroke, width=wdt if stroke else 0)
    elif kind == "polygon":
        n = max(int(_num(o, "边数", 6)), 3)
        cx, cy = (W2 - 1) / 2.0, (H2 - 1) / 2.0
        R = min(W2, H2) / 2.0
        pts = [(cx + R * math.cos(-math.pi / 2 + 2 * math.pi * i / n),
                cy + R * math.sin(-math.pi / 2 + 2 * math.pi * i / n)) for i in range(n)]
        d.polygon(pts, fill=fill, outline=stroke, width=wdt if stroke else 0)
    elif kind == "line":
        y = (H2 - 1) / 2.0
        d.line([0, y, W2 - 1, y], fill=fill or stroke or fg, width=max(wdt, 1))
    else:                                  # 自定形状：超椭圆（圆润方块）
        m = 2.2
        pts = []
        cx, cy = (W2 - 1) / 2.0, (H2 - 1) / 2.0
        ax, ay = (W2 - 1) / 2.0, (H2 - 1) / 2.0
        for t in np.linspace(0, 2 * math.pi, 180, endpoint=False):
            ct, stt = math.cos(t), math.sin(t)
            x = cx + ax * math.copysign(abs(ct) ** (2.0 / m), ct)
            y = cy + ay * math.copysign(abs(stt) ** (2.0 / m), stt)
            pts.append((x, y))
        d.polygon(pts, fill=fill, outline=stroke, width=wdt if stroke else 0)
    return img.resize((max(int(W), 1), max(int(H), 1)), Image.LANCZOS)


def _release_shape(tab, x, y):
    st = _st(tab)
    a = st.pop("sh_anchor", None)
    tab.canvas.delete("tkprev")
    if a is None:
        return True
    kind = (tab.tool_def or {}).get("kind", "shape-rect")
    x0, x1 = sorted((int(a[0]), int(x)))
    y0, y1 = sorted((int(a[1]), int(y)))
    if x1 - x0 < 3 or y1 - y0 < 3:
        _status(tab, "形状太小，没画")
        return True
    o = dict(SHAPE_OPTS)
    o.update(_o(tab))
    fg = _ui().current_color(tab.studio, "fg")[:3] + (255,)
    bg = _ui().current_color(tab.studio, "bg")[:3] + (255,)
    img = _shape_img(kind, x1 - x0, y1 - y0, o, fg, bg)
    w, h = tab.psd.size
    full = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    full.paste(img, (x0, y0))
    lay = _ensure_layer(tab, "形状层")
    _ui().push_undo(tab)
    base, left, top = E.layer_pixels(lay)
    if base is None:
        base, left, top = Image.new("RGBA", (w, h), (0, 0, 0, 0)), 0, 0
    merged = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    merged.paste(base, (int(left), int(top)))
    merged = Image.alpha_composite(merged, full)
    new = E.replace_layer(tab.psd, lay, merged, 0, 0)
    _ui().after_edit(tab, new, note=f"{tab.tool_def['cn']} {x1-x0}×{y1-y0}"
                                    f"（填充 {o.get('填充')} / 描边 {o.get('描边')}）")
    return True


# ---------------------------------------------------------------- 伪 3D

def _proj3d(x, y, cx, cy, yaw, pitch, dist, pan, f=None):
    X, Y, Z = x - cx, y - cy, 0.0
    cyaw, syaw = math.cos(yaw), math.sin(yaw)
    X1 = X * cyaw + Z * syaw
    Z1 = -X * syaw + Z * cyaw
    cp, sp = math.cos(pitch), math.sin(pitch)
    Y2 = Y * cp - Z1 * sp
    Z2 = Y * sp + Z1 * cp
    f = f or (dist + 900.0)
    d = f + dist + Z2
    s0 = f / (f + dist)
    return (cx + (f * X1 / d) / s0 + pan[0], cy + (f * Y2 / d) / s0 + pan[1])


def _warp3d(img, yaw=0.0, pitch=0.0, dist=1200.0, pan=(0, 0)):
    w, h = img.size
    cx, cy = w / 2.0, h / 2.0
    corners = [(0.0, 0.0), (float(w), 0.0), (float(w), float(h)), (0.0, float(h))]
    dst = [_proj3d(x, y, cx, cy, yaw, pitch, dist, pan) for x, y in corners]
    xs = [p[0] for p in dst]
    ys = [p[1] for p in dst]
    bx, by = int(math.floor(min(xs))), int(math.floor(min(ys)))
    out_w = max(int(math.ceil(max(xs))) - bx, 2)
    out_h = max(int(math.ceil(max(ys))) - by, 2)
    shifted = [(px - bx, py - by) for px, py in dst]
    out_quad = [(0, 0), (out_w, 0), (out_w, out_h), (0, out_h)]
    coeffs = _persp_coeffs(out_quad, corners)
    warp = img.transform((out_w, out_h), Image.PERSPECTIVE, coeffs, Image.BICUBIC)
    mask = Image.new("L", (out_w, out_h), 0)
    ImageDraw.Draw(mask).polygon(shifted, fill=255)
    warp.putalpha(ImageChops.multiply(warp.getchannel("A"), mask))
    return warp, (bx, by)


def _press_3d(tab, x, y):
    st = _st(tab)
    st["d3_anchor"] = (x, y)
    st["d3_kind"] = (tab.tool_def or {}).get("kind")
    return True


def _motion_3d(tab, x, y):
    st = _st(tab)
    a = st.get("d3_anchor")
    if not a:
        return False
    tab.canvas.delete("tkprev")
    p0 = (a[0] * tab.scale + tab.ox, a[1] * tab.scale + tab.oy)
    p1 = (x * tab.scale + tab.ox, y * tab.scale + tab.oy)
    tab.canvas.create_line(*p0, *p1, fill="#00E5FF", arrow="last", width=1, dash=(4, 3),
                           tags="tkprev")
    dx, dy = x - a[0], y - a[1]
    _status(tab, f"{tab.tool_def['cn']}：Δx={dx:+.0f} Δy={dy:+.0f}px（松手应用）")
    return True


def _release_3d(tab, x, y):
    st = _st(tab)
    a = st.pop("d3_anchor", None)
    kind = st.pop("d3_kind", None)
    tab.canvas.delete("tkprev")
    if a is None:
        return True
    ctx = _ctx(tab)
    if ctx is None:
        _status(tab, "3D 变换：先选一个像素图层")
        return True
    dx, dy = x - a[0], y - a[1]
    o = _o(tab)
    gain = _num(o, "灵敏度", 100) / 100.0
    dist = _num(o, "透视距离", 1200)
    yaw = pitch = 0.0
    pan = (0, 0)
    if kind == "3d-rotate":
        yaw = math.radians(dx * 0.6 * gain)
    elif kind == "3d-orbit":
        yaw = math.radians(dx * 0.6 * gain)
        pitch = math.radians(dy * 0.6 * gain)
    elif kind == "3d-scroll":
        dist = max(60.0, dist - dy * 8 * gain)
    else:                                     # 3d-pan
        pan = (dx, dy)
    if kind == "3d-pan":
        full = ctx["full"]
        moved = Image.new("RGBA", full.size, (0, 0, 0, 0))
        moved.paste(full, (int(dx), int(dy)))
        _ui().push_undo(tab)
        _put(tab, ctx, moved, f"3D 平移 {int(dx):+},{int(dy):+}px（按 z=0 平面处理）")
        return True
    warp, (bx, by) = _warp3d(ctx["full"], yaw=yaw, pitch=pitch, dist=dist, pan=pan)
    canvas = Image.new("RGBA", tab.psd.size, (0, 0, 0, 0))
    canvas.alpha_composite(warp, dest=(max(bx, 0), max(by, 0)) if bx >= 0 and by >= 0
                           else (bx, by))
    _ui().push_undo(tab)
    deg = f"偏航 {math.degrees(yaw):.1f}°" + (f"，俯仰 {math.degrees(pitch):.1f}°" if pitch else "")
    _put(tab, ctx, canvas, f"{tab.tool_def['cn']}：{deg}，透视距离 {dist:.0f}"
                            f"（真做单应投影，不是缩放）")
    return True


def _press_3d_dropper(tab, x, y, alt):
    col = _ui()._sample_color(tab, x, y)
    if col is None:
        _status(tab, "3D 材质吸管：这里没有像素")
        return True
    hexs = "#%02X%02X%02X" % col[:3]
    if alt:
        tab.studio.bg_hex = hexs
    else:
        tab.studio.fg_hex = hexs
    try:
        tab.studio.refresh_swatches()
        tab.studio.toolbox.refresh_colors()
    except Exception:
        pass
    _status(tab, f"3D 材质吸管取色 {hexs}（文档里没有 3D 图层，按合成面取色）")
    return True


# ---------------------------------------------------------------- 文字变体

def start_text(tab, event):
    tid = (getattr(tab, "tool_def", None) or {}).get("id", "") or ""
    tab._text_vert = "-v" in tid
    tab._text_mask = "mask" in tid
    _ui().start_text(tab, event)
    return True


def raster_text_ext(tab, text, dx, dy, scale=1.0, vertical=False, as_mask=False):
    from PIL import ImageFont
    EDU = _ui()
    size = max(10, int(round(18 / max(scale, 1e-6))))
    fp = getattr(EDU, "_font_path", lambda: None)()
    try:
        font = ImageFont.truetype(fp, size) if fp else ImageFont.load_default()
    except Exception:
        font = ImageFont.load_default()
    color = (255, 255, 255, 255) if as_mask else \
        tuple(int(v) for v in EDU.current_color(tab.studio, "fg")[:3]) + (255,)
    pad = 4
    if vertical:
        chars = [c for c in text.replace("\n", "") if not c.isspace()] or list(text)
        probe = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
        cell = int(size * 1.18)
        wmax = 1
        for c in chars:
            bb = probe.textbbox((0, 0), c, font=font)
            wmax = max(wmax, bb[2] - bb[0])
        img = Image.new("RGBA", (wmax + pad * 2, cell * len(chars) + pad * 2), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        for i, c in enumerate(chars):
            bb = probe.textbbox((0, 0), c, font=font)
            cw = bb[2] - bb[0]
            d.text((pad + (wmax - cw) / 2.0 - bb[0], pad + i * cell - bb[1]), c, font=font,
                   fill=color)
    else:
        probe = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
        spacing = max(2, int(round(size * 0.38)))
        bb = probe.multiline_textbbox((0, 0), text, font=font, spacing=spacing)
        img = Image.new("RGBA", (max(1, bb[2] - bb[0] + pad * 2),
                                 max(1, bb[3] - bb[1] + pad * 2)), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.multiline_text((pad - bb[0], pad - bb[1]), text, font=font, fill=color, spacing=spacing)
    if as_mask:
        arr = np.asarray(img.getchannel("A"), np.uint8)
        x0, y0 = int(dx) - pad, int(dy) - pad
        m = np.zeros((tab.psd.height, tab.psd.width), bool)
        ya, xa = max(y0, 0), max(x0, 0)
        yb = min(y0 + arr.shape[0], tab.psd.height)
        xb = min(x0 + arr.shape[1], tab.psd.width)
        if yb > ya and xb > xa:
            m[ya:yb, xa:xb] = arr[ya - y0:yb - y0, xa - x0:xb - x0] > 96
        commit_sel(tab, m, "文字蒙版")
        return
    EDU.push_undo(tab)
    first = text.split("\n")[0]
    name = (first[:12] or "文字") + ("…" if len(first) > 12 else "")
    from psd_tools.api.layers import PixelLayer
    lay = PixelLayer.frompil(img, tab.psd, name, top=int(dy) - pad, left=int(dx) - pad)
    tab.psd.append(lay)
    tab.mark_dirty()
    tab.refresh()
    kind = "直排文字" if vertical else "文字"
    _status(tab, f"已落{kind}图层「{name}」 · 字号 {size}px · {len(text)} 字"
                 + ("（竖着排）" if vertical else ""))
    return lay


# ---------------------------------------------------------------- 事件分发

def press(tab, event, dx, dy, alt):
    kind = (getattr(tab, "tool_def", None) or {}).get("kind")
    if not handles(kind):
        return False
    o = _o(tab)
    if kind == "wand":
        return _press_wand(tab, dx, dy, _num(o, "容差", 32), _flag(o, "连续", True),
                           _flag(o, "取样所有图层", False))
    if kind == "object-select":
        return _press_object(tab, dx, dy)
    if kind == "quick-select":
        return _press_quick(tab, dx, dy)
    if kind == "magnetic-lasso":
        _st(tab)["mag_points"] = [(dx, dy)]
        _st(tab)["drag"] = "magnet"
        return True
    if kind == "persp-crop":
        return _press_persp(tab, dx, dy)
    if kind == "slice":
        return _press_slice(tab, dx, dy)
    if kind == "slice-select":
        return _press_slice_select(tab, dx, dy)
    if kind == "frame":
        return _press_frame(tab, dx, dy)
    if kind == "sdropper":
        return _press_3d_dropper(tab, dx, dy, alt)
    if kind == "sampler":
        return _press_sampler(tab, dx, dy)
    if kind == "ruler":
        return _press_ruler(tab, dx, dy)
    if kind == "note":
        return _press_note(tab, dx, dy)
    if kind == "count":
        return _press_count(tab, dx, dy)
    if kind in ("spot-heal", "heal", "patch", "content-move", "red-eye"):
        return _press_retouch(tab, dx, dy, alt, kind)
    if kind in ("history-brush", "art-history"):
        return _press_history(tab, dx, dy, kind == "art-history")
    if kind == "magic-eraser":
        return _press_magic_eraser(tab, dx, dy)
    if kind == "bg-eraser":
        return _press_bg_eraser(tab, dx, dy)
    if kind == "bucket":
        return _press_bucket(tab, dx, dy)
    if kind == "mat-drop":
        return _press_mat_drop(tab, dx, dy)
    if kind == "pencil":
        return _press_pencil(tab, dx, dy)
    if kind == "pattern-stamp":
        return _press_pat_stamp(tab, dx, dy)
    if kind == "color-replace":
        return _press_color_replace(tab, dx, dy)
    if kind == "mixer":
        return _press_mixer(tab, dx, dy)
    if kind in ("blur", "sharpen", "smudge", "dodge", "burn", "sponge"):
        return _press_tone(tab, dx, dy, kind)
    if kind == "pen":
        return _press_pen(tab, dx, dy)
    if kind == "free-pen":
        return _press_free_pen(tab, dx, dy)
    if kind == "curve-pen":
        return _press_curve_pen(tab, dx, dy)
    if kind == "add-anchor":
        return _press_add_anchor(tab, dx, dy)
    if kind == "del-anchor":
        return _press_del_anchor(tab, dx, dy)
    if kind == "convert-anchor":
        return _press_convert_anchor(tab, dx, dy)
    if kind == "path-select":
        return _press_path_select(tab, dx, dy)
    if kind == "direct-select":
        return _press_direct_select(tab, dx, dy)
    if kind.startswith("shape-"):
        return _press_shape(tab, dx, dy)
    if kind.startswith("3d-"):
        return _press_3d(tab, dx, dy)
    return False


def motion(tab, event, dx, dy, kind):
    if not handles(kind):
        return False
    if kind == "object-select":
        _st(tab)["obj_cur"] = (dx, dy)
        return True
    if kind == "quick-select":
        return _motion_quick(tab, dx, dy)
    if kind == "bg-eraser":
        return bg_erase_stroke(tab, dx, dy)
    if kind in ("patch", "content-move"):
        st = _st(tab)
        g = st.get("patch_grab") or st.get("cm_grab")
        if not g:
            return False
        tab.canvas.delete("tkprev")
        tab.canvas.create_line(g[0] * tab.scale + tab.ox, g[1] * tab.scale + tab.oy,
                               dx * tab.scale + tab.ox, dy * tab.scale + tab.oy,
                               fill="#00E5FF", dash=(4, 3), arrow="last", tags="tkprev")
        return True
    if kind == "magnetic-lasso":
        p = _st(tab).get("mag_points")
        if not p:
            return False
        if math.hypot(dx - p[-1][0], dy - p[-1][1]) > 2.5:
            p.append((dx, dy))
            tab.canvas.delete("tkprev")
            pv = [(px * tab.scale + tab.ox, py * tab.scale + tab.oy) for px, py in p[-400:]]
            tab.canvas.create_line([c for q in pv for c in q], fill="#00E5FF", dash=(5, 3),
                                   tags="tkprev")
        return True
    if kind == "slice-select":
        return _motion_slice_select(tab, dx, dy)
    if kind == "ruler":
        return _motion_ruler(tab, dx, dy)
    if kind in ("spot-heal", "heal"):
        return _motion_retouch(tab, dx, dy)
    if kind in ("history-brush", "art-history"):
        return _motion_history(tab, dx, dy, kind == "art-history")
    if kind == "pencil":
        return _motion_pencil(tab, dx, dy)
    if kind == "pattern-stamp":
        return _motion_pat_stamp(tab, dx, dy)
    if kind == "color-replace":
        return _motion_color_replace(tab, dx, dy)
    if kind == "mixer":
        return _motion_mixer(tab, dx, dy)
    if kind in ("blur", "sharpen", "smudge", "dodge", "burn", "sponge"):
        return _motion_tone(tab, dx, dy)
    if kind == "pen":
        return _motion_pen(tab, dx, dy)
    if kind == "free-pen":
        return _motion_free_pen(tab, dx, dy)
    if kind == "path-select":
        return _motion_path_select(tab, dx, dy)
    if kind == "direct-select":
        return _motion_direct_select(tab, dx, dy)
    if kind.startswith("shape-"):
        return _motion_shape(tab, dx, dy)
    if kind.startswith("3d-"):
        return _motion_3d(tab, dx, dy)
    st = _st(tab)
    if kind in ("slice", "frame", "mat-drop") and st.get("drag"):
        tab.canvas.delete("tkprev")
        a = st.get("sl_anchor") or st.get("fr_anchor") or st.get("md_anchor")
        if a:
            tab.canvas.create_rectangle(a[0] * tab.scale + tab.ox, a[1] * tab.scale + tab.oy,
                                        dx * tab.scale + tab.ox, dy * tab.scale + tab.oy,
                                        outline="#00E5FF", dash=(4, 3), tags="tkprev")
        return True
    return False


def release(tab, event, dx, dy, kind):
    if not handles(kind):
        return False
    if kind == "object-select":
        return _release_object(tab, dx, dy)
    if kind == "quick-select":
        return _release_quick(tab, dx, dy)
    if kind == "magnetic-lasso":
        st = _st(tab)
        pts = st.pop("mag_points", None)
        tab.canvas.delete("tkprev")
        if not pts or len(pts) < 3:
            _status(tab, "磁性套索：这一笔太短")
            return True
        ctx = _ctx(tab)
        arr = np.asarray(ctx["full"], np.uint8) if ctx is not None else np.zeros(
            (tab.psd.height, tab.psd.width, 3), np.uint8)
        snapped = _magnetic(tab, pts, arr[..., :3] if arr.ndim == 3 else arr)
        m = E.poly_mask(tab.psd.size, snapped)
        m = _ui().feather_mask(tab, m)
        return commit_sel(tab, m, f"磁性套索 {len(snapped)} 点（已吸到边缘）")
    if kind == "slice-select":
        return _release_slice_select(tab, dx, dy)
    if kind == "slice":
        return _release_slice(tab, dx, dy)
    if kind == "frame":
        return _release_frame(tab, dx, dy)
    if kind == "ruler":
        return _release_ruler(tab, dx, dy)
    if kind == "spot-heal" or kind == "red-eye":
        return _release_retouch(tab, dx, dy)
    if kind == "heal":
        if "heal_src" in _st(tab) and "rt_points" not in _st(tab):
            return True
        return _release_retouch(tab, dx, dy)
    if kind == "patch":
        return _release_patch(tab, dx, dy)
    if kind == "content-move":
        return _release_content_move(tab, dx, dy)
    if kind in ("history-brush", "art-history"):
        return _release_history(tab, dx, dy, kind == "art-history")
    if kind == "bg-eraser":
        tab.canvas.delete("tkring")
        return True
    if kind == "mat-drop":
        return _release_mat_drop(tab, dx, dy)
    if kind == "pencil":
        return _release_pencil(tab, dx, dy)
    if kind == "pattern-stamp":
        return _release_pat_stamp(tab, dx, dy)
    if kind == "color-replace":
        return _release_color_replace(tab, dx, dy)
    if kind == "mixer":
        return _release_mixer(tab, dx, dy)
    if kind in ("blur", "sharpen", "smudge", "dodge", "burn", "sponge"):
        return _release_tone(tab, dx, dy)
    if kind == "pen":
        return _release_pen(tab, dx, dy)
    if kind == "free-pen":
        return _release_free_pen(tab, dx, dy)
    if kind == "path-select":
        return _release_path_select(tab, dx, dy)
    if kind == "direct-select":
        return _release_direct_select(tab, dx, dy)
    if kind.startswith("shape-"):
        return _release_shape(tab, dx, dy)
    if kind.startswith("3d-"):
        return _release_3d(tab, dx, dy)
    return True


def bg_erase_stroke(tab, x, y):
    """背景橡皮擦的拖动：按段擦。"""
    st = _st(tab)
    prev = st.get("bge_prev")
    if prev is None:
        st["bge_prev"] = (x, y)
        return True
    seg = [prev, (x, y)]
    st["bge_prev"] = (x, y)
    return _bg_erase(tab, seg)


def end_path(tab):
    """结束当前路径，保持开放（回车/双击用），不强行闭合。"""
    st = _st(tab)
    cur = st.get("pen_cur")
    if cur is None or cur >= len(_paths(tab)):
        _status(tab, "没有正在画的路径")
        return
    path = _paths(tab)[cur]
    st["pen_cur"] = None
    tab._path_sel = cur
    path["closed"] = False
    _draw_paths(tab)
    _status(tab, f"路径结束：{len(path['anchors'])} 个锚点，保持开放（点回起点才闭合）")


def close_path(tab):
    """回车闭合当前路径（工具栏/快捷键用）。"""
    st = _st(tab)
    cur = st.get("pen_cur")
    if cur is None or cur >= len(_paths(tab)):
        _status(tab, "没有正在画的路径")
        return
    path = _paths(tab)[cur]
    if len(path["anchors"]) < 2:
        _status(tab, "至少两个锚点才能闭合")
        return
    path["closed"] = True
    st["pen_cur"] = None
    _draw_paths(tab)
    _status(tab, f"路径闭合：{len(path['anchors'])} 个锚点")

