#!/usr/bin/env python3
"""psdlayers —— 图层合成引擎：混合模式 / 不透明度 / 图层样式 / 组递归

psd-tools 自带的合成遇到缺字段的效果描述符会整份失败，而且不认我们自己的样式，
所以这里做一套独立的合成器：图层样式按“路径”存放，侧车 JSON 持久化。
"""
import json
import os

import numpy as np
import psdimage as PI
import psdfilladj as FA
from PIL import Image

def _nd():
    """scipy 只在真用到模糊/膨胀/腐蚀时才导入：启动时省几百 MB 常驻内存。"""
    from scipy import ndimage
    return ndimage


BLEND_NAMES = [
    "正常", "正片叠底", "滤色", "叠加", "柔光", "强光", "差值", "排除",
    "变暗", "变亮", "颜色加深", "颜色减淡", "线性光", "点光", "实色混合", "线性减淡(添加)",
]

_BLEND_SHORT = {
    "正片叠底": "正片", "颜色加深": "加深", "颜色减淡": "减淡",
    "线性光": "线光", "实色混合": "实色", "线性减淡(添加)": "添加",
}

_PSD_ENUM = {
    "正常": "NORMAL", "正片叠底": "MULTIPLY", "滤色": "SCREEN", "叠加": "OVERLAY",
    "柔光": "SOFT_LIGHT", "强光": "HARD_LIGHT", "差值": "DIFFERENCE", "排除": "EXCLUSION",
    "变暗": "DARKEN", "变亮": "LIGHTEN", "颜色加深": "COLOR_BURN", "颜色减淡": "COLOR_DODGE",
    "线性光": "LINEAR_LIGHT", "点光": "PIN_LIGHT", "实色混合": "HARD_MIX",
    "线性减淡(添加)": "LINEAR_DODGE",
}

STYLE_KEYS = ["投影", "内阴影", "外发光", "内发光", "描边", "颜色叠加", "渐变叠加", "斜面和浮雕"]


def new_style():
    return {
        "投影": {"on": False, "color": (0, 0, 0, 255), "opacity": 0.75, "angle": 120, "distance": 6,
                 "size": 6, "spread": 0},
        "内阴影": {"on": False, "color": (0, 0, 0, 255), "opacity": 0.6, "angle": 120, "distance": 4,
                   "size": 5},
        "外发光": {"on": False, "color": (255, 230, 120, 255), "opacity": 0.65, "size": 8},
        "内发光": {"on": False, "color": (255, 255, 200, 255), "opacity": 0.5, "size": 5},
        "描边": {"on": False, "color": (255, 60, 60, 255), "opacity": 1.0, "size": 3, "position": "外部"},
        "颜色叠加": {"on": False, "color": (255, 120, 0, 255), "opacity": 1.0},
        "渐变叠加": {"on": False, "c1": (255, 40, 40, 255), "c2": (40, 80, 255, 255), "opacity": 1.0},
        "斜面和浮雕": {"on": False, "size": 5, "opacity": 0.65,
                       "color1": (255, 255, 255, 255), "color2": (0, 0, 0, 255)},
    }


def style_has_any(style):
    return any(s.get("on") for s in (style or {}).values())


# ---------- 图层路径（稳定 key，替换图层后仍然有效） ----------

def layer_paths(psd):
    """返回 {id(layer): path_tuple}。"""
    out = {}

    def walk(layers, prefix):
        for i, layer in enumerate(layers):
            path = prefix + (i,)
            out[id(layer)] = path
            if layer.is_group():
                walk(layer, path)

    walk(psd, ())
    return out


def layer_by_path(psd, path):
    node = psd
    for i in path:
        children = list(node) if node is not psd else list(psd)
        if i >= len(children):
            return None
        node = children[i]
    return None if path == () else node


