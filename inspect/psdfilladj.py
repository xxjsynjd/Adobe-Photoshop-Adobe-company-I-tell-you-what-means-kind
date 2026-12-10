#!/usr/bin/env python3
"""psdfilladj —— 填充图层（纯色/渐变/图案）与调整图层的创建、参数对话框、合成运算

调整图层在 PSD 里没有 pixel 数据，靠 tagged block 描述「怎么改下面的图」。
本模块的做法是：建一个透明像素图层承载「调整说明」（layer._pf_adj），
真正的算法由本文件的 apply() 在合成时按说明逐层叠加，和 PS 的非破坏性一致，
只是导出给 PS 打开时它看到的是一个空图层（参数保留在本机侧车文件里）。
"""
import math

import numpy as np
from PIL import Image

# --------------------------- 参数表 ---------------------------
# (标题, 键, 最小, 最大, 默认, 步长, 单位)
ADJ_SPECS = {
    "亮度/对比度": [("亮度", "brightness", -150, 150, 0, 1, ""),
                    ("对比度", "contrast", -100, 100, 0, 1, "")],
    "色阶": [("输入黑场", "in_black", 0, 253, 0, 1, ""),
             ("输入白场", "in_white", 2, 255, 255, 1, ""),
             ("灰度系数", "gamma", 0.1, 9.99, 1.0, 0.01, ""),
             ("输出黑场", "out_black", 0, 255, 0, 1, ""),
             ("输出白场", "out_white", 0, 255, 255, 1, "")],
    "曲线": [("输入", "in", 0, 255, 128, 1, ""),
             ("输出", "out", 0, 255, 160, 1, ""),
             ("灰度系数", "gamma", 0.1, 4.0, 1.0, 0.01, "")],
    "色相/饱和度": [("色相", "hue", -180, 180, 0, 1, "°"),
                    ("饱和度", "sat", -100, 100, 0, 1, ""),
                    ("明度", "light", -100, 100, 0, 1, "")],
    "反相": [],
    "阈值": [("阈值色阶", "level", 1, 255, 128, 1, "")],
    "色调分离": [("色阶", "levels", 2, 255, 4, 1, "")],
    "曝光": [("曝光", "exposure", -3.0, 3.0, 0.0, 0.01, "EV"),
             ("偏移", "offset", -0.5, 0.5, 0.0, 0.01, ""),
             ("灰度系数校正", "gamma", 0.1, 2.0, 1.0, 0.01, "")],
    "黑白": [],
    "自然饱和度": [("自然饱和度", "vibrance", -100, 100, 0, 1, ""),
                   ("饱和度", "sat", -100, 100, 0, 1, "")],
}

ADJ_NAMES = tuple(ADJ_SPECS)

FILL_NAMES = ("纯色填充", "渐变填充", "图案填充")

PATTERN_NAMES = ("棋盘", "斜纹", "网点")


def defaults(kind):
    return {row[1]: row[4] for row in ADJ_SPECS.get(kind, [])}


# --------------------------- 运算 ---------------------------

