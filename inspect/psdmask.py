#!/usr/bin/env python3
"""psdmask —— 图层蒙版数据层（位图蒙版 / 矢量蒙版 / 剪贴蒙版）

设计要点：
  · 蒙版的像素 **永远按文档尺寸存**（PS 就是这么做的：蒙版跟着画布，不跟着图层走）；
    图层移动时蒙版不动，正是会话里说的「取消链接」语义的默认表现。
  · 三类蒙版共用同一个记录对象，靠 kind 区分：
      图层蒙版 → arr 为 8 位灰度（255 显示 / 0 隐藏）
      矢量蒙版 → arr 由钢笔路径栅格化而来，标记 kind 以便面板画矢量图标
      剪贴蒙版 → 没有自己的 arr，合成时用下方图层的 alpha 当形状
  · 密度 / 羽化在合成时实时算，不改原始 arr；结果按 (版本号, 密度, 羽化) 缓存。
"""
import base64
import io

import numpy as np
from PIL import Image, ImageFilter

import psdlayers as L

KIND_BITMAP = "图层蒙版"
KIND_VECTOR = "矢量蒙版"
KIND_CLIP = "剪贴蒙版"
KINDS = (KIND_BITMAP, KIND_VECTOR, KIND_CLIP)


class Mask(object):
    """一层一个蒙版。arr=None 表示没有像素（剪贴蒙版就是这种）。"""

    __slots__ = ("kind", "arr", "enabled", "linked", "density", "feather",
                 "source", "ver", "_cache")

    def __init__(self, kind=KIND_BITMAP, arr=None, enabled=True, linked=True,
                 density=100, feather=0, source=""):
        self.kind = kind
        self.arr = arr
        self.enabled = bool(enabled)
        self.linked = bool(linked)
        self.density = int(density)
        self.feather = int(feather)
        self.source = source
        self.ver = 0
        self._cache = (None, None)

    # ---- 派生数据 ----
    def touch(self):
        self.ver += 1

    def alpha(self, psd):
        """0–1 的 float32（文档尺寸）；剪贴蒙版返回 None。"""
        if self.arr is None:
            return None
        key = (self.ver, self.feather, self.density)
        if self._cache[0] == key:
            return self._cache[1]
        a = self.arr.astype(np.float32) / 255.0
        if self.feather > 0:
            im = Image.fromarray((a * 255).astype(np.uint8), "L")
            im = im.filter(ImageFilter.GaussianBlur(radius=max(self.feather / 2.0, 0.5)))
            a = np.asarray(im, np.float32) / 255.0
        if self.density < 100:
            a = 1.0 - (1.0 - a) * (self.density / 100.0)
        self._cache = (key, a)
        return a

    def thumb(self, w=28, h=28):
        if self.kind == KIND_CLIP:
            return None
        if self.arr is None:
            return None
        im = Image.fromarray(self.arr, "L").resize((max(w, 1), max(h, 1)), Image.BILINEAR)
        if not self.enabled:                      # PS：停用的蒙版画一道红叉
            im = _fork(im.convert("RGB")).convert("L")
        return im

    def label(self):
        if self.kind == KIND_CLIP:
            return "剪贴蒙版"
        txt = self.kind
        if self.source:
            txt += "·" + self.source
        if self.feather:
            txt += " 羽化%d" % self.feather
        if self.density != 100:
            txt += " 密度%d%%" % self.density
        if not self.enabled:
            txt += "（停用）"
        return txt

    def copy(self):
        m = Mask(self.kind, None if self.arr is None else self.arr.copy(),
                 self.enabled, self.linked, self.density, self.feather, self.source)
        m.ver = self.ver
        return m


def _fork(im):
    """给停用的蒙版缩略图打红叉。"""
    from PIL import ImageDraw
    d = ImageDraw.Draw(im)
    d.line((0, 0, im.width - 1, im.height - 1), fill=(220, 60, 60), width=2)
    d.line((0, im.height - 1, im.width - 1, 0), fill=(220, 60, 60), width=2)
    return im


# ---------------------------------------------------------------- 存取

def ensure(tab):
    if getattr(tab, "masks", None) is None:
        tab.masks = {}
    return tab.masks


def path_of(tab, layer):
    try:
        return L.layer_paths(tab.psd).get(id(layer))
    except Exception:
        return None


def of_layer(tab, layer):
    p = path_of(tab, layer)
    return ensure(tab).get(p) if p is not None else None


def by_path(tab, path):
    return ensure(tab).get(path)


def put(tab, layer, mask):
    p = path_of(tab, layer)
    if p is None:
        return None
    ensure(tab)[p] = mask
    return p


def drop(tab, layer):
    p = path_of(tab, layer)
    if p is not None:
        ensure(tab).pop(p, None)
    return p


def of(tab, path):
    """合成时按路径取一份可用的蒙版（停用的当没有）。"""
    m = ensure(tab).get(path) if path is not None else None
    if m is None or not m.enabled:
        return None
    return m


# ---------------------------------------------------------------- 造蒙版

def _doc(psd):
    return int(psd.height), int(psd.width)


def filled(psd, value=255):
    return np.full(_doc(psd), value, np.uint8)


def blank(psd, value=0):
    return np.zeros(_doc(psd), np.uint8) + np.uint8(value)


