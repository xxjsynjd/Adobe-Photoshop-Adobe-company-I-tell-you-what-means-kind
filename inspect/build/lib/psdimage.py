#!/usr/bin/env python3
"""psdimage —— 「图像」菜单的算法层（不依赖 Tk，可在终端单独跑）

菜单结构对齐 Photoshop 2022：
    模式 / 调整 / 自动色调 / 自动对比度 / 自动颜色 / 图像大小 / 画布大小 /
    图像旋转 / 裁剪 / 裁切 / 显示全部 / 复制 / 应用图像 / 计算 / 变量 / 应用数据组

约定：所有「调整」函数签名都是  adj(rgb_uint8_HxWx3, **params) -> rgb_uint8
，只动 RGB，alpha 由调用方另行保留。
"""
import io
import math

import numpy as np
from PIL import Image, ImageFilter
from psd_tools import PSDImage
from psd_tools.api.layers import PixelLayer
from psd_tools.constants import ChannelID

_EPS = 1e-6


# ======================================================================
# 基础工具
# ======================================================================

def _f(rgb):
    return np.asarray(rgb, np.float32) / 255.0


def _u(x):
    return (np.clip(x, 0.0, 1.0) * 255.0 + 0.5).astype(np.uint8)


def _lum(rgb):
    """Rec.601 亮度，用来做各种权重。"""
    f = _f(rgb)
    return 0.299 * f[..., 0] + 0.587 * f[..., 1] + 0.114 * f[..., 2]


def rgb_to_hsl(rgb):
    f = _f(rgb)
    mx = f.max(-1)
    mn = f.min(-1)
    l = (mx + mn) / 2.0
    d = mx - mn
    s = np.where(d < _EPS, 0.0, d / (1.0 - np.abs(2.0 * l - 1.0) + _EPS))
    r, g, b = f[..., 0], f[..., 1], f[..., 2]
    h = np.zeros_like(l)
    dm = np.where(d < _EPS, 1.0, d)
    mask_r = (mx == r) & (d >= _EPS)
    mask_g = (mx == g) & (d >= _EPS)
    mask_b = (mx == b) & (d >= _EPS)
    h[mask_r] = (((g - b) / dm) % 6.0)[mask_r]
    h[mask_g] = ((b - r) / dm + 2.0)[mask_g]
    h[mask_b] = ((r - g) / dm + 4.0)[mask_b]
    h = h / 6.0
    h = np.where(h < 0, h + 1.0, h)
    s = np.clip(s, 0.0, 1.0)
    return h, s, l


def hsl_to_rgb(h, s, l):
    h = (h % 1.0) * 6.0
    c = (1.0 - np.abs(2.0 * l - 1.0)) * s
    x = c * (1.0 - np.abs(h % 2.0 - 1.0))
    m = l - c / 2.0
    r = np.zeros_like(h)
    g = np.zeros_like(h)
    b = np.zeros_like(h)
    seg = h.astype(np.int32) % 6
    for i, (rr, gg, bb) in enumerate([(1, 0, 0), (1, 1, 0), (0, 1, 0),
                                     (0, 1, 1), (0, 0, 1), (1, 0, 1)]):
        k = seg == i
        r[k], g[k], b[k] = c[k] * rr + x[k] * (1 if rr else 0), c[k] * gg + x[k] * (1 if gg else 0), c[k] * bb + x[k] * (1 if bb else 0)
    return np.stack([_u(r + m), _u(g + m), _u(b + m)], -1)


def _pchip_lut(points):
    """控制点 -> 0..255 查找表（单调线性插值 + 轻平滑，够用且不会越界）。"""
    pts = sorted((float(x), float(y)) for x, y in points)
    xs = np.array([p[0] for p in pts])
    ys = np.array([p[1] for p in pts])
    if xs[0] > 0:
        xs = np.insert(xs, 0, 0.0)
        ys = np.insert(ys, 0, ys[0])
    if xs[-1] < 255:
        xs = np.append(xs, 255.0)
        ys = np.append(ys, ys[-1])
    lut = np.interp(np.arange(256), xs, ys)
    if lut.size >= 5:                     # 3 点滑动平均，抹掉折角
        k = np.array([1, 2, 3, 2, 1], np.float32)
        k /= k.sum()
        pad = np.pad(lut, 2, mode="edge")
        lut = np.convolve(pad, k, "valid")
    return np.clip(lut, 0, 255).astype(np.uint8)


def _apply_lut(rgb, lut):
    return lut[np.asarray(rgb, np.uint8)]


# ======================================================================
# 调整 —— 亮度/对比度
# ======================================================================

def adj_brightness_contrast(rgb, brightness=0, contrast=0):
    f = _f(rgb)
    b = float(brightness) / 100.0 * 0.5
    c = float(contrast) / 100.0
    slope = 1.0 + c * (1.8 if c >= 0 else 0.75)
    return _u((f - 0.5) * slope + 0.5 + b)


# ======================================================================
# 调整 —— 色阶
# ======================================================================

