#!/usr/bin/env python3
"""psdgradient —— PS 渐变内核：色标 / 不透明度标 / 中点 / 平滑度 / 五种类型 / 预设库。

这里只做「数据 + 像素」，不碰 Tk；编辑器界面在 psdgradient_ui.py。
跟 PS 的对应关系：
    色标 colors      每个色标 = (位置 0~1, RGB)
    不透明度标 alphas 每个 = (位置 0~1, 0~255)
    中点 c_mid/a_mid 每个间隙一个 0.5 默认，就是 PS 色标之间那颗小菱形
    平滑度 smoothness 0~100，越大过渡越「软」（中间用 smoothstep 拉一把）
"""
import copy
import math

import numpy as np
from PIL import Image

import psdedit as E

TYPES = ("线性", "径向", "角度", "对称", "菱形")


class Gradient:
    """一条渐变。位置全部归一化到 0~1，RGB 是 0~255。"""

    def __init__(self, name="自定渐变", colors=None, alphas=None,
                 c_mid=None, a_mid=None, smoothness=100, dither=False,
                 reverse=False, transparency=True, noise=False, roughness=50, model="RGB"):
        self.name = name
        self.colors = list(colors or [(0.0, (0, 0, 0)), (1.0, (255, 255, 255))])
        self.alphas = list(alphas or [(0.0, 255), (1.0, 255)])
        self.c_mid = list(c_mid or [0.5] * max(len(self.colors) - 1, 0))
        self.a_mid = list(a_mid or [0.5] * max(len(self.alphas) - 1, 0))
        self.smoothness = smoothness
        self.dither = dither
        self.reverse = reverse
        self.transparency = transparency
        self.noise = noise              # 杂色渐变（技术预览）
        self.roughness = roughness      # 粗糙度 0~100
        self.model = model              # RGB / HSB
        self.seed = 20261208            # 同一 seed 渲染结果固定，便于复现
        self.fg_bg = False              # 预设「前景色到背景色」这种动态渐变

    # -- 基本维护
    def copy(self):
        return copy.deepcopy(self)

    def clamp(self):
        """位置夹回 0~1、按位置排序；首尾两个固定死在 0 和 1（PS 也是这样）。"""
        self.colors = [(min(max(float(p), 0.0), 1.0), tuple(int(v) for v in c[:3]))
                       for p, c in self.colors]
        self.alphas = [(min(max(float(p), 0.0), 1.0), int(a)) for p, a in self.alphas]
        self.colors.sort(key=lambda s: s[0])
        self.alphas.sort(key=lambda s: s[0])
        if self.colors:
            self.colors[0] = (0.0, self.colors[0][1])
            self.colors[-1] = (1.0, self.colors[-1][1])
        if self.alphas:
            self.alphas[0] = (0.0, self.alphas[0][1])
            self.alphas[-1] = (1.0, self.alphas[-1][1])
        if len(self.c_mid) != len(self.colors) - 1:
            self.c_mid = [0.5] * max(len(self.colors) - 1, 0)
        if len(self.a_mid) != len(self.alphas) - 1:
            self.a_mid = [0.5] * max(len(self.alphas) - 1, 0)
        self.c_mid = [min(max(float(m), 0.02), 0.98) for m in self.c_mid]
        self.a_mid = [min(max(float(m), 0.02), 0.98) for m in self.a_mid]
        return self

    # -- 插值
    def _ease(self, u):
        """平滑度：100 = 全 smoothstep，0 = 纯线性。"""
        s = min(max(self.smoothness, 0), 100) / 100.0
        sm = u * u * (3.0 - 2.0 * u)
        return u * (1.0 - s) + sm * s

    def _seg_u(self, u, mid):
        """中点那一刀：u=mid 处切到 50%，跟 PS 的菱形一模一样。"""
        u = np.clip(u, 0.0, 1.0)
        m = min(max(mid, 0.02), 0.98)
        out = np.where(u <= m,
                       0.5 * u / m,
                       0.5 + 0.5 * (u - m) / (1.0 - m))
        return out

    def sample(self, t):
        """单个 t（0~1）→ (r,g,b,a)，给取色/画缩略图用。"""
        lut = self.lut(256)
        i = int(min(max(t, 0.0), 1.0) * 255)
        return tuple(int(v) for v in lut[i])

    def lut(self, n=1024):
        """0~1 上均匀取 n 点，返回 (n,4) uint8，后面所有渲染都查这张表。"""
        t = np.linspace(0.0, 1.0, n, dtype=np.float32)
        if self.reverse:
            t = 1.0 - t
        if self.noise:
            rgb = self._noise_rgb(t, n)
        else:
            rgb = self._channel(self.colors, self.c_mid, t)
        a = self._channel_a(self.alphas, self.a_mid, t)
        if not self.transparency:
            a[:] = 255.0
        if self.dither:                        # 仿色：抖动一下，防大面积色带
            q = 4
            bayer = np.array([[0, 8, 2, 10], [12, 4, 14, 6],
                              [3, 11, 1, 9], [15, 7, 13, 5]], np.float32) / 16.0
            tile = np.tile(bayer, (int(np.ceil(n / q)), int(np.ceil(n / q))))[:n]
            rgb = rgb + (tile[:, None] - 0.5) * 1.6
        out = np.zeros((n, 4), np.uint8)
        out[:, :3] = np.clip(rgb, 0, 255)
        out[:, 3] = np.clip(a, 0, 255)
        return out

    def _channel(self, stops, mids, t):
        cols = np.zeros((len(t), 3), np.float32)
        if not stops:
            return cols
        cols[:] = stops[0][1]
        for i in range(len(stops) - 1):
            p0, c0 = stops[i]
            p1, c1 = stops[i + 1]
            if p1 <= p0:
                continue
            sel = (t >= p0) & (t <= p1)
            if not sel.any():
                continue
            u = (t[sel] - p0) / (p1 - p0)
            u = self._ease(self._seg_u(u, mids[i] if i < len(mids) else 0.5))
            a0 = np.array(c0, np.float32)
            a1 = np.array(c1, np.float32)
            cols[sel] = a0 + (a1 - a0) * u[:, None]
        last = stops[-1]
        if last[0] <= 1.0:
            cols[t >= last[0]] = last[1]
        return cols

    def _channel_a(self, stops, mids, t):
        a = np.zeros(len(t), np.float32)
        if not stops:
            a[:] = 255.0
            return a
        a[:] = stops[0][1]
        for i in range(len(stops) - 1):
            p0, c0 = stops[i]
            p1, c1 = stops[i + 1]
            if p1 <= p0:
                continue
            sel = (t >= p0) & (t <= p1)
            if not sel.any():
                continue
            u = (t[sel] - p0) / (p1 - p0)
            u = self._ease(self._seg_u(u, mids[i] if i < len(mids) else 0.5))
            a[sel] = c0 + (c1 - c0) * u
        if stops[-1][0] <= 1.0:
            a[t >= stops[-1][0]] = stops[-1][1]
        return a

    # -- 存盘格式（预设库就用它）
    def _noise_rgb(self, t, n):
        """杂色：控制点越少越粗糙；RGB 模型三通道各自随机，HSB 模型在色相上随机。"""
        import colorsys
        k = max(2, int(2 + (100 - float(self.roughness)) / 6.0))
        rnd = np.random.default_rng(self.seed)
        xs = np.linspace(0.0, 1.0, k)
        if str(self.model).upper().startswith("H"):
            hsv = np.stack([rnd.random(k),
                            0.55 + rnd.random(k) * 0.45,
                            0.55 + rnd.random(k) * 0.45], axis=1)
            cols = np.array([colorsys.hsv_to_rgb(*row) for row in hsv], np.float32) * 255.0
        else:
            cols = rnd.random((k, 3)).astype(np.float32) * 255.0
        # 最近控制点取样 → 硬边色带，跟 PS 的杂色渐变一致（不是平滑过渡）
        idx = np.clip(np.searchsorted(xs, np.asarray(t, np.float32), side="right") - 1, 0, k - 1)
        return cols[idx].astype(np.float32)

    @property
    def rough_label(self):
        return "RGB" if str(self.model).upper().startswith("R") else "HSB"

    def to_dict(self):
        return {"name": self.name, "colors": self.colors, "alphas": self.alphas,
                "c_mid": self.c_mid, "a_mid": self.a_mid,
                "smoothness": self.smoothness, "dither": self.dither,
                "reverse": self.reverse, "transparency": self.transparency,
                "fg_bg": self.fg_bg, "noise": self.noise,
                "roughness": self.roughness, "model": self.model, "seed": self.seed}

    @classmethod
    def from_dict(cls, d):
        g = cls(name=d.get("name", "自定渐变"), colors=d.get("colors"),
                alphas=d.get("alphas"), c_mid=d.get("c_mid"), a_mid=d.get("a_mid"),
                smoothness=d.get("smoothness", 100), dither=d.get("dither", False),
                reverse=d.get("reverse", False),
                transparency=d.get("transparency", True),
                noise=bool(d.get("noise", False)),
                roughness=int(d.get("roughness", 50)),
                model=d.get("model", "RGB"))
        g.fg_bg = bool(d.get("fg_bg", False))
        g.seed = int(d.get("seed", 20261208))
        return g.clamp()

    def strip(self, w=180, h=24, checker=True, bg=(255, 255, 255)):
        """小缩略条（预设列表用）。透明处露出棋盘格。"""
        lut = self.lut(max(int(w), 2))
        row = np.repeat(lut[:w][None, :, :], h, axis=0)
        img = Image.fromarray(row, "RGBA")
        if checker:
            back = _checker(w, h)
            img = Image.alpha_composite(back, img)
        elif bg is not None:
            flat = Image.new("RGBA", (w, h), tuple(bg) + (255,))
            img = Image.alpha_composite(flat, img)
        return img.convert("RGB")