def _lut(kind, p):
    """返回 0..255 的一维查找表。"""
    x = np.arange(256, dtype=np.float32)
    if kind == "亮度/对比度":
        b = float(p.get("brightness", 0)) / 100.0
        c = float(p.get("contrast", 0)) / 100.0
        y = x + 255.0 * b
        if c:
            y = (y - 128.0) * (1.0 + c) + 128.0
        return np.clip(y, 0, 255)
    if kind == "色阶":
        ib = max(0.0, float(p.get("in_black", 0)))
        iw = max(ib + 1.0, float(p.get("in_white", 255)))
        g = max(0.05, float(p.get("gamma", 1.0)))
        ob = float(p.get("out_black", 0))
        ow = float(p.get("out_white", 255))
        t = np.clip((x - ib) / (iw - ib), 0, 1) ** (1.0 / g)
        return np.clip(ob + t * (ow - ob), 0, 255)
    if kind == "曲线":
        i = float(p.get("in", 128))
        o = float(p.get("out", 128))
        g = max(0.05, float(p.get("gamma", 1.0)))
        slope = (o / max(i, 1e-3)) if i > 0 else 1.0
        y = (x * slope) ** (1.0 / g)
        if i < 255:
            y = np.where(x > i, o + (x - i) * ((255.0 - o) / (255.0 - i)), y)
        return np.clip(y, 0, 255)
    if kind == "曝光":
        ev = 2.0 ** float(p.get("exposure", 0.0))
        off = float(p.get("offset", 0.0)) * 255.0
        g = max(0.05, float(p.get("gamma", 1.0)))
        return np.clip(((x * ev + off) / 255.0) ** (1.0 / g) * 255.0, 0, 255)
    if kind == "反相":
        return 255.0 - x
    if kind == "阈值":
        return np.where(x >= float(p.get("level", 128)), 255.0, 0.0)
    if kind == "色调分离":
        n = max(2, int(round(float(p.get("levels", 4))))
                )
        step = 255.0 / (n - 1)
        return np.clip(np.round(x / step) * step, 0, 255)
    if kind == "黑白":
        return x
    return x


def _rgb_luma(a):
    return (0.2126 * a[..., 0] + 0.7152 * a[..., 1] + 0.0722 * a[..., 2])


def apply(img, spec):
    """把一条调整说明作用到 PIL RGBA 图上，返回新的 RGBA 图（alpha 不动）。"""
    if spec is None or img is None:
        return img
    kind = spec.get("kind")
    p = spec.get("params") or {}
    if kind not in ADJ_SPECS:
        return img
    rgba = np.array(img.convert("RGBA"), np.float32)
    rgb = rgba[..., :3]
    out = rgb.copy()

    if kind in ("亮度/对比度", "色阶", "曲线", "曝光", "反相", "阈值", "色调分离"):
        lut = _lut(kind, p)
        idx = np.clip(rgb, 0, 255).astype(np.int32)
        out = np.stack([np.take(lut, idx[..., i]) for i in range(3)], -1).astype(np.float32)
    elif kind == "黑白":
        g = _rgb_luma(rgb)
        out = np.stack([g, g, g], -1)
    elif kind == "色相/饱和度":
        hsv = np.array(Image.fromarray(rgb.astype(np.uint8), "RGB").convert("HSV"), np.float32)
        hsv[..., 0] = (hsv[..., 0] + float(p.get("hue", 0)) * 255.0 / 360.0) % 255.0
        s = float(p.get("sat", 0)) / 100.0
        hsv[..., 1] = np.clip(hsv[..., 1] * (1.0 + s), 0, 255)
        v = float(p.get("light", 0)) / 100.0
        hsv[..., 2] = np.clip(hsv[..., 2] * (1.0 + v) if v >= 0 else hsv[..., 2] * (1.0 + v), 0, 255)
        out = np.array(Image.fromarray(hsv.astype(np.uint8), "HSV").convert("RGB"), np.float32)
    elif kind == "自然饱和度":
        mx = rgb.max(-1)
        mn = rgb.min(-1)
        sat = (mx - mn) / np.maximum(mx, 1.0)            # 0..1
        vib = float(p.get("vibrance", 0)) / 100.0
        s = float(p.get("sat", 0)) / 100.0
        boost = 1.0 + vib * (1.0 - sat) * 1.6 + s
        boost = np.clip(boost, 0.0, 3.0)[..., None]
        mean = rgb.mean(-1, keepdims=True)
        out = np.clip(mean + (rgb - mean) * boost, 0, 255)

    rgba[..., :3] = np.clip(out, 0, 255)
    return Image.fromarray(rgba.astype(np.uint8), "RGBA")


# --------------------------- 造图层 ---------------------------