def adj_levels(rgb, in_black=0, in_white=255, gamma=1.0,
               out_black=0, out_white=255, channel="RGB"):
    f = _f(rgb)
    ib, iw = float(in_black) / 255.0, float(in_white) / 255.0
    ob, ow = float(out_black) / 255.0, float(out_white) / 255.0
    if iw - ib < _EPS:
        iw = ib + _EPS
    g = max(float(gamma), 0.01)
    span = np.array([1, 1, 1], np.float32)
    if channel in ("红", "绿", "蓝"):
        span[:] = 0
        span["红绿蓝".index(channel)] = 1
    x = np.clip((f - ib) / (iw - ib), 0, 1)
    x = np.power(x, 1.0 / g)
    out = ob + x * (ow - ob)
    res = np.where(span > 0, out, f)
    return _u(res)


# ======================================================================
# 调整 —— 曲线
# ======================================================================

def adj_curves(rgb, points=None, channel="RGB"):
    pts = points or [(0, 0), (64, 64), (128, 128), (192, 192), (255, 255)]
    lut = _pchip_lut(pts)
    if channel == "RGB":
        return _apply_lut(rgb, lut)
    idx = "红绿蓝".index(channel)
    out = np.array(rgb, np.uint8).copy()
    out[..., idx] = _apply_lut(out[..., idx], lut)
    return out


# ======================================================================
# 调整 —— 曝光度
# ======================================================================

def adj_exposure(rgb, exposure=0.0, offset=0.0, gamma=1.0):
    f = _f(rgb) * (2.0 ** float(exposure)) + float(offset)
    f = np.clip(f, 0, 1)
    g = max(float(gamma), 0.01)
    if abs(g - 1.0) > _EPS:
        f = np.power(f, 1.0 / g)
    return _u(f)


# ======================================================================
# 调整 —— 自然饱和度
# ======================================================================

def adj_vibrance(rgb, vibrance=0, saturation=0):
    h, s, l = rgb_to_hsl(rgb)
    v = float(vibrance) / 100.0
    # 低饱和像素吃得多，高饱和几乎不动（PS 自然饱和度的核心）
    lift = v * (1.0 - s) * 1.4 if v >= 0 else v * s * 1.2
    s = np.clip(s + lift, 0, 1)
    s = np.clip(s * (1.0 + float(saturation) / 100.0), 0, 1)
    return hsl_to_rgb(h, s, l)


# ======================================================================
# 调整 —— 色相/饱和度
# ======================================================================

def adj_hue_saturation(rgb, hue=0, saturation=0, lightness=0,
                       colorize=False, cz_hue=0, cz_sat=25):
    h, s, l = rgb_to_hsl(rgb)
    if colorize:
        h = np.full_like(h, (float(cz_hue) / 360.0) % 1.0)
        s = np.full_like(s, max(float(cz_sat), 0) / 100.0)
    h = (h + float(hue) / 360.0) % 1.0
    s = np.clip(s * (1.0 + float(saturation) / 100.0), 0, 1)
    lv = float(lightness) / 100.0
    if lv >= 0:
        l = l + (1.0 - l) * lv
    else:
        l = l + l * lv
    return hsl_to_rgb(h, s, np.clip(l, 0, 1))


# ======================================================================
# 调整 —— 色彩平衡
# ======================================================================

def adj_color_balance(rgb, shadows=(0, 0, 0), midtones=(0, 0, 0),
                      highlights=(0, 0, 0), preserve=True):
    f = _f(rgb)
    lum = _lum(rgb)
    w_s = np.clip(1.0 - lum / 0.5, 0, 1)
    w_h = np.clip((lum - 0.5) / 0.5, 0, 1)
    w_m = np.clip(1.0 - w_s - w_h, 0, 1)
    out = f.copy()
    for w, shift in ((w_s, shadows), (w_m, midtones), (w_h, highlights)):
        for i in range(3):
            out[..., i] += (float(shift[i]) / 100.0) * 0.5 * w
    out = np.clip(out, 0, 1)
    if preserve:
        # 亮度保持：把色度压回去，避免滑块把画面整体提亮
        base = _lum(rgb)
        new = 0.299 * out[..., 0] + 0.587 * out[..., 1] + 0.114 * out[..., 2]
        out = np.clip(out + (base - new)[..., None], 0, 1)
    return _u(out)


# ======================================================================
# 调整 —— 黑白
# ======================================================================

def adj_black_white(rgb, red=40, green=60, blue=40, tint=None, tint_amount=0):
    w = np.array([float(red), float(green), float(blue)], np.float32)
    if w.sum() < _EPS:
        w = np.array([40, 60, 40], np.float32)
    w = w / w.sum()
    f = _f(rgb)
    g = (f * w).sum(-1)
    out = np.stack([g, g, g], -1)
    if tint is not None and float(tint_amount) > 0:
        t = np.array([c / 255.0 for c in tint[:3]], np.float32)
        k = float(tint_amount) / 100.0
        out = out * (1 - k) + (g[..., None] * (t / max(t.mean(), _EPS))).clip(0, 1) * k
    return _u(out)


# ======================================================================
# 调整 —— 照片滤镜
# ======================================================================

def adj_photo_filter(rgb, color=(236, 138, 0), density=25, preserve=True):
    f = _f(rgb)
    c = np.array([float(v) / 255.0 for v in color[:3]], np.float32)
    d = max(float(density), 0) / 100.0
    # 滤镜色「滤色」叠加，density 控制浓度
    filt = 1.0 - (1.0 - f) * (1.0 - c)
    out = f * (1 - d) + filt * d
    if preserve:
        base = _lum(rgb)
        new = 0.299 * out[..., 0] + 0.587 * out[..., 1] + 0.114 * out[..., 2]
        out = np.clip(out + (base - new)[..., None], 0, 1)
    return _u(out)