def describe(layer, style=None, locks=None):
    parts = []
    if locks:
        if "全部" in locks:
            parts.append("[锁定]")
        else:
            if "像素" in locks:
                parts.append("[锁像素]")
            if "位置" in locks:
                parts.append("[锁位置]")
    if not layer.is_visible():
        parts.append("◌")
    name = layer.name
    extra = []
    try:
        op = int(getattr(layer, "opacity", 255))
        if op < 255:
            extra.append(f"{op/255*100:.0f}%")
    except Exception:
        pass
    try:
        bm = str(getattr(layer, "blend_mode", "NORMAL")).split(".")[-1]
        if bm in ("None", ""):
            bm = "NORMAL"          # 新建的组没填混合模式，别在图层名后面挂个 None
        if bm not in ("NORMAL", "NORMAL"):
            cn = {v: k for k, v in _PSD_ENUM.items()}.get(bm, bm)
            if cn != "正常":
                extra.append(_BLEND_SHORT.get(cn, cn))
    except Exception:
        pass
    if style and style_has_any(style):
        extra.append("fx")
    return (" ".join(parts) + " " if parts else "") + name + (f"  ({' / '.join(extra)})" if extra else "")


def describe_parts(layer, style=None, locks=None):
    """返回 (徽标, 层名, 属性列表)，给两列图层树用（避免单列过长被截断）。"""
    badges, meta = [], []
    if locks:
        if "全部" in locks:
            badges.append("锁定")
        else:
            if "像素" in locks:
                badges.append("锁像素")
            if "位置" in locks:
                badges.append("锁位置")
    try:
        op = int(getattr(layer, "opacity", 255))
        if op < 255:
            meta.append(f"{op/255*100:.0f}%")
    except Exception:
        pass
    try:
        bm = str(getattr(layer, "blend_mode", "NORMAL")).split(".")[-1]
        cn = {v: k for k, v in _PSD_ENUM.items()}.get(bm, bm)
        if bm == "PASS_THROUGH":
            meta.append("穿透")
        elif cn != "正常":
            meta.append(_BLEND_SHORT.get(cn, cn))
    except Exception:
        pass
    if style and style_has_any(style):
        meta.append("fx")
    return badges, layer.name, meta


# ---------- 混合 ----------

def blend_rgb(base, src, mode):
    b = base
    s = src
    if mode == "正片叠底":
        return b * s
    if mode == "滤色":
        return 1 - (1 - b) * (1 - s)
    if mode == "叠加":
        return np.where(b <= 0.5, 2 * b * s, 1 - 2 * (1 - b) * (1 - s))
    if mode == "柔光":
        return np.where(s <= 0.5, 2 * b * s + b * b * (1 - 2 * s),
                        np.sqrt(b) * (2 * s - 1) + 2 * b * (1 - s))
    if mode == "强光":
        return np.where(s <= 0.5, 2 * b * s, 1 - 2 * (1 - b) * (1 - s))
    if mode == "差值":
        return np.abs(b - s)
    if mode == "排除":
        return b + s - 2 * b * s
    if mode == "变暗":
        return np.minimum(b, s)
    if mode == "变亮":
        return np.maximum(b, s)
    if mode == "颜色加深":
        return np.where(s <= 0, 0, np.clip(1 - (1 - b) / np.maximum(s, 1e-6), 0, 1))
    if mode == "颜色减淡":
        return np.where(s >= 1, 1, np.clip(b / np.maximum(1 - s, 1e-6), 0, 1))
    if mode == "线性光":
        return np.clip(b + 2 * s - 1, 0, 1)
    if mode == "点光":
        return np.where(s <= 0.5, np.minimum(b, 2 * s), np.maximum(b, 2 * s - 1))
    if mode == "实色混合":
        return np.where(b + s < 1, 0.0, 1.0)
    if mode == "线性减淡(添加)":
        return np.clip(b + s, 0, 1)
    return s


