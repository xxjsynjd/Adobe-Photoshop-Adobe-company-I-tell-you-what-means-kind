#!/usr/bin/env python3
"""psdedit —— psdstudio 的编辑引擎（剪贴板 / 填充 / 描边 / 画笔 / 图章 / 变换 / 撤销）

只做像素运算与 PSD 图层读写，不碰界面；界面层（psdedit_ui.py）负责对话框与交互。
"""
import io

import numpy as np
from PIL import Image, ImageFilter
from psd_tools import PSDImage
from psd_tools.api.layers import PixelLayer

BLEND_MODES = ["正常", "正片叠底", "滤色", "叠加"]
POSITIONS = ["内部", "居中", "外部"]


# ---------- psd-tools 的两个坑 ----------

def manual_composite(psd):
    """按图层手动叠加（递归进组），不套混合模式与图层样式。"""
    base = Image.new("RGBA", (psd.width, psd.height), (0, 0, 0, 0))

    def draw(layers):
        for layer in layers:
            if not layer.is_visible():
                continue
            if layer.is_group():
                draw(layer)
                continue
            im = layer.topil()
            if im is None:
                continue
            base.alpha_composite(im.convert("RGBA"), (max(layer.left, 0), max(layer.top, 0)))

    draw(psd)
    return base


def _patch_effect_enums():
    """效果描述符里缺 Mode 等键时，blend_mode / color 取值会炸；统一给默认值。"""
    try:
        import psd_tools.api.effects as FX
        from psd_tools.terminology import Enum, Key
        if getattr(FX._ColorMixin.blend_mode, "_safe_patched", False):
            return

        def blend_mode(self):
            try:
                v = self.value.get(Key.Mode)
                return v.enum if v is not None else Enum.Normal
            except Exception:
                return Enum.Normal

        def color(self):
            try:
                return self.value.get(Key.Color)
            except Exception:
                return None

        blend_mode._safe_patched = True
        color._safe_patched = True
        FX._ColorMixin.blend_mode = property(blend_mode)
        FX._ColorMixin.color = property(color)

        import psd_tools.composite as C
        if not getattr(C.Compositor._apply_stroke_effect, "_safe_patched", False):
            orig = C.Compositor._apply_stroke_effect

            def safe_apply(self, layer, color, shape, alpha):
                try:
                    return orig(self, layer, color, shape, alpha)
                except Exception:
                    return None

            safe_apply._safe_patched = True
            C.Compositor._apply_stroke_effect = safe_apply
    except Exception:
        pass


_patch_effect_enums()


def _patch_stroke_effect():
    """描边效果描述符缺 PaintType 时，psd-tools 会让整份合成失败 —— 兜底成空描边。"""
    try:
        import psd_tools.composite as C
        if getattr(C.draw_stroke_effect, "_safe_patched", False):
            return
        orig = C.draw_stroke_effect

        def safe(viewport, shape, desc, psd):
            try:
                return orig(viewport, shape, desc, psd)
            except Exception:
                h = viewport[3] - viewport[1]
                w = viewport[2] - viewport[0]
                if not isinstance(shape, np.ndarray):
                    shape = np.full((h, w, 1), shape, np.float32)
                return np.ones((h, w, 1), np.float32), shape * 0

        safe._safe_patched = True
        C.draw_stroke_effect = safe
    except Exception:
        pass


def _patch_save():
    """PSDImage.save 在图层更新后会强制合成，效果数据不全时整个保存会失败；
    换成容错合成，保证图层数据仍能写出去。"""
    try:
        if getattr(PSDImage.save, "_safe_patched", False):
            return
        orig = PSDImage.save

        def safe_save(self, fp, mode="wb", **kwargs):
            real = self.composite

            def comp(*args, **kw):
                try:
                    return real(*args, **kw)
                except Exception:
                    return manual_composite(self)

            self.composite = comp
            try:
                return orig(self, fp, mode, **kwargs)
            finally:
                try:
                    del self.composite
                except Exception:
                    pass

        safe_save._safe_patched = True
        PSDImage.save = safe_save
    except Exception:
        pass