# ======================================================================
# 调整 —— 通道混合器
# ======================================================================

def adj_channel_mixer(rgb, rr=100, rg=0, rb=0, gr=0, gg=100, gb=0,
                      br=0, bg=0, bb=100, constant_r=0, constant_g=0,
                      constant_b=0, monochrome=False):
    f = _f(rgb)
    m = np.array([[rr, rg, rb], [gr, gg, gb], [br, bg, bb]], np.float32) / 100.0
    out = np.einsum("ij,hwj->hwi", m, f)
    out[..., 0] += float(constant_r) / 100.0
    out[..., 1] += float(constant_g) / 100.0
    out[..., 2] += float(constant_b) / 100.0
    if monochrome:
        g = (f * np.array([0.299, 0.587, 0.114], np.float32)).sum(-1)
        out = np.stack([g, g, g], -1)
    return _u(np.clip(out, 0, 1))


# ======================================================================
# 调整 —— 颜色查找
# ======================================================================

PRESETS = {
    "无": None,
    "冷调（蓝）": np.array([[0.95, 0.02, 0.05], [0.0, 0.96, 0.06], [0.05, 0.05, 1.05]], np.float32),
    "暖调（橙）": np.array([[1.06, 0.03, 0.0], [0.02, 1.0, 0.0], [0.0, 0.04, 0.9]], np.float32),
    "褪色胶片": np.array([[0.9, 0.1, 0.06], [0.06, 0.9, 0.06], [0.06, 0.1, 0.9]], np.float32),
    "高对比黑白": np.array([[0.33, 0.33, 0.34], [0.33, 0.33, 0.34], [0.33, 0.33, 0.34]], np.float32),
    "青橙电影": np.array([[1.02, 0.0, 0.12], [0.0, 0.98, 0.05], [0.14, 0.0, 0.92]], np.float32),
}


def read_cube(path):
    """解析 .cube 3D LUT，返回 (size, np.ndarray[size^3,3])。"""
    size = None
    rows = []
    with open(path, "r", errors="ignore") as fh:
        for line in fh:
            s = line.strip()
            if not s or s.startswith("#"):
                continue
            if s.upper().startswith("TITLE"):
                continue
            if s.upper().startswith("LUT_3D_SIZE"):
                size = int(s.split()[-1])
                continue
            if s.upper().startswith(("DOMAIN_MIN", "DOMAIN_MAX")):
                continue
            parts = s.split()
            if len(parts) == 3:
                try:
                    rows.append([float(x) for x in parts])
                except ValueError:
                    continue
    if not size or not rows:
        raise ValueError("不是有效的 .cube 文件")
    arr = np.array(rows[: size ** 3], np.float32).reshape(size, size, size, 3)
    return size, arr


def _cube_lookup(rgb, cube):
    size, arr = cube
    f = _f(rgb)
    idx = f * (size - 1)
    lo = np.floor(idx).astype(np.int32)
    hi = np.clip(lo + 1, 0, size - 1)
    t = idx - lo
    lo = np.clip(lo, 0, size - 1)
    c000 = arr[lo[..., 2], lo[..., 1], lo[..., 0]]
    c001 = arr[lo[..., 2], lo[..., 1], hi[..., 0]]
    c010 = arr[lo[..., 2], hi[..., 1], lo[..., 0]]
    c011 = arr[lo[..., 2], hi[..., 1], hi[..., 0]]
    c100 = arr[hi[..., 2], lo[..., 1], lo[..., 0]]
    c101 = arr[hi[..., 2], lo[..., 1], hi[..., 0]]
    c110 = arr[hi[..., 2], hi[..., 1], lo[..., 0]]
    c111 = arr[hi[..., 2], hi[..., 1], hi[..., 0]]
    tx, ty, tz = t[..., 0:1], t[..., 1:2], t[..., 2:3]
    out = ((c000 * (1 - tx) + c001 * tx) * (1 - ty) + (c010 * (1 - tx) + c011 * tx) * ty) * (1 - tz) + \
          ((c100 * (1 - tx) + c101 * tx) * (1 - ty) + (c110 * (1 - tx) + c111 * tx) * ty) * tz
    return _u(out)


def adj_color_lookup(rgb, preset="无", cube_path=None, strength=100):
    base = np.array(rgb, np.uint8)
    if cube_path:
        out = _cube_lookup(base, read_cube(cube_path))
    else:
        m = PRESETS.get(preset)
        if m is None:
            return base
        out = _u(np.einsum("ij,hwj->hwi", m, _f(base)))
    k = max(float(strength), 0) / 100.0
    return _u(_f(base) * (1 - k) + _f(out) * k)


# ======================================================================
# 调整 —— 反相 / 色调分离 / 阈值 / 渐变映射
# ======================================================================

def adj_invert(rgb):
    return (255 - np.asarray(rgb, np.uint8)).astype(np.uint8)


def adj_posterize(rgb, levels=4):
    n = max(2, min(int(levels), 255))
    f = _f(rgb)
    q = np.floor(f * (n - 1) + 0.5) / (n - 1)
    return _u(q)


def adj_threshold(rgb, level=128):
    g = _lum(rgb)
    out = np.where(g >= float(level) / 255.0, 1.0, 0.0)
    return _u(np.stack([out, out, out], -1))