def composite_pixel(base_rgba, src_rgba, mode="正常"):
    """标准 src-over + 混合模式。两者都是 0..1 的 float 数组。"""
    a = src_rgba[..., 3:4]
    ba = base_rgba[..., 3:4]
    b = base_rgba[..., :3]
    s = src_rgba[..., :3]
    out_a = a + ba * (1 - a)
    mixed = b * ba * (1 - a) + blend_rgb(b, s, mode) * a          # 预乘累加
    out_rgb = mixed / np.maximum(out_a, 1e-6)                      # 还原成直通颜色
    return np.concatenate([np.clip(out_rgb, 0, 1), np.clip(out_a, 0, 1)], axis=2)


# ---------- 图层样式 ----------

def _color_arr(color):
    return np.array(color[:3], np.float32) / 255.0


def _shift(arr, dx, dy):
    out = np.zeros_like(arr)
    h, w = arr.shape[:2]
    xs0, xs1 = max(dx, 0), w + min(dx, 0)
    ys0, ys1 = max(dy, 0), h + min(dy, 0)
    if xs1 <= xs0 or ys1 <= ys0:
        return out
    out[ys0:ys1, xs0:xs1] = arr[ys0 - dy:ys1 - dy, xs0 - dx:xs1 - dx]
    return out


def _blur(mask, size):
    if size <= 0:
        return mask
    return _nd().gaussian_filter(mask, sigma=max(size / 2.0, 0.6))


def _dilate(mask, r):
    if r <= 0:
        return mask
    return _nd().maximum_filter(mask, size=int(r * 2 + 1))


def _erode(mask, r):
    if r <= 0:
        return mask
    return _nd().minimum_filter(mask, size=int(r * 2 + 1))


def _tint(color, mask, opacity):
    """返回 RGBA（RGB 为 color，alpha = mask*opacity）。"""
    h, w = mask.shape
    out = np.zeros((h, w, 4), np.float32)
    out[..., :3] = _color_arr(color)
    out[..., 3] = np.clip(mask * opacity, 0, 1)
    return out


def _grad_tint(c1, c2, mask, opacity):
    h, w = mask.shape
    out = np.zeros((h, w, 4), np.float32)
    ramp = np.linspace(0, 1, w, dtype=np.float32)[None, :, None]
    out[..., :3] = _color_arr(c1) * (1 - ramp) + _color_arr(c2) * ramp
    out[..., 3] = np.clip(mask * opacity, 0, 1)
    return out


