"""笔刷引擎位图笔尖测试：位图笔尖落笔方向、非方形比例、间距。"""
import os
import tempfile

import numpy as np
from PIL import Image
from psd_tools import PSDImage
from psd_tools.api.layers import PixelLayer

import t_abr as FIX
import psdedit as E

TMP = os.environ.get("TMPDIR", tempfile.gettempdir())


def make_doc(w=200, h=200, path=None):
    path = path or os.path.join(TMP, "paint.psd")
    im = Image.new("RGBA", (w, h), (255, 255, 255, 255))
    psd = PSDImage.frompil(im)
    psd.save(path)
    return PSDImage.open(path), path


def alpha_of(psd):
    from psd_tools.api.layers import PixelLayer
    lay = psd[0]
    return np.array(lay.topil().convert("RGBA"))[..., 3]


def main():
    bad = 0
    psd, path = make_doc()
    tip = FIX._mask(63, 63)
    brush = {"name": "方块笔尖", "size": 60, "hardness": 1.0, "opacity": 1.0,
             "flow": 1.0, "spacing": 100, "tip": tip, "ar": 1.0}
    # 单点落笔：只 stamp 一个点
    lay = E.brush_stroke(psd, None, [(100, 100)], brush, (0, 0, 0))
    a = np.array(lay.topil().convert("RGBA"))[..., 3]
    cx, cy = 100, 100
    left_top = a[cy - 20, cx - 20]      # 掩膜左上角有方块 -> 该实心
    right_top = a[cy - 20, cx + 20]     # 右上无 -> 空
    center = a[cy, cx]
    ok = left_top > 200 and right_top < 40 and center > 200
    print(f"  {'OK  ' if ok else 'FAIL'} 位图笔尖方向  左上={left_top} 右上={right_top} 中心={center}")
    bad += 0 if ok else 1

    # 非方形笔尖：31×96 -> ar≈3.1，size=96 时应 297×96
    psd2, p2 = make_doc(path=os.path.join(TMP, "paint2.psd"))
    tip2 = FIX._mask(31, 96)            # h=31,w=96? _mask(w,h)
    b2 = {"name": "宽笔尖", "size": 96, "hardness": 1.0, "opacity": 1.0, "flow": 1.0,
          "spacing": 100, "tip": tip2, "ar": float(tip2.shape[1]) / float(tip2.shape[0])}
    m, w, h = E.tip_from_brush(b2)
    ok = (h == 96) and abs(w / h - b2["ar"]) < 0.05
    print(f"  {'OK  ' if ok else 'FAIL'} 非方形笔尖尺寸 {w}×{h} ar={b2['ar']:.2f}")
    bad += 0 if ok else 1

    # 虚线间距：spacing 50%，落笔点列应间隔约 d/2
    psd3, p3 = make_doc(path=os.path.join(TMP, "paint3.psd"))
    b3 = dict(brush); b3["spacing"] = 120; b3["size"] = 20
    lay3 = E.brush_stroke(psd3, None, [(20, 100), (180, 100)], b3, (255, 0, 0))
    a3 = np.array(lay3.topil().convert("RGBA"))[..., 3]
    row = a3[100] > 40
    runs = int(np.sum(row[1:] & ~row[:-1])) + (1 if row[0] else 0)
    ok = runs >= 3
    print(f"  {'OK  ' if ok else 'FAIL'} 间距生效 线段数={runs}")
    bad += 0 if ok else 1

    # 落笔后文件能正常存盘再用 psd-tools 读回
    try:
        psd.save(os.path.join(TMP, "paint_saved.psd"))
        reread = PSDImage.open(os.path.join(TMP, "paint_saved.psd"))
        print(f"  OK   存盘回读 {reread.size} 层数={len(reread)}")
    except Exception as e:
        print(f"  FAIL 存盘 {type(e).__name__}: {e}")
        bad += 1

    print("\n失败项：", bad if bad else "无")


if __name__ == "__main__":
    main()
