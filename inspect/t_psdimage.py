#!/usr/bin/env python3
"""psdimage 算法层 + 文档层冒烟测试（在平板上跑）"""
import sys, os, shutil, traceback
sys.path.insert(0, os.path.expanduser("~/PSD-Tools/inspect"))
import numpy as np
from PIL import Image
import psdedit  # 触发 psd-tools 的描边/effects patch
import psdimage as PI
from psd_tools import PSDImage

HOME = os.path.expanduser("~")
SRC = os.path.join(HOME, "test_fx.psd")

fails = []
rng = np.random.default_rng(7)
rgb = rng.integers(0, 256, (60, 80, 3), dtype=np.uint8)

ADJ = [
    ("亮度对比度", PI.adj_brightness_contrast, dict(brightness=40, contrast=20)),
    ("色阶", PI.adj_levels, dict(in_black=10, in_white=240, gamma=1.5, channel="红")),
    ("曲线", PI.adj_curves, dict(points=[(0, 0), (90, 40), (200, 230), (255, 255)])),
    ("曝光度", PI.adj_exposure, dict(exposure=0.8, offset=0.02)),
    ("自然饱和度", PI.adj_vibrance, dict(vibrance=60, saturation=-20)),
    ("色相饱和度", PI.adj_hue_saturation, dict(hue=90, saturation=40, lightness=-10)),
    ("色相着色", PI.adj_hue_saturation, dict(colorize=True, cz_hue=200, cz_sat=40)),
    ("色彩平衡", PI.adj_color_balance, dict(shadows=(20, -10, 5), midtones=(-5, 8, 0), highlights=(0, 0, 15))),
    ("黑白", PI.adj_black_white, dict(red=60, green=30, blue=10, tint=(200, 160, 90), tint_amount=40)),
    ("照片滤镜", PI.adj_photo_filter, dict(color=(236, 138, 0), density=40)),
    ("通道混合器", PI.adj_channel_mixer, dict(rr=120, rg=-20, rb=0, gg=90, bb=110)),
    ("颜色查找", PI.adj_color_lookup, dict(preset="青橙电影", strength=70)),
    ("反相", PI.adj_invert, {}),
    ("色调分离", PI.adj_posterize, dict(levels=6)),
    ("阈值", PI.adj_threshold, dict(level=120)),
    ("渐变映射", PI.adj_gradient_map, dict(color1=(10, 0, 40), color2=(255, 210, 120))),
    ("可选颜色", PI.adj_selective_color, dict(target="红色", cyan=-30, magenta=20, yellow=10, method="相对")),
    ("阴影高光", PI.adj_shadows_highlights, dict(shadows=60, highlights=20, radius=20)),
    ("自动色调", PI.adj_auto_tone, {}),
    ("自动对比度", PI.adj_auto_contrast, {}),
    ("自动颜色", PI.adj_auto_color, {}),
]

print("== 算法层 ==")
for name, fn, kw in ADJ:
    try:
        out = fn(rgb.copy(), **kw)
        assert out.shape == rgb.shape, f"{name} shape {out.shape}"
        assert out.dtype == np.uint8, f"{name} dtype {out.dtype}"
        print(f"  OK  {name:<10} mean={out.mean():.1f}")
    except Exception as e:
        fails.append(name)
        print(f"  FAIL {name}: {type(e).__name__}: {e}")

# LUT 文件解析（造一个 2x2x2 的 cube）
try:
    cube = os.path.join(os.environ.get("TMPDIR", "/tmp"), "t.cube")
    with open(cube, "w") as fh:
        fh.write("TITLE \"t\"\nLUT_3D_SIZE 2\nDOMAIN_MIN 0 0 0\nDOMAIN_MAX 1 1 1\n")
        for b in (0, 1):
            for g in (0, 1):
                for r in (0, 1):
                    fh.write(f"{r} {g} {b}\n")
    out = PI.adj_color_lookup(rgb, cube_path=cube)
    print(f"  OK  .cube 解析  mean={out.mean():.1f}")
except Exception as e:
    fails.append("cube")
    print(f"  FAIL .cube: {type(e).__name__}: {e}")

print("== 文档层 ==")


def fresh(tag):
    p = os.path.join(os.environ.get("TMPDIR", "/tmp"), "d_" + tag + ".psd")
    shutil.copy(SRC, p)
    return PSDImage.open(p), p