def _insert_above(tab, layer, new):
    """把 new 插到 layer 上面（PSD 里 index 越小越靠上）。"""
    from psd_tools.api.layers import PixelLayer
    psd = tab.psd
    if layer is None:
        psd.append(new if isinstance(new, PixelLayer) else new)
        return 0
    parent = getattr(layer, "parent", None)
    seq = list(parent if parent is not None and parent.is_group() else psd)
    try:
        idx = seq.index(layer)
    except ValueError:
        idx = 0
    if parent is not None and parent.is_group():
        parent.insert(idx, new)
    else:
        psd.insert(idx, new)


def fill_layer(tab, kind, params=None):
    """造一个填满画布的像素层（纯色/渐变/图案）。"""
    from psd_tools.api.layers import PixelLayer
    params = params or {}
    w, h = tab.psd.width, tab.psd.height
    if kind == "纯色填充":
        color = tuple(params.get("color", (128, 128, 128)))
        im = Image.new("RGBA", (w, h), tuple(list(color) + [255]))
        name = "纯色填充"
    elif kind == "渐变填充":
        im = _gradient(w, h, params.get("c1", (255, 255, 255)),
                       params.get("c2", (0, 0, 0)), float(params.get("angle", 90)))
        name = "渐变填充"
    else:
        im = _pattern(w, h, params.get("pattern", PATTERN_NAMES[0]))
        name = "图案填充"
    lay = PixelLayer.frompil(im, tab.psd, "tmp")
    lay.name = name
    return lay


def _gradient(w, h, c1, c2, angle):
    ang = math.radians(float(angle))
    xs = np.linspace(0, 1, w)[None, :]
    ys = np.linspace(0, 1, h)[:, None]
    t = np.clip(xs * abs(math.cos(ang)) + ys * abs(math.sin(ang)), 0, 1)
    a = np.array(c1, np.float32)[None, None, :]
    b = np.array(c2, np.float32)[None, None, :]
    rgb = a + (b - a) * t[..., None]
    arr = np.concatenate([np.repeat(rgb, h, 0) if rgb.shape[0] == 1 else rgb,
                          np.full((h, w, 1), 255.0)], -1)
    return Image.fromarray(arr.astype(np.uint8), "RGBA")


def _pattern(w, h, name):
    yy, xx = np.mgrid[0:h, 0:w]
    if name == "棋盘":
        cell = 16
        mask = ((xx // cell + yy // cell) % 2).astype(bool)
    elif name == "斜纹":
        mask = (((xx + yy) // 8) % 2).astype(bool)
    else:
        cx, cy = 8, 8
        mask = ((((xx % cx) - cx / 2) ** 2 + ((yy % cy) - cy / 2) ** 2) < (cx / 2.6) ** 2)
    rgb = np.where(mask[..., None], np.array([90, 90, 96], np.float32),
                   np.array([196, 196, 200], np.float32))
    arr = np.concatenate([rgb, np.full((h, w, 1), 255.0)], -1)
    return Image.fromarray(arr.astype(np.uint8), "RGBA")


def adjustment_layer(tab, kind, params=None):
    """调整图层：承载参数的透明像素层 + layer._pf_adj，合成时由 apply() 生效。"""
    from psd_tools.api.layers import PixelLayer
    spec = {"kind": kind, "params": dict(defaults(kind), **(params or {}))}
    im = Image.new("RGBA", (tab.psd.width, tab.psd.height), (0, 0, 0, 0))
    lay = PixelLayer.frompil(im, tab.psd, "tmp")
    lay.name = kind
    try:
        lay.visible = True              # 全透明层 frompil 默认给 visible=False，调整层必须可见才参与合成
    except Exception:
        pass
    try:
        lay._pf_adj = spec
    except Exception:
        pass
    return lay, spec


def spec_of(layer):
    return getattr(layer, "_pf_adj", None)


def is_adjust(layer):
    return spec_of(layer) is not None