def _patch_effect_enums():
    """效果描述符里缺 Mode 等键时，blend_mode / color 取值会炸；统一给默认值。"""
    try:
        import psd_tools.api.effects as FX
        from psd_tools.terminology import Enum, Key
        if getattr(FX._ColorMixin.blend_mode, "_safe_patched", False):
            return

        def blend_mode(self):
            try:
                v = self.value.get(Key.Mode)
                return v.enum if v is not None else Enum.Normal
            except Exception:
                return Enum.Normal

        def color(self):
            try:
                return self.value.get(Key.Color)
            except Exception:
                return None

        blend_mode._safe_patched = True
        color._safe_patched = True
        FX._ColorMixin.blend_mode = property(blend_mode)
        FX._ColorMixin.color = property(color)

        import psd_tools.composite as C
        if not getattr(C.Compositor._apply_stroke_effect, "_safe_patched", False):
            orig = C.Compositor._apply_stroke_effect

            def safe_apply(self, layer, color, shape, alpha):
                try:
                    return orig(self, layer, color, shape, alpha)
                except Exception:
                    return None

            safe_apply._safe_patched = True
            C.Compositor._apply_stroke_effect = safe_apply
    except Exception:
        pass


_patch_stroke_effect()
_patch_effect_enums()
_patch_save()


# ---------- 文档快照（撤销/重做） ----------

def snapshot(psd):
    buf = io.BytesIO()
    psd.save(buf)
    return buf.getvalue()


def restore(blob):
    return PSDImage.open(io.BytesIO(blob))


# ---------- 图层像素读/写 ----------

def layer_pixels(layer):
    """返回 (RGBA 图, left, top)；不可像素化的层返回 (None, 0, 0)。"""
    if layer is None or layer.is_group():
        return None, 0, 0
    im = layer.topil()
    if im is None:
        return None, 0, 0
    return im.convert("RGBA"), int(layer.left), int(layer.top)


def _keep_alpha(lay, img):
    """psd_tools 的 PixelLayer.frompil 会按 psd.pil_mode 转换图像（RGB 文档就转成 RGB），
    alpha 全变 255 —— 清空、擦除、带透明的粘贴都会失效。这里把原图 A 通道写回第 0 通道
    （TRANSPARENCY_MASK），保住真实透明度。"""
    if img.mode != "RGBA" or lay is None:
        return lay
    try:
        a = img.getchannel("A").tobytes()
        ch = lay._channels[0]
        ch.set_data(a, img.width, img.height, 8)
        info = lay._record.channel_info[0]
        info.length = len(ch.data) + 2
        try:
            lay._record.has_transparency = 1
        except Exception:
            pass
    except Exception:
        pass
    return lay


def replace_layer(psd, layer, img, left=0, top=0, name=None):
    """把图层像素换成新图，保持原位置、顺序、不透明度与混合模式，返回新图层。"""
    keep = name or layer.name
    idx = list(psd).index(layer)
    vis = layer.is_visible()
    try:
        op = layer.opacity
    except Exception:
        op = None
    try:
        bm = layer.blend_mode
    except Exception:
        bm = None
    new = PixelLayer.frompil(img.convert("RGBA"), psd, "tmp", top=int(top), left=int(left))
    new.name = keep
    _keep_alpha(new, img.convert("RGBA"))
    psd.remove(layer)
    psd.insert(idx, new)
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


def add_pixel_layer(psd, img, left=0, top=0, name="图层"):
    lay = PixelLayer.frompil(img.convert("RGBA"), psd, "tmp", top=int(top), left=int(left))
    _keep_alpha(lay, img.convert("RGBA"))
    lay.name = name
    psd.append(lay)
    return lay


def next_layer_name(psd, prefix="图层"):
    used = {l.name for l in psd}
    i = 1
    while f"{prefix} {i}" in used:
        i += 1
    return f"{prefix} {i}"


# ---------- 选区 ----------