def apply_style(layer_rgba, style):
    """layer_rgba 为全画布 0..1 float；返回套用样式后的全画布 RGBA。"""
    if not style or not style_has_any(style):
        return layer_rgba
    A = layer_rgba[..., 3]
    h, w = A.shape
    under = np.zeros((h, w, 4), np.float32)
    over = np.zeros((h, w, 4), np.float32)

    s = style.get("投影", {})
    if s.get("on"):
        ang = np.deg2rad(float(s.get("angle", 120)))
        dx = int(round(np.cos(ang) * float(s.get("distance", 6))))
        dy = int(-round(np.sin(ang) * float(s.get("distance", 6))))
        m = _blur(_dilate(_shift(A, dx, dy), float(s.get("spread", 0))), float(s.get("size", 6)))
        under = composite_pixel(under, _tint(s.get("color", (0, 0, 0, 255)), m, float(s.get("opacity", 0.75))))

    s = style.get("外发光", {})
    if s.get("on"):
        m = np.clip(_blur(A, float(s.get("size", 8))) - A, 0, 1)
        under = composite_pixel(under, _tint(s.get("color", (255, 230, 120, 255)), m, float(s.get("opacity", 0.65))))

    s = style.get("描边", {})
    if s.get("on"):
        width = float(s.get("size", 3))
        r = max(int(round(width)), 1)
        outer = np.clip(_dilate(A, r) - A, 0, 1)
        inner = np.clip(A - _erode(A, r), 0, 1)
        pos = s.get("position", "外部")
        m = outer if pos == "外部" else inner if pos == "内部" else np.clip(_dilate(A, r) - _erode(A, r), 0, 1)
        tint = _tint(s.get("color", (255, 60, 60, 255)), m, float(s.get("opacity", 1.0)))
        under = composite_pixel(under, tint)

    base = layer_rgba

    s = style.get("颜色叠加", {})
    if s.get("on"):
        tint = _tint(s.get("color", (255, 120, 0, 255)), A, float(s.get("opacity", 1.0)))
        base = composite_pixel(base, tint)

    s = style.get("渐变叠加", {})
    if s.get("on"):
        tint = _grad_tint(s.get("c1", (255, 40, 40, 255)), s.get("c2", (40, 80, 255, 255)),
                          A, float(s.get("opacity", 1.0)))
        base = composite_pixel(base, tint)

    s = style.get("内阴影", {})
    if s.get("on"):
        ang = np.deg2rad(float(s.get("angle", 120)))
        dx = int(round(np.cos(ang) * float(s.get("distance", 4))))
        dy = int(-round(np.sin(ang) * float(s.get("distance", 4))))
        m = np.clip(A * (1 - _blur(_shift(A, dx, dy), float(s.get("size", 5)))), 0, 1)
        over = composite_pixel(over, _tint(s.get("color", (0, 0, 0, 255)), m, float(s.get("opacity", 0.6))))

    s = style.get("内发光", {})
    if s.get("on"):
        m = np.clip(A - _blur(A, float(s.get("size", 5))), 0, 1)
        over = composite_pixel(over, _tint(s.get("color", (255, 255, 200, 255)), m, float(s.get("opacity", 0.5))))

    s = style.get("斜面和浮雕", {})
    if s.get("on"):
        rad = float(s.get("size", 5))
        soft = _blur(A, rad)
        gy, gx = np.gradient(soft)
        light = np.clip((-gx - gy) * 2.0, 0, 1) * A
        dark = np.clip((gx + gy) * 2.0, 0, 1) * A
        op = float(s.get("opacity", 0.65))
        over = composite_pixel(over, _tint(s.get("color1", (255, 255, 255, 255)), light, op))
        over = composite_pixel(over, _tint(s.get("color2", (0, 0, 0, 255)), dark, op))

    out = composite_pixel(under, base)
    out = composite_pixel(out, over)
    return out


# ---------- 文档合成 ----------

def _mask_for(masks, path):
    m = (masks or {}).get(path)
    if m is None or not getattr(m, "enabled", True):
        return None
    return m


def render(psd, styles=None, extra=None, masks=None):
    """返回 PIL RGBA 合成图。styles / masks 都以路径元组为键。"""
    styles = styles or {}
    h, w = psd.height, psd.width

    def canvas_empty():
        return np.zeros((h, w, 4), np.float32)

    def layer_full(layer):
        im = PI.layer_image(layer)
        if im is None:
            return None
        arr = np.array(im.convert("RGBA"), np.float32) / 255.0
        lh, lw = arr.shape[:2]
        full = canvas_empty()
        left, top = int(layer.left), int(layer.top)
        xs0, ys0 = max(left, 0), max(top, 0)
        xs1, ys1 = min(left + lw, w), min(top + lh, h)
        if xs1 <= xs0 or ys1 <= ys0:
            return None
        full[ys0:ys1, xs0:xs1] = arr[ys0 - top:ys1 - top, xs0 - left:xs1 - left]
        return full

    def walk(layers, prefix, base):
        # PSD 里 layers[0] 是最底层，按顺序自下而上叠
        for i in range(len(layers)):
            layer = layers[i]
            if not layer.is_visible():
                continue
            path = prefix + (i,)
            opacity = float(getattr(layer, "opacity", 255)) / 255.0
            mode = str(getattr(layer, "blend_mode", "NORMAL")).split(".")[-1]
            mode = {v: k for k, v in _PSD_ENUM.items()}.get(mode, "正常")
            spec = FA.spec_of(layer) if not layer.is_group() else None
            if spec is not None:                 # 调整图层：就地改「下面已经合成好的那一坨」
                try:
                    tmp = Image.fromarray((np.clip(base, 0, 1) * 255).astype(np.uint8), "RGBA")
                    out = np.array(FA.apply(tmp, spec).convert("RGBA"), np.float32) / 255.0
                    base[:] = out
                except Exception:
                    pass
                continue
            if layer.is_group():
                sub = canvas_empty()
                walk(layer, path, sub)
                if opacity < 1.0:
                    sub[..., 3] *= opacity
                base[:] = composite_pixel(base, sub, mode)
                continue
            full = layer_full(layer)
            if full is None:
                continue
            full = apply_style(full, styles.get(path))
            # 蒙版：位图/矢量按像素乘 alpha；剪贴蒙版拿下方 already-composited 的 alpha 当形状
            ma = _mask_for(masks, path)
            if ma is not None:
                if getattr(ma, "kind", "") == "剪贴蒙版":
                    full[..., 3] *= base[..., 3]
                else:
                    a = ma.alpha(psd)
                    if a is not None:
                        full[..., 3] *= a
            if opacity < 1.0:
                full[..., 3] *= opacity
            base[:] = composite_pixel(base, full, mode)

    canvas = canvas_empty()
    walk(psd, (), canvas)
    if extra:
        for lay, style in extra:
            full = layer_full(lay)
            if full is None:
                continue
            canvas[:] = composite_pixel(canvas, apply_style(full, style))
    return Image.fromarray((np.clip(canvas, 0, 1) * 255).astype(np.uint8), "RGBA")


