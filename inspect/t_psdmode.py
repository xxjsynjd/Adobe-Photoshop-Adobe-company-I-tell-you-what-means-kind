"""颜色模式往返测试：转 -> 存 -> 重开 -> 解成 RGB -> 和参考图对比。"""
import os
import sys
import tempfile

import numpy as np
from PIL import Image

import psdedit          # 必须先 import：它会打 effects patch
import psdimage as PI
import psdmode as PM
from psd_tools import PSDImage

TMP = os.environ.get("TMPDIR", tempfile.gettempdir())


def ref_image(w=160, h=120):
    """一张有强饱和色块的参考图（避免纯灰导致 CMYK/Lab 看不出差别）。"""
    im = Image.new("RGB", (w, h), (255, 255, 255))
    px = im.load()
    for y in range(h):
        for x in range(w):
            r = int(255 * x / (w - 1))
            g = int(255 * y / (h - 1))
            b = int(255 * (1 - x / (w - 1)))
            if 40 <= x <= 120 and 30 <= y <= 90:
                r, g, b = 200, 40, 60
            px[x, y] = (r, g, b)
    return im


def make_rgb_psd(path):
    psd = PSDImage.new("RGB", (160, 120))
    img = ref_image()
    lay = PI.PixelLayer.frompil(img.convert("RGB"), psd, "Background")
    lay.name = "背景"           # setter 会把帕斯卡名降为 "?"，中文进 luni 块
    psd.append(lay)
    psd.save(path)
    return PSDImage.open(path)


def mae(a, b):
    x = np.asarray(a.convert("RGB"), dtype=np.float32)
    y = np.asarray(b.convert("RGB"), dtype=np.float32)
    return float(np.abs(x - y).mean())


def check(label, got, want, tol, note=""):
    d = mae(got, want)
    ok = d <= tol
    print(("  OK  " if ok else "  FAIL") + f" {label:<10} MAE={d:6.2f} 容许 {tol}{note}")
    return ok


def main():
    src_path = os.path.join(TMP, "pm_src.psd")
    psd = make_rgb_psd(src_path)
    ref = ref_image()
    print("源：", psd.color_mode, psd.depth, psd.channels)

    bad = 0
    # 1) 各模式 8 位
    for mode, tol in (("位图", 60), ("灰度", 6), ("双色调", 6), ("索引颜色", 26),
                      ("RGB 颜色", 2), ("CMYK 颜色", 26), ("Lab 颜色", 3), ("多通道", 2)):
        try:
            out = PM.convert(psd, mode)
            p = os.path.join(TMP, "pm_%s.psd" % mode.replace(" ", "_"))
            out.save(p)
            re = PSDImage.open(p)
            got = PI.white_flat(re)
            want = ref
            if mode == "位图":
                want = ref.convert("L").point(lambda v: 255 if v > 127 else 0).convert("RGB")
            elif mode in ("灰度", "双色调"):
                want = ref.convert("L").convert("RGB")
            elif mode == "索引颜色":
                want = ref.quantize(colors=256).convert("RGB")
            ok = check(mode, got, want, tol,
                       f" 头={int(re.color_mode)}/{int(re.depth)}/{int(re.channels)}ch 图={re.size}")
            bad += 0 if ok else 1
            # 存完还能再转回 RGB
            back = PM.convert(re, "RGB 颜色")
            back.save(os.path.join(TMP, "pm_back.psd"))
            re2 = PSDImage.open(os.path.join(TMP, "pm_back.psd"))
            ok2 = check(mode + "→RGB", PI.white_flat(re2), want, tol + 4)
            bad += 0 if ok2 else 1
        except Exception as e:
            print(f"  FAIL {mode:<10} 异常 {type(e).__name__}: {e}")
            bad += 1

    # 2) 位深
    for mode, depth in (("RGB 颜色", 16), ("RGB 颜色", 32), ("灰度", 16), ("灰度", 32)):
        try:
            base = PM.convert(psd, mode)
            out = PM.convert_depth(base, depth)
            p = os.path.join(TMP, "pm_d%d_%s.psd" % (depth, mode.replace(" ", "_")))
            out.save(p)
            re = PSDImage.open(p)
            want = ref if mode == "RGB 颜色" else ref.convert("L").convert("RGB")
            ok = check(f"{mode}/{depth}bit", PI.white_flat(re), want, 6,
                       f" 头={int(re.depth)}bit")
            bad += 0 if ok else 1
        except Exception as e:
            print(f"  FAIL {mode}/{depth}bit 异常 {type(e).__name__}: {e}")
            bad += 1

    print("\n失败项：", bad if bad else "无")


if __name__ == "__main__":
    main()