def adj_gradient_map(rgb, color1=(0, 0, 0), color2=(255, 255, 255),
                     reverse=False, dither=True):
    g = _lum(rgb)
    if reverse:
        g = 1.0 - g
    c1 = np.array([v / 255.0 for v in color1[:3]], np.float32)
    c2 = np.array([v / 255.0 for v in color2[:3]], np.float32)
    out = c1 + (c2 - c1) * g[..., None]
    if dither:
        rng = np.random.default_rng(12345)
        out = np.clip(out + (rng.random(out.shape) - 0.5) / 255.0, 0, 1)
    return _u(out)


# ======================================================================
# 调整 —— 可选颜色
# ======================================================================

SELECTIVE_TARGETS = ["红色", "黄色", "绿色", "青色", "蓝色", "洋红", "白色", "中性色", "黑色"]
_TARGET_HSL = {"红色": (0.0, 0.08), "黄色": (0.16, 0.06), "绿色": (0.33, 0.15),
               "青色": (0.5, 0.08), "蓝色": (0.66, 0.12), "洋红": (0.83, 0.08)}


def adj_selective_color(rgb, target="红色", cyan=0, magenta=0, yellow=0,
                        black=0, method="相对"):
    f = _f(rgb)
    h, s, l = rgb_to_hsl(rgb)
    if target in _TARGET_HSL:
        center, half = _TARGET_HSL[target]
        d = np.abs(((h - center + 0.5) % 1.0) - 0.5)
        mask = np.clip(1.0 - d / max(half, _EPS), 0, 1) * np.clip(s * 3.0, 0, 1)
    elif target == "白色":
        mask = np.clip((l - 0.75) / 0.25, 0, 1)
    elif target == "黑色":
        mask = np.clip((0.25 - l) / 0.25, 0, 1)
    else:  # 中性色
        mask = np.clip(1.0 - np.abs(l - 0.5) / 0.5, 0, 1) * np.clip(1.0 - s * 2.0, 0, 1)

    cmy = np.array([float(cyan), float(magenta), float(yellow)], np.float32) / 100.0
    k = float(black) / 100.0
    if method == "绝对":
        delta = -(cmy * 0.6 + k * 0.4) * mask[..., None]
    else:
        delta = -(cmy * 0.35 + k * 0.2) * mask[..., None] * (1.0 - f) * 2.0
    return _u(np.clip(f + delta, 0, 1))


# ======================================================================
# 调整 —— 阴影/高光
# ======================================================================

def adj_shadows_highlights(rgb, shadows=35, highlights=0, radius=30,
                           color_corr=0, midtones=0):
    f = _f(rgb)
    lum = _lum(rgb)
    ref = np.array(Image.fromarray((lum * 255).astype(np.uint8)).filter(
        ImageFilter.GaussianBlur(max(int(radius), 1)))) / 255.0
    s = float(shadows) / 100.0
    # 暗部提亮：参考亮度越低提得越多
    lift = s * np.clip(1.0 - ref, 0, 1) * 0.75
    out = f + lift[..., None] * (1.0 - f)
    hgt = float(highlights) / 100.0
    drop = hgt * np.clip(ref, 0, 1) * 0.6
    out = out - drop[..., None] * out
    if color_corr:
        out = out + (float(color_corr) / 100.0) * 0.1
    mt = float(midtones) / 100.0
    if mt:
        out = out + mt * 0.3 * (0.5 - np.abs(f - 0.5))
    return _u(np.clip(out, 0, 1))


# ======================================================================
# 自动色调 / 自动对比度 / 自动颜色
# ======================================================================

def _percentile_stretch(rgb, lo=0.005, hi=0.995, per_channel=True):
    f = _f(rgb)
    if per_channel:
        out = np.empty_like(f)
        for i in range(3):
            c = f[..., i]
            a, b = np.percentile(c, [lo * 100, hi * 100])
            if b - a < _EPS:
                out[..., i] = c
            else:
                out[..., i] = (c - a) / (b - a)
    else:
        a, b = np.percentile(f, [lo * 100, hi * 100])
        out = (f - a) / max(b - a, _EPS)
    return _u(np.clip(out, 0, 1))


def adj_auto_tone(rgb):
    return _percentile_stretch(rgb, 0.005, 0.995, True)


def adj_auto_contrast(rgb):
    return _percentile_stretch(rgb, 0.005, 0.995, False)


def adj_auto_color(rgb, strength=80):
    f = _f(rgb)
    avg = f.reshape(-1, 3).mean(0)
    target = float(avg.mean())
    gains = np.array([target / max(c, _EPS) for c in avg], np.float32)
    out = np.clip(f * gains, 0, 1)
    k = float(strength) / 100.0
    out = f * (1 - k) + out * k
    return _u(out)


# ======================================================================
# 文档级：与图层打交道的工具
# ======================================================================

ADJ_KINDS = ("adjustment", "levels", "brightnesscontrast", "curves",
             "huesaturation", "colorbalance", "blackandwhite", "photofilter",
             "channelmixer", "gradientfill", "patternfill", "solidcolorfill")


def pixel_layers(psd):
    """所有可像素操作的叶层（组只递归、调整层跳过）。"""
    for lay in psd.descendants():
        if lay.is_group():
            continue
        if getattr(lay, "kind", "") in ADJ_KINDS:
            continue
        yield lay