def from_selection(tab, invert=False):
    """当前选区 → 蒙版；没有选区返回 None。"""
    w, h = tab.psd.size
    arr = np.zeros((h, w), np.uint8)
    selarr = getattr(tab, "selarr", None)
    if selarr is not None:
        arr = np.where(np.asarray(selarr, bool), 255, 0).astype(np.uint8)
        if invert:
            arr = 255 - arr
    else:
        box = getattr(tab, "sel", None)
        if not box:
            return None
        x0, y0, x1, y1 = [int(round(v)) for v in box]
        x0, x1 = max(min(x0, x1), 0), min(max(x0, x1), w)
        y0, y1 = max(min(y0, y1), 0), min(max(y0, y1), h)
        if x1 <= x0 or y1 <= y0:
            return None
        arr[y0:y1, x0:x1] = 255
        if invert:
            arr = 255 - arr
    return arr


def from_layer_alpha(psd, layer):
    """按图层自身透明度生成蒙版（PS 的「从图层不透明度」）。"""
    h, w = _doc(psd)
    arr = np.zeros((h, w), np.uint8)
    try:
        import psdedit as E
        img, left, top = E.layer_pixels(layer)
        if img is None:
            return None
        a = np.asarray(img.convert("RGBA"), np.uint8)[..., 3]
        lh, lw = a.shape
        xs0, ys0 = max(left, 0), max(top, 0)
        xs1, ys1 = min(left + lw, w), min(top + lh, h)
        if xs1 <= xs0 or ys1 <= ys0:
            return None
        arr[ys0:ys1, xs0:xs1] = a[ys0 - top:ys1 - top, xs0 - left:xs1 - left]
    except Exception:
        return None
    return arr


def from_path(tab):
    """当前选中的钢笔/自由钢笔路径 → 栅格化成矢量蒙版像素。"""
    try:
        import psdtoolkit as TK
        paths = TK._paths(tab)
        idx = getattr(tab, "_path_sel", None)
        if idx is None:
            idx = TK._st(tab).get("pen_cur")
        if paths is None or idx is None or not (0 <= idx < len(paths)):
            return None
        path = paths[idx]
        anchors = path.get("anchors") or []
        if len(anchors) < 3:
            return None
        pts = TK._flat_path(anchors, bool(path.get("closed")), n=24)
        m = TK._path_mask(tab, pts, bool(path.get("closed")))
        return np.where(np.asarray(m, bool), 255, 0).astype(np.uint8)
    except Exception:
        return None


def invert(arr):
    return (255 - arr).astype(np.uint8)


# ---------------------------------------------------------------- 涂抹

def paint(tab, mask, points, brush, value, canvas_sel=None):
    """在蒙版上落一笔：value=255 显示 / 0 隐藏（中间值即灰）。"""
    import psdedit as E
    if mask.arr is None:
        mask.arr = filled(tab.psd, 255)
    acc = E.stroke_alpha(tab.psd, points, brush, canvas_sel)
    if acc is None:
        return mask
    a = acc.astype(np.float32)
    cur = mask.arr.astype(np.float32)
    out = cur * (1.0 - a) + float(value) * a
    mask.arr = np.clip(out, 0, 255).astype(np.uint8)
    mask.touch()
    return mask


# ---------------------------------------------------------------- 持久化

def dump(path, masks):
    if not path:
        return None
    out = []
    for pth, m in (masks or {}).items():
        if not isinstance(pth, tuple):
            continue
        rec = {"path": [int(v) for v in pth], "kind": m.kind, "enabled": bool(m.enabled),
               "linked": bool(m.linked), "density": int(m.density),
               "feather": int(m.feather), "source": m.source}
        if m.arr is not None:
            buf = io.BytesIO()
            Image.fromarray(m.arr, "L").save(buf, "PNG", optimize=True)
            rec["png"] = base64.b64encode(buf.getvalue()).decode("ascii")
        out.append(rec)
    import json
    p = _side(path)
    with open(p, "w", encoding="utf-8") as f:
        json.dump({"version": 1, "masks": out}, f)
    return p


def load(path):
    import json
    p = _side(path)
    if not path or not __import__("os").path.exists(p):
        return {}
    try:
        with open(p, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        return {}
    out = {}
    for rec in data.get("masks", []):
        arr = None
        if rec.get("png"):
            try:
                arr = np.asarray(Image.open(io.BytesIO(base64.b64decode(rec["png"]))).convert("L"),
                                 np.uint8)
            except Exception:
                arr = None
        m = Mask(rec.get("kind", KIND_BITMAP), arr, rec.get("enabled", True),
                 rec.get("linked", True), rec.get("density", 100),
                 rec.get("feather", 0), rec.get("source", ""))
        out[tuple(int(v) for v in rec["path"])] = m
    return out


def snap(tab):
    """历史记录用：把当前所有蒙版压成一串（zlib 后很小，纯色蒙版几 KB）。"""
    import zlib
    out = {}
    for pth, m in ensure(tab).items():
        raw = None
        shape = None
        if m.arr is not None:
            shape = tuple(int(v) for v in m.arr.shape)
            raw = zlib.compress(np.ascontiguousarray(m.arr).tobytes(), 1)
        out[pth] = (m.kind, bool(m.enabled), bool(m.linked), int(m.density),
                    int(m.feather), m.source, shape, raw)
    return out


def restore(tab, snapd):
    """撤销/重做时把蒙版整份换回去。"""
    import zlib
    masks = {}
    for pth, rec in (snapd or {}).items():
        kind, en, link, dens, fth, src, shape, raw = rec
        arr = None
        if raw and shape:
            arr = np.frombuffer(zlib.decompress(raw), np.uint8).reshape(shape).copy()
        masks[pth] = Mask(kind, arr, en, link, dens, fth, src)
    tab.masks = masks
    tab._pix_gen = getattr(tab, "_pix_gen", 0) + 1
    if getattr(tab, "mask_edit", None) is not None and tab.mask_edit not in masks:
        tab.mask_edit = None
    return masks


def _side(path):
    import os
    return os.path.splitext(path)[0] + ".psdmask.json"