def sel_mask(size, sel):
    w, h = size
    m = np.zeros((h, w), bool)
    if sel is None:
        m[:] = True
        return m
    x0, y0, x1, y1 = [int(round(v)) for v in sel]
    x0, x1 = sorted((max(x0, 0), min(x1, w)))
    y0, y1 = sorted((max(y0, 0), min(y1, h)))
    if x1 > x0 and y1 > y0:
        m[y0:y1, x0:x1] = True
    return m


def sel_box(sel, size):
    w, h = size
    if sel is None:
        return (0, 0, w, h)
    x0, y0, x1, y1 = [int(round(v)) for v in sel]
    x0, x1 = sorted((max(x0, 0), min(x1, w)))
    y0, y1 = sorted((max(y0, 0), min(y1, h)))
    return (x0, y0, x1, y1)


# ---------- 混合与填充 ----------

def _blend_rgb(base_rgb, src_rgb, mode):
    b = base_rgb.astype(np.float32) / 255.0
    s = src_rgb.astype(np.float32) / 255.0
    if mode == "正片叠底":
        out = b * s
    elif mode == "滤色":
        out = 1.0 - (1.0 - b) * (1.0 - s)
    elif mode == "叠加":
        out = np.where(b <= 0.5, 2 * b * s, 1.0 - 2 * (1.0 - b) * (1.0 - s))
    else:
        out = s
    return (np.clip(out, 0, 1) * 255).astype(np.uint8)


def paint_into_layer(psd, layer, mask, color, opacity=1.0, mode="正常", pattern=None):
    """在图层上按遮罩上色/贴图案；layer 为 None 时新建图层。返回 (图层, 全画布图)。"""
    if layer is not None:
        base, left, top = layer_pixels(layer)
        if base is None:
            layer = None
    if layer is None:
        base = Image.new("RGBA", (psd.width, psd.height), (0, 0, 0, 0))
        left = top = 0

    arr = np.array(base)
    full = np.zeros((psd.height, psd.width, 4), np.uint8)
    full[top:top + arr.shape[0], left:left + arr.shape[1]] = arr

    rgb = np.zeros((psd.height, psd.width, 3), np.uint8)
    if pattern is not None:
        tile = pattern.convert("RGB")
        reps = (int(np.ceil(psd.width / tile.width)) + 1, int(np.ceil(psd.height / tile.height)) + 1)
        tiled = np.array(tile.resize((tile.width * reps[0], tile.height * reps[1]), Image.NEAREST))
        rgb = tiled[:psd.height, :psd.width]
    else:
        rgb[:] = color[:3]

    m = mask.astype(np.float32)
    if opacity < 1.0:
        m = m * float(opacity)
    mixed = _blend_rgb(full[..., :3], rgb, mode)
    a = m[..., None]
    full[..., :3] = (full[..., :3].astype(np.float32) * (1 - a) + mixed.astype(np.float32) * a).astype(np.uint8)
    full[..., 3] = np.maximum(full[..., 3], (255 * m)).astype(np.uint8)

    img_full = Image.fromarray(full, "RGBA")
    if layer is None:
        lay = add_pixel_layer(psd, img_full, 0, 0, next_layer_name(psd, "填充层"))
        return lay, img_full
    crop = img_full.crop((left, top, left + arr.shape[1], top + arr.shape[0]))
    lay = replace_layer(psd, layer, crop, left, top)
    return lay, img_full


def fill_mask(mask, width, position="内部"):
    """选区遮罩 → 描边遮罩（width 像素）。"""
    w = max(int(width), 1)
    m = Image.fromarray((mask * 255).astype(np.uint8))
    r = w * 2 + 1
    g = np.array(m.filter(ImageFilter.MaxFilter(r))) > 127
    s = np.array(m.filter(ImageFilter.MinFilter(r))) > 127
    band = w // 2 + 1
    r2 = band * 2 + 1
    half_grow = np.array(m.filter(ImageFilter.MaxFilter(r2))) > 127
    half_shrink = np.array(m.filter(ImageFilter.MinFilter(r2))) > 127
    if position == "内部":
        return mask & ~s
    if position == "外部":
        return g & ~mask
    return half_grow & ~half_shrink


# ---------- 剪贴板 ----------