def layer_pixels(layer):
    if layer is None or layer.is_group():
        return None, 0, 0
    im = layer.topil()
    if im is None:
        return None, 0, 0
    return im.convert("RGBA"), int(layer.left), int(layer.top)


def set_layer_pixels(layer, img, left, top):
    """原地替换像素（保持名字/可见性/父级顺序/不透明度/混合模式），返回新图层对象。"""
    psd = layer._psd
    parent = layer.parent
    idx = parent.index(layer)
    name = layer.name
    vis = layer.is_visible()
    try:
        op = layer.opacity
    except Exception:
        op = None
    try:
        bm = layer.blend_mode
    except Exception:
        bm = None
    new = PixelLayer.frompil(img.convert("RGBA"), psd, "tmp",
                             top=int(round(top)), left=int(round(left)))
    new.name = name
    parent.remove(layer)
    parent.insert(idx, new)
    new.visible = vis
    if op is not None:
        try:
            new.opacity = op
        except Exception:
            pass
    if bm is not None:
        try:
            new.blend_mode = bm
        except Exception:
            pass
    return new


def doc_size(psd):
    return int(psd.width), int(psd.height)


def set_doc_size(psd, w, h):
    psd._record.header.width = int(w)
    psd._record.header.height = int(h)


def union_bbox(psd):
    boxes = [l.bbox for l in pixel_layers(psd) if l.bbox is not None]
    if not boxes:
        return (0, 0, doc_size(psd)[0], doc_size(psd)[1])
    return (min(b[0] for b in boxes), min(b[1] for b in boxes),
            max(b[2] for b in boxes), max(b[3] for b in boxes))


RESAMPLE = {"最近邻": Image.NEAREST, "双线性": Image.BILINEAR,
            "双三次": Image.BICUBIC, "兰索斯": Image.LANCZOS}


def resize_document(psd, w, h, method="双三次"):
    """图像大小：整份文档等比（或强制）缩放，所有图层像素一起缩。"""
    w, h = int(w), int(h)
    ow, oh = doc_size(psd)
    if w < 1 or h < 1:
        raise ValueError("尺寸必须 ≥ 1")
    sx, sy = w / float(ow), h / float(oh)
    rs = RESAMPLE.get(method, Image.LANCZOS)
    for lay in list(pixel_layers(psd)):
        im, left, top = layer_pixels(lay)
        if im is None:
            continue
        nw = max(1, int(round(im.width * sx)))
        nh = max(1, int(round(im.height * sy)))
        new = im.resize((nw, nh), rs)
        set_layer_pixels(lay, new, left * sx, top * sy)
    set_doc_size(psd, w, h)
    return w, h


ANCHORS = ["左上", "中上", "右上", "左中", "居中", "右中", "左下", "中下", "右下"]


