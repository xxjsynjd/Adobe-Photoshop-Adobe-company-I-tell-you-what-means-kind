"""颜色模式转换：自己按深度写通道平面，绕开 psd-tools 只能 8bit/RGB 的 frompil。

psd-tools 1.10.9 的坑（都在平板上验证过）：
  · PixelLayer.frompil 走 RLE/numpy 打包，CMYK 报 `Cannot handle this data type: (1,1,5)`；
  · PSDImage.save 会先 composite(force=True)，而 composite 不支持 CMYK/Lab 混合空间
    （`Unsupported blending color space: 9`），所以带这几种模式的文档存不了；
  · frompil 把位图 '1' 直接转成 'L'，通道深度跟文档头对不上，重开报
    `Expected 64 bytes but decoded 0 bytes`。

做法：不碰 frompil，也不让 save 去调 composite——
  1. 自己拼 FileHeader（色模式 / 通道数 / 深度）；
  2. 每个通道用 ChannelData(Compression.RAW).set_data(原始字节, w, h, depth)，
     16 位按大端 u2、32 位按大端 f4、位图按每行 ceil(w/8) 字节打包；
  3. 合并图（image_data）也自己写，然后把 _updated_layers 置 False，
     save 就不会再调它自己的 composite。
"""
import numpy as np
from PIL import Image

from psd_tools import PSDImage
from psd_tools.constants import ColorMode, Compression, ChannelID
from psd_tools.psd import PSD, ImageResources, ColorModeData
from psd_tools.psd.header import FileHeader
from psd_tools.psd.image_data import ImageData
from psd_tools.psd.layer_and_mask import (
    LayerRecord, ChannelInfo, ChannelData, ChannelDataList,
)
from psd_tools.api.layers import PixelLayer

import psdimage as PI

ASCII_NAME = "Background"

# 中文模式名 -> (ColorMode, 文档通道数, 允许的深度)
MODES = {
    "位图": (ColorMode.BITMAP, 1, (1,)),
    "灰度": (ColorMode.GRAYSCALE, 1, (8, 16, 32)),
    "双色调": (ColorMode.DUOTONE, 1, (8, 16)),
    "索引颜色": (ColorMode.INDEXED, 1, (8,)),
    "RGB 颜色": (ColorMode.RGB, 3, (8, 16, 32)),
    "CMYK 颜色": (ColorMode.CMYK, 4, (8, 16)),
    "Lab 颜色": (ColorMode.LAB, 3, (8, 16)),
    "多通道": (ColorMode.MULTICHANNEL, 3, (8, 16, 32)),
}

# ---------------------------------------------------------------- 颜色换算

_M_RGB2XYZ = np.array([
    [0.4124564, 0.3575761, 0.1804375],
    [0.2126729, 0.7151522, 0.0721750],
    [0.0193339, 0.1191920, 0.9503041],
])
_M_D65_D50 = np.array([
    [1.0478112, 0.0228866, -0.0501270],
    [0.0295424, 0.9904844, -0.0170491],
    [-0.0092345, 0.0150436, 0.7521316],
])
_M_D50_D65 = np.linalg.inv(_M_D65_D50)
_M_XYZ2RGB = np.linalg.inv(_M_RGB2XYZ)
_WHITE_D50 = np.array([0.96422, 1.0, 0.82521])


def rgb_to_cmyk(rgb):
    """RGB(0..1) -> CMYK(0..1)，无 ICC 的朴素换算（跟 PS 的普通转换结果同量级）。"""
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    k = 1.0 - np.max(rgb, axis=-1)
    d = np.clip(1.0 - k, 1e-6, 1.0)
    c = (1.0 - r - k) / d
    m = (1.0 - g - k) / d
    y = (1.0 - b - k) / d
    return np.clip(np.stack([c, m, y, k], -1), 0.0, 1.0)


def cmyk_to_rgb(cmyk):
    c, m, y, k = [cmyk[..., i] for i in range(4)]
    return np.clip(np.stack([(1 - c) * (1 - k), (1 - m) * (1 - k), (1 - y) * (1 - k)], -1), 0.0, 1.0)


def srgb_to_lab(rgb):
    """sRGB(0..1) -> CIELAB（D50 白点，PS 的 Lab 用 D50）。L 0..100、a/b 约 ±128。"""
    lin = np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4)
    xyz = lin @ _M_RGB2XYZ.T
    xyz50 = xyz @ _M_D65_D50.T
    t = xyz50 / _WHITE_D50
    f = np.where(t > 0.008856, np.cbrt(np.clip(t, 1e-9, None)), 7.787 * t + 16.0 / 116.0)
    L = 116 * f[..., 1] - 16
    a = 500 * (f[..., 0] - f[..., 1])
    b = 200 * (f[..., 1] - f[..., 2])
    return np.stack([L, a, b], -1)