def report(tag, p, note=""):
    try:
        q = PSDImage.open(p) if os.path.exists(p) else p
        print(f"  OK  {tag:<14} {q.width}×{q.height} 层={len(list(q.descendants()))} {note}")
    except Exception as e:
        fails.append(tag)
        print(f"  FAIL {tag}: {type(e).__name__}: {e}")


# 1 图像大小
try:
    p, path = fresh("resize")
    PI.resize_document(p, 400, 300, "双三次")
    p.save(path)
    report("图像大小", path)
except Exception as e:
    fails.append("resize")
    print("  FAIL resize:", type(e).__name__, e)

# 2 画布大小
try:
    p, path = fresh("canvas")
    PI.canvas_size(p, 1000, 800, "居中")
    p.save(path)
    report("画布大小", path)
except Exception as e:
    fails.append("canvas")
    print("  FAIL canvas:", type(e).__name__, e)

# 3 旋转 90
try:
    p, path = fresh("rot90")
    PI.rotate_document(p, 90)
    p.save(path)
    report("旋转90", path)
except Exception as e:
    fails.append("rot90")
    print("  FAIL rot90:", type(e).__name__, e)

# 4 任意角度
try:
    p, path = fresh("rot33")
    PI.rotate_document(p, 33)
    p.save(path)
    report("旋转33", path)
except Exception as e:
    fails.append("rot33")
    print("  FAIL rot33:", type(e).__name__, e)

# 5 裁剪
try:
    p, path = fresh("crop")
    PI.crop_document(p, (100, 80, 700, 520))
    p.save(path)
    report("裁剪", path)
except Exception as e:
    fails.append("crop")
    print("  FAIL crop:", type(e).__name__, e)

# 6 裁切（透明）
try:
    p, path = fresh("trim")
    PI.trim_document(p, "透明像素")
    p.save(path)
    report("裁切", path)
except Exception as e:
    fails.append("trim")
    print("  FAIL trim:", type(e).__name__, e)

# 7 显示全部
try:
    p, path = fresh("reveal")
    PI.reveal_all(p)
    p.save(path)
    report("显示全部", path)
except Exception as e:
    fails.append("reveal")
    print("  FAIL reveal:", type(e).__name__, e)

# 8 复制
try:
    p, path = fresh("dup")
    q = PI.duplicate_document(p)
    print(f"  OK  复制          {q.width}×{q.height} 层={len(list(q))}  (原 {p.width}×{p.height})")
    q.save(path + ".dup.psd")
except Exception as e:
    fails.append("dup")
    print("  FAIL dup:", type(e).__name__, e)

# 9 灰度
try:
    p, path = fresh("gray")
    g = PI.convert_to_grayscale(p)
    g.save(path + ".gray.psd")
    r = PSDImage.open(path + ".gray.psd")
    print(f"  OK  灰度         模式={r.color_mode} 通道={r.channels} {r.width}×{r.height} 层={len(list(r))}")
    back = PI.convert_to_rgb(r)
    back.save(path + ".rgb.psd")
    r2 = PSDImage.open(path + ".rgb.psd")
    print(f"  OK  转回RGB      模式={r2.color_mode} 通道={r2.channels}")
except Exception as e:
    fails.append("gray")
    print("  FAIL gray:", type(e).__name__, e)

# 10 应用图像 / 计算
try:
    p, path = fresh("apply")
    src = Image.new("RGB", (p.width, p.height), (255, 40, 40))
    lay = PI.apply_image(p, src, None, "正片叠底", 80)
    lay2 = PI.calculate(p, src, "滤色", 60)
    p.save(path)
    report("应用图像", path, f"新层={lay.name}/{lay2.name}")
except Exception as e:
    fails.append("apply")
    print("  FAIL apply:", type(e).__name__, e)

# 11 合成（验证 trim 依赖的 composite_quick 正常）
try:
    p, path = fresh("comp")
    img = PI.composite_quick(p)
    print(f"  OK  简易合成      {img.size} {img.mode}")
except Exception as e:
    fails.append("comp")
    print("  FAIL comp:", type(e).__name__, e)

# 12 数据组
try:
    csvp = os.path.join(os.environ.get("TMPDIR", "/tmp"), "sets.csv")
    with open(csvp, "w", encoding="utf-8") as fh:
        fh.write("姓名,课程,日期\n张三,第一讲,3-9\n李四,第二讲,3-10\n")
    sets = PI.read_data_sets(csvp)
    print(f"  OK  数据组        {len(sets)} 组 → {sets[0]}")
except Exception as e:
    fails.append("csv")
    print("  FAIL csv:", type(e).__name__, e)

print()
print("失败项：", fails if fails else "无")