def render_layer(psd, path, style=None, mask=None):
    """单层视图：只画这一层（样式照样生效），其余区域透明。"""
    h, w = psd.height, psd.width
    layer = layer_by_path(psd, path) if path is not None else None
    if layer is None:
        return None
    im = PI.layer_image(layer) if not layer.is_group() else None
    if im is None:
        return None
    arr = np.array(im.convert("RGBA"), np.float32) / 255.0
    lh, lw = arr.shape[:2]
    full = np.zeros((h, w, 4), np.float32)
    left, top = int(layer.left), int(layer.top)
    xs0, ys0 = max(left, 0), max(top, 0)
    xs1, ys1 = min(left + lw, w), min(top + lh, h)
    if xs1 <= xs0 or ys1 <= ys0:
        return None
    full[ys0:ys1, xs0:xs1] = arr[ys0 - top:ys1 - top, xs0 - left:xs1 - left]
    if style and style_has_any(style):
        full = apply_style(full, style)
    if mask is not None and getattr(mask, "enabled", True):
        if getattr(mask, "kind", "") == "剪贴蒙版":
            full[..., 3] *= 0.0        # 单层视图没有下方图层，剪贴就是空的
        else:
            a = mask.alpha(psd)
            if a is not None:
                full[..., 3] *= a
    op = float(getattr(layer, "opacity", 255)) / 255.0
    if op < 1.0:
        full[..., 3] *= op
    return Image.fromarray((np.clip(full, 0, 1) * 255).astype(np.uint8), "RGBA")


# ---------- 侧车持久化 ----------

def sidecar_path(psd_path):
    if not psd_path:
        return None
    return os.path.splitext(psd_path)[0] + ".psdstyles.json"


def dump_styles(path, styles, locks):
    if not path:
        return None
    side = sidecar_path(path)
    data = {"styles": {"|".join(str(p) for p in k): v for k, v in styles.items()},
            "locks": {"|".join(str(p) for p in k): sorted(v) for k, v in locks.items()}}
    with open(side, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    return side


def load_styles(path):
    side = sidecar_path(path)
    if not side or not os.path.exists(side):
        return {}, {}
    try:
        with open(side, encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        return {}, {}
    styles, locks = {}, {}
    for k, v in (data.get("styles") or {}).items():
        styles[tuple(int(x) for x in k.split("|") if x)] = v
    for k, v in (data.get("locks") or {}).items():
        locks[tuple(int(x) for x in k.split("|") if x)] = set(v)
    return styles, locks