def lab_to_srgb(lab):
    L, a, b = [lab[..., i] for i in range(3)]
    fy = (L + 16) / 116.0
    fx = fy + a / 500.0
    fz = fy - b / 200.0

    def finv(t):
        return np.where(t ** 3 > 0.008856, t ** 3, (t - 16.0 / 116.0) / 7.787)

    xyz50 = np.stack([finv(fx), finv(fy), finv(fz)], -1) * _WHITE_D50
    lin = (xyz50 @ _M_D50_D65.T) @ _M_XYZ2RGB.T
    lin = np.clip(lin, 0.0, 1.0)
    srgb = np.where(lin <= 0.0031308, lin * 12.92, 1.055 * np.power(lin, 1 / 2.4) - 0.055)
    return np.clip(srgb, 0.0, 1.0)


# ---------------------------------------------------------------- 通道字节

def plane_bytes(plane, w, h, depth):
    """把 uint8 平面按目标深度编码成 PSD 通道原始字节（大端）。"""
    if depth == 1:
        return np.packbits((plane > 127), axis=1).tobytes()
    if depth == 8:
        return np.ascontiguousarray(plane, dtype=np.uint8).tobytes()
    if depth == 16:
        v = (plane.astype(np.uint16) * 257).astype(">u2")
        return v.tobytes()
    if depth == 32:
        v = (plane.astype(np.float32) / 255.0).astype(">f4")
        return v.tobytes()
    raise ValueError(f"不支持的深度 {depth}")


def _alpha_bytes(w, h, depth):
    plane = np.full((h, w), 255, np.uint8)
    return plane_bytes(plane, w, h, depth)


def _layer_flags_visible():
    try:
        from psd_tools.constants import LayerFlags
        return LayerFlags.VISIBLE
    except Exception:
        return 2


def build_document(color_mode, planes8, size, depth=8, palette=None, duotone=b"", name="背景"):
    """按给定的通道平面新建一个文档。planes8: (N, H, W) uint8。"""
    w, h = size
    nch = planes8.shape[0]
    header = FileHeader(version=1, width=w, height=h, depth=depth,
                        channels=nch, color_mode=color_mode)
    # 不走 ImageData.new：它只认 8/16/32，位图(1 位)的 fmt 是 None 会崩
    image_data = ImageData(compression=Compression.RAW)
    record = PSD(header=header, image_data=image_data,
                 image_resources=ImageResources.new())
    if color_mode == ColorMode.INDEXED and palette:
        record.color_mode_data = ColorModeData(bytes(palette))
    elif color_mode == ColorMode.DUOTONE:
        record.color_mode_data = ColorModeData(bytes(duotone or b""))
    psd = PSDImage(record)

    lrec = LayerRecord(top=0, left=0, bottom=h, right=w)
    lrec.name = ASCII_NAME       # 帕斯卡名只能 macroman；中文名进 luni 块
    lrec.opacity = 255
    # flags 用 LayerFlags 默认值（0 = 可见）；直接塞整数会让 is_visible() 崩

    cdl = ChannelDataList()
    infos = []
    cd = ChannelData(Compression.RAW)
    cd.set_data(_alpha_bytes(w, h, depth), w, h, depth)
    cdl.append(cd)
    infos.append(ChannelInfo(id=ChannelID.TRANSPARENCY_MASK, length=len(cd.data) + 2))

    for i in range(nch):
        cd = ChannelData(Compression.RAW)
        cd.set_data(plane_bytes(planes8[i], w, h, depth), w, h, depth)
        cdl.append(cd)
        infos.append(ChannelInfo(id=ChannelID(i), length=len(cd.data) + 2))

    lrec.channel_info = infos
    if name and name != ASCII_NAME:
        try:
            from psd_tools.constants import Tag
            lrec.tagged_blocks.set_data(Tag.UNICODE_LAYER_NAME, name)
        except Exception:
            pass
    psd.append(PixelLayer(psd, lrec, cdl, None))

    # 层结构要真正落进 record：先补 LayerAndMaskInformation，再造一次记录树
    from psd_tools.psd.layer_and_mask import LayerAndMaskInformation
    if psd._record.layer_and_mask_information is None:
        psd._record.layer_and_mask_information = LayerAndMaskInformation()
    psd._updated_layers = True
    psd._update_record()            # 这一步只搭结构，不调 composite
    # 合并图（image_data）自己写，别让 save 去调 psd-tools 的 composite
    psd._record.image_data.set_data(
        [plane_bytes(planes8[i], w, h, depth) for i in range(nch)], header)
    psd._updated_layers = False
    return psd


# ---------------------------------------------------------------- 各模式平面