class Clipboard:
    def __init__(self):
        self.image = None
        self.label = "空"
        self.origin = (0, 0)

    def put(self, img, label, origin=(0, 0)):
        self.image = img.convert("RGBA") if img else None
        self.label = label
        self.origin = origin

    def clear(self):
        self.image = None
        self.label = "空"

    def info(self):
        if self.image is None:
            return "剪贴板为空"
        return f"{self.label}  {self.image.width}×{self.image.height}"


# ---------- 画笔 / 图章 ----------

def _tip(size, hardness):
    d = max(int(size), 1)
    yy, xx = np.mgrid[0:d, 0:d]
    cx = cy = (d - 1) / 2.0
    r = np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2)
    R = d / 2.0
    inner = max(R * float(hardness), 0.5)
    a = np.zeros((d, d), np.float32)
    a[r <= inner] = 1.0
    edge = (r > inner) & (r <= R)
    if edge.any():
        a[edge] = 1.0 - (r[edge] - inner) / max(R - inner, 1e-6)
    return a


def _stamp_sequence(points, spacing_px):
    if not points:
        return []
    step = max(spacing_px, 1.0)
    out = [points[0]]
    acc = 0.0
    for i in range(1, len(points)):
        x0, y0 = points[i - 1]
        x1, y1 = points[i]
        seg = ((x1 - x0) ** 2 + (y1 - y0) ** 2) ** 0.5
        if seg <= 0:
            continue
        t = (step - acc) / seg
        while t <= 1.0:
            out.append((x0 + (x1 - x0) * t, y0 + (y1 - y0) * t))
            t += step / seg
        acc = (acc + seg) % step
    return out


def tip_from_brush(brush):
    """取笔尖掩膜。有 ABR 位图笔尖就用它（按 ar 保持长宽比），否则程序生成圆。"""
    size = float(brush.get("size", 20))
    src = brush.get("tip")
    if src is None:
        t = _tip(size, float(brush.get("hardness", 0.8)))
        return t, t.shape[1], t.shape[0]
    h = max(int(round(size)), 1)
    ar = float(brush.get("ar", 1.0) or 1.0)
    w = max(int(round(h * ar)), 1)
    im = Image.fromarray((np.clip(src, 0, 1) * 255).astype(np.uint8), "L")
    im = im.resize((w, h), Image.LANCZOS)
    arr = np.asarray(im, np.float32) / 255.0
    return arr, w, h


def stroke_alpha(psd, points, brush, canvas_sel=None):
    """一次落笔的覆盖度（0–1，画布尺寸）。画笔与橡皮共用。"""
    size = float(brush.get("size", 20))
    opacity = float(brush.get("opacity", 1.0))
    flow = float(brush.get("flow", 1.0))
    spacing = float(brush.get("spacing", 25))
    tip, d, dh = tip_from_brush(brush)
    spots = _stamp_sequence([(float(p[0]), float(p[1])) for p in points],
                            max(size * spacing / 100.0, 1.0))
    acc = np.zeros((psd.height, psd.width), np.float32)
    for (x, y) in spots:
        x0 = int(round(x - d / 2.0))
        y0 = int(round(y - dh / 2.0))
        xs0, ys0 = max(x0, 0), max(y0, 0)
        xs1, ys1 = min(x0 + d, psd.width), min(y0 + dh, psd.height)
        if xs1 <= xs0 or ys1 <= ys0:
            continue
        tx0, ty0 = xs0 - x0, ys0 - y0
        piece = tip[ty0:ty0 + (ys1 - ys0), tx0:tx0 + (xs1 - xs0)]
        acc[ys0:ys1, xs0:xs1] = np.maximum(acc[ys0:ys1, xs0:xs1], piece * flow)
    if canvas_sel is not None:
        acc = acc * canvas_sel
    return np.clip(acc * opacity, 0, 1)