def canvas_size(psd, w, h, anchor="居中", relative=False):
    """画布大小：只改画布，图层按锚点平移（不缩放）。"""
    w, h = int(w), int(h)
    ow, oh = doc_size(psd)
    if relative:
        w, h = ow + w, oh + h
    if w < 1 or h < 1:
        raise ValueError("尺寸必须 ≥ 1")
    ax = ANCHORS.index(anchor) % 3      # 0 左 1 中 2 右
    ay = ANCHORS.index(anchor) // 3     # 0 上 1 中 2 下
    dw, dh = w - ow, h - oh
    dx = {0: 0, 1: dw // 2, 2: dw}[ax]
    dy = {0: 0, 1: dh // 2, 2: dh}[ay]
    for lay in list(pixel_layers(psd)):
        im, left, top = layer_pixels(lay)
        if im is None:
            continue
        set_layer_pixels(lay, im, left + dx, top + dy)
    set_doc_size(psd, w, h)
    return w, h, dx, dy


def rotate_document(psd, angle=90, expand=True):
    """图像旋转：整份画布（含所有图层）一起转。"""
    angle = float(angle)
    ow, oh = doc_size(psd)
    if abs(angle - 90) < 1e-6 or abs(angle - 270) < 1e-6 or abs(angle + 90) < 1e-6:
        cw = abs(angle) % 360 == 90
        for lay in list(pixel_layers(psd)):
            im, left, top = layer_pixels(lay)
            if im is None:
                continue
            new = im.transpose(Image.ROTATE_90 if angle > 0 else Image.ROTATE_270)
            if angle > 0:                       # 顺时针：x' = H - y, y' = x
                nl = oh - (top + im.height)
                nt = left
            else:
                nl = top
                nt = ow - (left + im.width)
            set_layer_pixels(lay, new, nl, nt)
        set_doc_size(psd, oh, ow)
        return oh, ow
    if abs(abs(angle) - 180) < 1e-6:
        for lay in list(pixel_layers(psd)):
            im, left, top = layer_pixels(lay)
            if im is None:
                continue
            new = im.transpose(Image.ROTATE_180)
            set_layer_pixels(lay, new, ow - (left + im.width), oh - (top + im.height))
        return ow, oh
    # 任意角度：逐层旋转后取并集，扩展画布（PS 的「任意角度」不勾选裁剪时就是这样）
    a = math.radians(angle)
    ca, sa = math.cos(a), math.sin(a)
    entries = []
    for lay in list(pixel_layers(psd)):
        im, left, top = layer_pixels(lay)
        if im is None:
            continue
        new = im.rotate(angle, resample=Image.BICUBIC, expand=True)
        cx, cy = left + im.width / 2.0, top + im.height / 2.0
        # 新图层中心绕画布中心旋转
        px, py = (cx - ow / 2.0, cy - oh / 2.0)
        nx = px * ca - py * sa
        ny = px * sa + py * ca
        nl = ow / 2.0 + nx - new.width / 2.0
        nt = oh / 2.0 + ny - new.height / 2.0
        entries.append((lay, new, nl, nt))
    if not entries:
        return ow, oh
    x0 = min(e[2] for e in entries)
    y0 = min(e[3] for e in entries)
    x1 = max(e[2] + e[1].width for e in entries)
    y1 = max(e[3] + e[1].height for e in entries)
    if not expand:
        x0, y0, x1, y1 = 0, 0, ow, oh
    shift_x, shift_y = -x0, -y0
    for lay, new, nl, nt in entries:
        set_layer_pixels(lay, new, nl + shift_x, nt + shift_y)
    set_doc_size(psd, int(round(x1 - x0)), int(round(y1 - y0)))
    return doc_size(psd)


def flip_document(psd, horizontal=True):
    ow, oh = doc_size(psd)
    for lay in list(pixel_layers(psd)):
        im, left, top = layer_pixels(lay)
        if im is None:
            continue
        new = im.transpose(Image.FLIP_LEFT_RIGHT if horizontal else Image.FLIP_TOP_BOTTOM)
        if horizontal:
            set_layer_pixels(lay, new, ow - (left + im.width), top)
        else:
            set_layer_pixels(lay, new, left, oh - (top + im.height))
    return doc_size(psd)


def crop_document(psd, box):
    """裁剪：把画布裁到 box（文档坐标），图层一起裁。"""
    x0, y0, x1, y1 = [int(round(v)) for v in box]
    ow, oh = doc_size(psd)
    x0, x1 = sorted((max(0, x0), min(ow, x1)))
    y0, y1 = sorted((max(0, y0), min(oh, y1)))
    w, h = x1 - x0, y1 - y0
    if w < 1 or h < 1:
        raise ValueError("裁切区域为空")
    for lay in list(pixel_layers(psd)):
        im, left, top = layer_pixels(lay)
        if im is None:
            continue
        box_l = (max(0, x0 - left), max(0, y0 - top),
                 min(im.width, x1 - left), min(im.height, y1 - top))
        if box_l[2] <= box_l[0] or box_l[3] <= box_l[1]:
            continue                        # 完全在裁剪框外，保持原样（不删层）
        piece = im.crop(box_l)
        nl = max(left, x0) - x0
        nt = max(top, y0) - y0
        set_layer_pixels(lay, piece, nl, nt)
    set_doc_size(psd, w, h)
    return w, h


_ZERO_CACHE = {}


def _zeros(w, h):
    key = (w, h)
    if key not in _ZERO_CACHE:
        _ZERO_CACHE[key] = np.zeros((h, w), np.uint8)
    return _ZERO_CACHE[key]


def decode_channel(raw, w, h, depth):
    """通道原始字节 -> uint8 (h, w)。支持 1 / 8 / 16（大端）/ 32（大端浮点）。"""
    if depth == 8:
        return np.frombuffer(raw, np.uint8)[: w * h].reshape(h, w)
    if depth == 16:
        arr = np.frombuffer(raw, ">u2")[: w * h].reshape(h, w)
        return (arr >> 8).astype(np.uint8)
    if depth == 32:
        arr = np.frombuffer(raw, ">f4")[: w * h].reshape(h, w).astype(np.float32)
        return np.clip(arr * 255.0, 0, 255).astype(np.uint8)
    if depth == 1:
        rows = np.frombuffer(raw, np.uint8)
        row_bytes = (w + 7) // 8
        rows = rows[: row_bytes * h].reshape(h, row_bytes)
        bits = np.unpackbits(rows, axis=1)[:, :w]
        return (bits * 255).astype(np.uint8)
    raise ValueError(f"不支持的深度 {depth}")


def layer_image(lay):
    """画布/缩略图统一入口：非 RGB/灰度文档走自解码，其它仍用 psd-tools。"""
    try:
        native = int(lay._psd.color_mode) not in (3, 1)
    except Exception:
        native = False
    return layer_rgba(lay) if native else lay.topil()


def layer_rgba(lay):
    """按文档色模式把一层解成 RGBA；不依赖 psd-tools 的 merge（它只认 RGB/灰/Lab/CMYK）。"""
    try:
        psd = lay._psd
        w, h = lay.width, lay.height
        if w <= 0 or h <= 0:
            return None
        depth = int(psd.depth)
        version = getattr(psd, "version", 1)
        planes, alpha = {}, None
        for info, ch in zip(lay._record.channel_info, lay._channels):
            cid = int(info.id)
            try:
                raw = ch.get_data(w, h, depth, version)
            except Exception:
                continue
            if not raw:
                continue
            arr = decode_channel(raw, w, h, depth)
            if cid == int(ChannelID.TRANSPARENCY_MASK):
                alpha = arr
            elif cid >= 0:
                planes[cid] = arr

        mode = int(psd.color_mode)
        zero = _zeros(w, h)

        def band(i):
            return Image.fromarray(planes.get(i, zero))

        if mode == 3:                                   # RGB
            base = Image.merge("RGB", [band(0), band(1), band(2)])
        elif mode == 1:                                 # 灰度
            base = band(0).convert("RGB")
        elif mode == 8:                                 # 双色调（当灰度看）
            base = band(0).convert("RGB")
        elif mode == 0:                                 # 位图
            base = band(0).convert("RGB")
        elif mode == 4:                                 # CMYK（文件里是反的）
            inv = [Image.fromarray(255 - planes.get(i, zero)) for i in range(4)]
            base = Image.merge("CMYK", inv).convert("RGB")
        elif mode == 9:                                 # Lab（PSD 规范：L*255/100，a/b 偏移 128）
            # 不能交给 PIL 的 LAB merge：PIL 的 a/b 不偏移，和 PSD 规范不一致
            from psdmode import lab_to_srgb
            lab = np.stack([planes.get(0, zero) / 255.0 * 100.0,
                            planes.get(1, zero).astype(np.float32) - 128.0,
                            planes.get(2, zero).astype(np.float32) - 128.0], -1)
            rgb8 = np.clip(np.rint(lab_to_srgb(lab) * 255.0), 0, 255).astype(np.uint8)
            base = Image.fromarray(rgb8, "RGB")
        elif mode == 2:                                 # 索引
            pal = []
            try:
                pal = list(bytes(psd._record.color_mode_data.value or b"")[:768])
            except Exception:
                pal = []
            p = Image.fromarray(planes.get(0, zero), "P")
            if len(pal) >= 3:
                p.putpalette(pal + [0] * (768 - len(pal)))
            base = p.convert("RGB")
        elif mode == 7:                                 # 多通道
            if 1 in planes and 2 in planes:
                base = Image.merge("RGB", [band(0), band(1), band(2)])
            else:
                base = band(0).convert("RGB")
        else:
            try:
                im = lay.topil()
            except Exception:
                im = None
            return im.convert("RGBA") if im is not None else None

        out = base.convert("RGBA")
        if alpha is not None:
            out.putalpha(Image.fromarray(alpha))
        return out
    except Exception:
        try:
            im = lay.topil()
            return im.convert("RGBA") if im is not None else None
        except Exception:
            return None


def white_flat(psd):
    """拼合后压到白底（PS 转灰度/位图/索引/CMYK 时透明区落白底）。"""
    comp = composite_quick(psd)
    bg = Image.new("RGB", comp.size, (255, 255, 255))
    bg.paste(comp.convert("RGB"), (0, 0), comp.getchannel("A"))
    return bg


def composite_quick(psd):
    """简易合成（不依赖 psd-tools 的 effects，避开描边的老坑）。"""
    base = Image.new("RGBA", doc_size(psd), (0, 0, 0, 0))
    native = int(psd.color_mode) not in (3, 1)

    def draw(container):
        for lay in container:
            if not lay.is_visible():
                continue
            if lay.is_group():
                draw(lay)
                continue
            if getattr(lay, "kind", "") in ADJ_KINDS:
                continue
            im = layer_rgba(lay) if native else lay.topil()
            if im is None:
                continue
            base.alpha_composite(im.convert("RGBA"),
                                 (max(lay.left, 0), max(lay.top, 0)))

    draw(psd)
    return base


def trim_document(psd, basis="左上角像素", sides=("上", "下", "左", "右"), tolerance=0):
    """裁切：按角落颜色/透明像素切掉四周多余边缘。"""
    comp = composite_quick(psd)
    arr = np.array(comp)
    if basis == "透明像素":
        alpha = arr[..., 3]
        mask = alpha > max(int(tolerance), 0)
    else:
        ref = arr[0, 0, :3].astype(np.int32)
        diff = np.abs(arr[..., :3].astype(np.int32) - ref).max(-1)
        mask = diff > max(int(tolerance), 1)
    ys, xs = np.where(mask)
    if xs.size == 0:
        raise ValueError("整张图都是背景色/透明，没有可保留的内容")
    box = [int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1]
    ow, oh = doc_size(psd)
    if "左" not in sides:
        box[0] = 0
    if "上" not in sides:
        box[1] = 0
    if "右" not in sides:
        box[2] = ow
    if "下" not in sides:
        box[3] = oh
    return crop_document(psd, box)


def reveal_all(psd):
    """显示全部：把画布扩到所有图层内容的并集。"""
    box = union_bbox(psd)
    ow, oh = doc_size(psd)
    x0, y0 = min(0, box[0]), min(0, box[1])
    x1, y1 = max(ow, box[2]), max(oh, box[3])
    dx, dy = -x0, -y0
    for lay in list(pixel_layers(psd)):
        im, left, top = layer_pixels(lay)
        if im is None:
            continue
        set_layer_pixels(lay, im, left + dx, top + dy)
    set_doc_size(psd, int(x1 - x0), int(y1 - y0))
    return doc_size(psd)


def duplicate_document(psd):
    buf = io.BytesIO()
    psd.save(buf)
    buf.seek(0)
    return PSDImage.open(buf)


# ======================================================================
# 模式 / 位深
# ======================================================================

def convert_to_grayscale(psd):
    """转灰度：拼合成一张灰度图重建文档（PS 转灰度本来就要求拼合）。

    PS 的做法是透明区域落成白底（灰度文档没有透明层），这里照做：
    先把合成图压到白底，再转 L。
    """
    comp = composite_quick(psd)
    flat = Image.new("RGB", comp.size, (255, 255, 255))
    flat.paste(comp.convert("RGB"), (0, 0), comp.getchannel("A"))
    g = flat.convert("L")
    new = PSDImage.new("L", doc_size(psd))
    lay = PixelLayer.frompil(g, new, "背景")
    lay.name = "背景"
    new.append(lay)
    return new


def convert_to_rgb(psd):
    comp = composite_quick(psd)
    flat = Image.new("RGB", comp.size, (255, 255, 255))
    flat.paste(comp.convert("RGB"), (0, 0), comp.getchannel("A"))
    new = PSDImage.new("RGB", doc_size(psd))
    lay = PixelLayer.frompil(flat.convert("RGBA"), new, "背景")
    lay.name = "背景"
    new.append(lay)
    return new


MODE_LABEL = {0: "位图", 1: "灰度", 2: "索引颜色", 3: "RGB 颜色", 4: "CMYK 颜色",
              7: "多通道", 8: "双色调", 9: "Lab 颜色"}


def mode_note(target):
    """不支持的模式的说明文案（照 psd-tools 的实际限制写，不糊弄）。"""
    return (f"「{target}」需要把每个图层通道按 1/4 通道、16/32 位重新编码；"
            f"当前 psd-tools 1.10.9 的 PixelLayer.frompil 只接受 RGB/RGBA/灰度，"
            f"强行改文档头会导致存盘后通道字节数不匹配（已验证报 "
            f"Expected 128 bytes but decoded 64 bytes）。"
            f"本版可用的模式：RGB 颜色 ↔ 灰度（会拼合图层，与 PS 一致）。")


# ======================================================================
# 应用图像 / 计算
# ======================================================================

BLEND_MODES = ["正常", "正片叠底", "滤色", "叠加", "柔光", "强光", "差值", "变暗", "变亮"]


def blend(base_rgb, src_rgb, mode="正常"):
    b = _f(base_rgb)
    s = _f(src_rgb)
    if mode == "正片叠底":
        out = b * s
    elif mode == "滤色":
        out = 1.0 - (1.0 - b) * (1.0 - s)
    elif mode == "叠加":
        out = np.where(b <= 0.5, 2 * b * s, 1.0 - 2 * (1.0 - b) * (1.0 - s))
    elif mode == "柔光":
        out = np.where(s <= 0.5, b - (1 - 2 * s) * b * (1 - b),
                       b + (2 * s - 1) * (np.sqrt(np.clip(b, 0, 1)) - b))
    elif mode == "强光":
        out = np.where(s <= 0.5, 2 * b * s, 1.0 - 2 * (1.0 - b) * (1.0 - s))
    elif mode == "差值":
        out = np.abs(b - s)
    elif mode == "变暗":
        out = np.minimum(b, s)
    elif mode == "变亮":
        out = np.maximum(b, s)
    else:
        out = s
    return _u(out)


def apply_image(psd, src_img, layer=None, mode="正常", opacity=100, mask_mode="无"):
    """应用图像：把另一张同尺寸图按混合模式盖到目标图层（没有就打一层）。"""
    w, h = doc_size(psd)
    src = src_img.convert("RGBA")
    if src.size != (w, h):
        src = src.resize((w, h), Image.LANCZOS)
    if layer is None:
        base = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        left = top = 0
    else:
        base, left, top = layer_pixels(layer)
        if base is None:
            base = Image.new("RGBA", (w, h), (0, 0, 0, 0))
            left = top = 0
    # 把文档坐标对齐：图层的 (left,top) 不为 0 时，先补成整画布再运算
    canvas = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    canvas.alpha_composite(base, (max(left, 0), max(top, 0)))
    a = np.array(canvas).astype(np.float32)
    s = np.array(src).astype(np.float32)
    op = max(0, min(float(opacity), 100)) / 100.0
    sa = (s[..., 3:4] / 255.0) * op
    if mask_mode == "反相":
        sa = sa * (1.0 - _lum(src)[..., None])
    mixed = blend(a[..., :3].astype(np.uint8), s[..., :3].astype(np.uint8), mode).astype(np.float32)
    a[..., :3] = a[..., :3] * (1 - sa) + mixed * sa
    out = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8), "RGBA")
    if layer is None:
        return new_layer(psd, out, "应用图像")
    return set_layer_pixels(layer, out, 0, 0)


def new_layer(psd, img, name):
    lay = PixelLayer.frompil(img.convert("RGBA"), psd, "tmp", top=0, left=0)
    lay.name = name
    psd.append(lay)
    return lay


def calculate(psd, src_img, mode="正片叠底", opacity=100):
    """计算：两图通道混合后打一层新图层。"""
    w, h = doc_size(psd)
    base = composite_quick(psd).convert("RGB")
    if src_img.size != (w, h):
        src_img = src_img.convert("RGB").resize((w, h), Image.LANCZOS)
    mixed = blend(np.array(base), np.array(src_img.convert("RGB")), mode)
    a = np.dstack([mixed, np.full((h, w, 1), 255 * max(0, min(opacity, 100)) / 100.0, np.uint8)])
    return new_layer(psd, Image.fromarray(a.astype(np.uint8), "RGBA"), "计算")


# ======================================================================
# 数据组（变量）
# ======================================================================

def read_data_sets(csv_path):
    """读 CSV 数据组：第一行是字段名，其余每行一组。"""
    import csv
    rows = []
    with open(csv_path, newline="", encoding="utf-8-sig") as fh:
        rd = csv.DictReader(fh)
        for r in rd:
            rows.append(dict(r))
    return rows