def _checker(w, h, size=8):
    a = np.zeros((h, w, 4), np.uint8)
    yy, xx = np.mgrid[0:h, 0:w]
    on = ((xx // size + yy // size) % 2).astype(bool)
    a[..., :3] = np.where(on[..., None], 204, 255).astype(np.uint8)
    a[..., 3] = 255
    return Image.fromarray(a, "RGBA")


# ---------- 五种类型的 t 图 ----------

def tmap(w, h, p0, p1, kind="线性", offset=(0, 0)):
    """算出画布每一点的渐变参数 t（可能超出 0~1，角度渐变是周期的）。"""
    ox, oy = offset
    x0, y0 = p0[0] - ox, p0[1] - oy
    x1, y1 = p1[0] - ox, p1[1] - oy
    dx, dy = x1 - x0, y1 - y0
    L2 = dx * dx + dy * dy
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    if L2 < 1e-6:                              # 点一下没拖：当竖直拉
        dx, dy = 0.0, -float(h)
        L2 = dy * dy
    px, py = xx - x0, yy - y0
    if kind == "径向":
        t = np.sqrt(px * px + py * py) / math.sqrt(L2)
    elif kind == "对称":
        t = np.abs(px * dx + py * dy) / L2
    elif kind == "菱形":
        t = (np.abs(px * dx + py * dy) + np.abs(px * -dy + py * dx)) / L2
    elif kind == "角度":
        base = math.atan2(dy, dx)
        ang = np.arctan2(py, px) - base
        t = (ang % (2 * math.pi)) / (2 * math.pi)
    else:                                      # 线性
        t = (px * dx + py * dy) / L2
    if kind != "角度":
        t = np.clip(t, 0.0, 1.0)
    return t


def render(w, h, p0, p1, grad, kind="线性", offset=(0, 0), n=1024):
    """按拖拽起止点渲染一张 w×h 的 RGBA 渐变图。"""
    t = tmap(w, h, p0, p1, kind, offset)
    lut = grad.lut(n)
    idx = np.clip((t * (n - 1)).astype(np.int32), 0, n - 1)
    return Image.fromarray(lut[idx], "RGBA")


# ---------- 落到图层 ----------

def fill_layer(psd, layer, mask, img, opacity=1.0, mode="正常"):
    """把整画布渐变图按 mask 混进图层；layer=None 就直接新建一个渐变层。"""
    arr_img = np.array(img.convert("RGBA"))
    if layer is None:
        full = arr_img.copy()
        m = (mask.astype(np.float32) * float(opacity))[..., None]
        full[..., :3] = np.clip(arr_img[..., :3].astype(np.float32), 0, 255)
        full[..., 3] = (arr_img[..., 3].astype(np.float32) * m[..., 0]).astype(np.uint8)
        lay = E.add_pixel_layer(psd, Image.fromarray(full, "RGBA"), 0, 0,
                                E.next_layer_name(psd, "渐变填充"))
        return lay, Image.fromarray(full, "RGBA")

    base, left, top = E.layer_pixels(layer)
    if base is None:
        return fill_layer(psd, None, mask, img, opacity, mode)
    barr = np.array(base.convert("RGBA"))
    full = np.zeros((psd.height, psd.width, 4), np.uint8)
    full[top:top + barr.shape[0], left:left + barr.shape[1]] = barr

    src = arr_img[:psd.height, :psd.width]
    m = mask.astype(np.float32)
    if opacity < 1.0:
        m = m * float(opacity)
    m = m * (src[..., 3].astype(np.float32) / 255.0)      # 不透明度标也参与
    mixed = E._blend_rgb(full[..., :3], src[..., :3], mode)
    a = m[..., None]
    full[..., :3] = (full[..., :3].astype(np.float32) * (1 - a)
                     + mixed.astype(np.float32) * a).astype(np.uint8)
    full[..., 3] = np.maximum(full[..., 3],
                              (255 * np.minimum(m * 1.0, 1.0))).astype(np.uint8)

    img_full = Image.fromarray(full, "RGBA")
    crop = img_full.crop((left, top, left + barr.shape[1], top + barr.shape[0]))
    lay = E.replace_layer(psd, layer, crop, left, top)
    return lay, img_full


# ---------- 预设库 ----------

def _g(name, stops, alphas=None, mids=None, amids=None, smooth=100, fgbg=False):
    g = Gradient(name=name, colors=stops, alphas=alphas,
                 c_mid=mids, a_mid=amids, smoothness=smooth)
    g.fg_bg = fgbg
    return g.clamp()


def presets(fg=(0, 0, 0), bg=(255, 255, 255)):
    """PS 那套经典渐变，外加几条常用的；前景/背景色两条跟着当前色走。"""
    out = []
    g = _g("前景色到背景色", [(0.0, fg), (1.0, bg)])
    g.fg_bg = True
    out.append(g)
    a = _g("前景色到透明", [(0.0, fg), (1.0, fg)],
           alphas=[(0.0, 255), (1.0, 0)])
    a.fg_bg = True
    out.append(a)
    out += [
        _g("黑,白", [(0.0, (0, 0, 0)), (1.0, (255, 255, 255))]),
        _g("红,绿", [(0.0, (255, 0, 0)), (1.0, (0, 255, 0))]),
        _g("紫,橙", [(0.0, (128, 0, 255)), (1.0, (255, 128, 0))]),
        _g("黄,紫,橙,蓝", [(0.0, (255, 255, 0)), (0.33, (128, 0, 255)),
                         (0.66, (255, 128, 0)), (1.0, (0, 0, 255))]),
        _g("蓝,红,黄", [(0.0, (0, 0, 255)), (0.5, (255, 0, 0)),
                       (1.0, (255, 255, 0))]),
        _g("光谱", [(0.0, (255, 0, 0)), (0.17, (255, 255, 0)),
                   (0.33, (0, 255, 0)), (0.5, (0, 255, 255)),
                   (0.67, (0, 0, 255)), (0.83, (255, 0, 255)),
                   (1.0, (255, 0, 0))]),
        _g("透明彩虹", [(0.0, (255, 0, 0)), (0.25, (255, 255, 0)),
                      (0.5, (0, 255, 0)), (0.75, (0, 255, 255)),
                      (1.0, (255, 0, 255))],
           alphas=[(0.0, 0), (0.5, 255), (1.0, 0)],
           amids=[0.5, 0.5]),
        _g("铜色", [(0.0, (80, 31, 0)), (0.22, (157, 76, 31)),
                   (0.5, (240, 200, 160)), (0.78, (157, 76, 31)),
                   (1.0, (80, 31, 0))]),
        _g("铬黄", [(0.0, (30, 30, 90)), (0.25, (200, 220, 255)),
                   (0.5, (60, 60, 140)), (0.75, (220, 230, 255)),
                   (1.0, (30, 30, 90))]),
        _g("紫红", [(0.0, (255, 210, 0)), (0.4, (255, 0, 128)),
                   (1.0, (60, 0, 100))]),
        _g("深浅条", [(0.0, (0, 0, 0)), (0.25, (255, 255, 255)),
                     (0.5, (0, 0, 0)), (0.75, (255, 255, 255)),
                     (1.0, (0, 0, 0))]),
    ]
    return out