def clone_stroke(psd, layer, points, brush, offset, canvas_sel=None):
    """仿制图章：offset=画笔与仿制源之间的固定偏移，笔走到哪样本跟到哪。"""
    size = float(brush.get("size", 20))
    spots = _stamp_sequence([(float(p[0]), float(p[1])) for p in points],
                            max(size * float(brush.get("spacing", 25)) / 100.0, 1.0))
    if not spots:
        return layer
    if layer is not None:
        base, left, top = layer_pixels(layer)
        if base is None:
            base, left, top = Image.new("RGBA", (psd.width, psd.height), (0, 0, 0, 0)), 0, 0
        full = Image.new("RGBA", (psd.width, psd.height), (0, 0, 0, 0))
        full.paste(base, (left, top))
    else:
        base = Image.new("RGBA", (psd.width, psd.height), (0, 0, 0, 0))
        left = top = 0
        full = base.copy()
    acc = stroke_alpha(psd, points, brush, canvas_sel)
    # 样本：按画的这一刻整幅合成，取样点跟着笔走
    sample = manual_composite(psd)
    W, H = psd.width, psd.height
    dx = int(round(float(offset[0])))
    dy = int(round(float(offset[1])))
    arr_s = np.array(sample.convert("RGBA"))
    shifted = np.zeros_like(arr_s)
    if abs(dx) < W and abs(dy) < H:
        xs0, xs1 = max(0, dx), min(W, W + dx)
        ys0, ys1 = max(0, dy), min(H, H + dy)
        if xs1 > xs0 and ys1 > ys0:
            shifted[ys0:ys1, xs0:xs1] = arr_s[ys0 - dy:ys1 - dy, xs0 - dx:xs1 - dx]
    arr = np.array(full).astype(np.float32)
    a = acc[..., None].astype(np.float32)
    arr[..., :3] = arr[..., :3] * (1 - a) + shifted[..., :3].astype(np.float32) * a
    arr[..., 3] = arr[..., 3] * (1 - a[..., 0]) + shifted[..., 3].astype(np.float32) * a[..., 0]
    img = Image.fromarray(arr.astype(np.uint8), "RGBA")
    if layer is None:
        return add_pixel_layer(psd, img, 0, 0, next_layer_name(psd, "画笔层"))
    return replace_layer(psd, layer, img.crop((left, top, left + base.width, top + base.height)), left, top)


def brush_stroke(psd, layer, points, brush, color, pattern=None, canvas_sel=None):
    """在图层上画一笔。brush: dict(size, hardness, opacity, flow, spacing[, tip, ar])。"""
    size = float(brush.get("size", 20))
    tip, d, dh = tip_from_brush(brush)
    spots = _stamp_sequence([(float(p[0]), float(p[1])) for p in points],
                            max(size * float(brush.get("spacing", 25)) / 100.0, 1.0))
    if not spots:
        return layer

    if layer is not None:
        base, left, top = layer_pixels(layer)
        if base is None:
            base, left, top = Image.new("RGBA", (psd.width, psd.height), (0, 0, 0, 0)), 0, 0
        full = Image.new("RGBA", (psd.width, psd.height), (0, 0, 0, 0))
        full.paste(base, (left, top))
    else:
        base = Image.new("RGBA", (psd.width, psd.height), (0, 0, 0, 0))
        left = top = 0
        full = base.copy()

    acc = stroke_alpha(psd, points, brush, canvas_sel)

    if pattern is not None:
        tile = pattern.convert("RGB")
        reps = (int(np.ceil(psd.width / tile.width)) + 1, int(np.ceil(psd.height / tile.height)) + 1)
        big = np.array(tile.resize((tile.width * reps[0], tile.height * reps[1]), Image.NEAREST))
        rgb = big[:psd.height, :psd.width]
    else:
        rgb = np.zeros((psd.height, psd.width, 3), np.uint8)
        rgb[:] = color[:3]

    arr = np.array(full).astype(np.float32)
    a = acc[..., None]
    arr[..., :3] = arr[..., :3] * (1 - a) + rgb.astype(np.float32) * a
    arr[..., 3] = np.maximum(arr[..., 3], 255 * acc)
    img = Image.fromarray(arr.astype(np.uint8), "RGBA")
    if layer is None:
        return add_pixel_layer(psd, img, 0, 0, next_layer_name(psd, "画笔层"))
    return replace_layer(psd, layer, img.crop((left, top, left + base.width, top + base.height)), left, top)


# ---------- 变换 ----------