def planes_for(rgb_img, mode, depth=8):
    """RGB 图 -> (planes8, palette, duotone)。planes8 是 (N,H,W) uint8。"""
    arr = np.asarray(rgb_img.convert("RGB"), dtype=np.float32) / 255.0
    h, w = arr.shape[:2]

    if mode == "位图":
        lum = np.asarray(rgb_img.convert("L"))
        return (lum[None, ...] > 127).astype(np.uint8) * 255, None, b""

    if mode == "灰度":
        return np.asarray(rgb_img.convert("L"))[None, ...], None, b""

    if mode == "双色调":
        # Adobe 明说双色调规格未公开、其它程序应当按灰度处理并原样保留；
        # 这里按单色黑版写入（显示即灰度），规格留空并原样保留读取到的内容。
        return np.asarray(rgb_img.convert("L"))[None, ...], None, b""

    if mode == "索引颜色":
        pal_img = rgb_img.convert("RGB").quantize(colors=256, method=Image.MEDIANCUT,
                                                  dither=Image.FLOYDSTEINBERG)
        idx = np.asarray(pal_img, dtype=np.uint8)[None, ...]
        pal = pal_img.getpalette() or []
        pal = list(pal[:768]) + [0] * max(0, 768 - len(pal[:768]))
        return idx, bytes(pal), b""

    if mode == "RGB 颜色":
        r = np.asarray(rgb_img.getchannel(0) if rgb_img.mode != "RGB" else rgb_img.getchannel(0))
        rgb = np.asarray(rgb_img.convert("RGB"))
        return np.transpose(rgb, (2, 0, 1)).copy(), None, b""

    if mode == "CMYK 颜色":
        cmyk = rgb_to_cmyk(arr)
        cmyk8 = np.clip(np.rint(cmyk * 255), 0, 255).astype(np.uint8)
        # PSD 里 CMYK 通道是反的（psd-tools 读的时候会 ImageChops.invert）
        cmyk8 = 255 - cmyk8
        return np.transpose(cmyk8, (2, 0, 1)).copy(), None, b""

    if mode == "Lab 颜色":
        lab = srgb_to_lab(arr)
        L8 = np.clip(np.rint(lab[..., 0] * 255.0 / 100.0), 0, 255)
        # PSD 规范：a/b 直接偏移 128（不是 *255/128）
        a8 = np.clip(np.rint(lab[..., 1] + 128.0), 0, 255)
        b8 = np.clip(np.rint(lab[..., 2] + 128.0), 0, 255)
        out = np.stack([L8, a8, b8], -1).astype(np.uint8)
        return np.transpose(out, (2, 0, 1)).copy(), None, b""

    if mode == "多通道":
        rgb = np.asarray(rgb_img.convert("RGB"))
        return np.transpose(rgb, (2, 0, 1)).copy(), None, b""

    raise ValueError(f"未知模式 {mode}")


def convert(psd, target, depth=None):
    """把当前文档转成目标模式（会拼合图层，和 PS 的灰度/位图/索引/双色调一致）。"""
    if target not in MODES:
        raise ValueError(f"不支持的模式「{target}」")
    cm, nch, allowed = MODES[target]
    if depth is None:
        depth = 1 if target == "位图" else int(psd.depth)
        if depth not in allowed:
            depth = allowed[0]
    if depth not in allowed:
        raise ValueError(f"「{target}」不支持 {depth} 位/通道")
    rgb = PI.white_flat(psd)
    planes, palette, duotone = planes_for(rgb, target, depth)
    return build_document(cm, planes, rgb.size, depth=depth,
                          palette=palette, duotone=duotone)


def convert_depth(psd, depth):
    """只改位深、不改模式：按当前色模式重编码一遍。"""
    label = PI.MODE_LABEL.get(int(psd.color_mode), "?")
    if label not in MODES:
        raise ValueError(f"当前模式「{label}」不在支持列表里")
    cm, nch, allowed = MODES[label]
    if depth not in allowed:
        raise ValueError(f"「{label}」不支持 {depth} 位/通道")
    rgb = PI.white_flat(psd)
    planes, palette, duotone = planes_for(rgb, label, depth)
    if label == "双色调":
        try:
            duotone = bytes(psd._record.color_mode_data.value or b"")
        except Exception:
            duotone = b""
    return build_document(cm, planes, rgb.size, depth=depth,
                          palette=palette, duotone=duotone)


# ---------------------------------------------------------------- 颜色表

def palette_current(psd):
    try:
        return list(bytes(psd._record.color_mode_data.value or b"")[:768])
    except Exception:
        return []


def palette_from_colors(colors):
    """[[r,g,b], ...] -> 768 字节颜色表（不足补 0）。"""
    out = []
    for c in list(colors)[:256]:
        out.extend([int(c[0]) & 255, int(c[1]) & 255, int(c[2]) & 255])
    return out + [0] * (768 - len(out))


def palette_gray():
    return palette_from_colors([(i, i, i) for i in range(256)])


def palette_websafe():
    steps = (0, 51, 102, 153, 204, 255)
    cols = [(r, g, b) for r in steps for g in steps for b in steps]
    cols += [(i, i, i) for i in range(40)]
    return palette_from_colors(cols)


def rebuild_indexed(psd, palette):
    """保持文档内容，换成给定颜色表（按颜色表重新量化索引）。"""
    rgb = PI.white_flat(psd)
    holder = Image.new("P", (1, 1))
    holder.putpalette(list(palette)[:768])
    q = rgb.quantize(palette=holder, dither=Image.Dither.NONE)
    idx = np.asarray(q, dtype=np.uint8)[None, ...]
    return build_document(ColorMode.INDEXED, idx, rgb.size, depth=8,
                          palette=list(palette)[:768])