RESAMPLE = Image.LANCZOS          # 首选项 ▸ 常规 ▸ 图像插值（psdconfig_ui.apply_live 会改）
ROT_RESAMPLE = Image.BICUBIC


def transform_pixels(psd, layer, scale=None, angle=None, flip_h=False, flip_v=False):
    base, left, top = layer_pixels(layer)
    if base is None:
        raise ValueError("当前图层没有像素，无法变换")
    im = base
    if flip_h:
        im = im.transpose(Image.FLIP_LEFT_RIGHT)
    if flip_v:
        im = im.transpose(Image.FLIP_TOP_BOTTOM)
    if scale and scale != 1.0:
        im = im.resize((max(int(im.width * scale), 1), max(int(im.height * scale), 1)), RESAMPLE)
    if angle:
        im = im.rotate(-float(angle), expand=True, resample=ROT_RESAMPLE)
    dw = (im.width - base.width) // 2
    dh = (im.height - base.height) // 2
    new_left = left - dw if im.width > base.width else left + dw
    new_top = top - dh if im.height > base.height else top + dh
    new_left = max(min(new_left, max(psd.width - im.width, 0)), 0)
    new_top = max(min(new_top, max(psd.height - im.height, 0)), 0)
    return replace_layer(psd, layer, im, new_left, new_top)


# ---------- 图案 ----------

def pattern_from_image(img, max_tile=1024):
    im = img.convert("RGB")
    if max(im.size) > max_tile:
        im.thumbnail((max_tile, max_tile), Image.LANCZOS)
    return im


def crop_region(src_img, box):
    return src_img.crop(tuple(int(v) for v in box))


# ---------- 橡皮擦 / 移动 / 选区形状 ----------

def erase_stroke(psd, layer, points, brush, canvas_sel=None):
    """橡皮擦：按笔迹覆盖度把图层 alpha 乘下去（擦成透明）。"""
    base, left, top = layer_pixels(layer)
    if base is None:
        return layer
    acc = stroke_alpha(psd, points, brush, canvas_sel)
    arr = np.array(base).astype(np.float32)
    arr[..., 3] *= (1.0 - acc[top:top + base.height, left:left + base.width])
    img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGBA")
    return replace_layer(psd, layer, img, left, top)


def move_layer_pixels(psd, layer, dx, dy):
    """移动工具：整层像素平移，画布范围外裁掉。"""
    base, left, top = layer_pixels(layer)
    if base is None:
        return layer
    new_left, new_top = int(round(left + dx)), int(round(top + dy))
    return replace_layer(psd, layer, base, new_left, new_top)


def ellipse_mask(size, box):
    w, h = size
    x0, y0, x1, y1 = box
    yy, xx = np.mgrid[0:h, 0:w]
    cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
    rx, ry = max((x1 - x0) / 2.0, 1e-6), max((y1 - y0) / 2.0, 1e-6)
    return (((xx + 0.5 - cx) / rx) ** 2 + ((yy + 0.5 - cy) / ry) ** 2) <= 1.0


def poly_mask(size, pts):
    """套索：把点列闭合成多边形，用 PIL 填充出掩膜。"""
    from PIL import ImageDraw as ID
    w, h = size
    im = Image.new("1", (w, h), 0)
    if len(pts) >= 3:
        ID.Draw(im).polygon([(float(x), float(y)) for x, y in pts], fill=1)
    return np.array(im, bool)


def crop_document(psd, box):
    """裁剪整个文档到 box（文档坐标）。图层跟着平移，边外像素裁掉。"""
    x0, y0, x1, y1 = [int(round(v)) for v in box]
    w, h = max(int(x1 - x0), 1), max(int(y1 - y0), 1)
    for layer in list(psd):
        base, left, top = layer_pixels(layer)
        if base is None:
            continue
        img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        img.paste(base, (int(left - x0), int(top - y0)))   # 负坐标时 PIL 自动裁边
        replace_layer(psd, layer, img, 0, 0)
    psd._record.header.width = int(w)          # 改画布尺寸（和图像大小同一条路）
    psd._record.header.height = int(h)
    return psd
