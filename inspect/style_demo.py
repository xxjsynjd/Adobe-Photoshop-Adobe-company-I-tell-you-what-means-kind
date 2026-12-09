#!/usr/bin/env python3
"""style_demo.py —— 用 psdlayers 渲染四组对照，拼成一张验证图"""
import sys
from PIL import Image, ImageDraw
from psd_tools import PSDImage
from psd_tools.constants import BlendMode

import psdlayers as L

P = sys.argv[1] if len(sys.argv) > 1 else "/data/data/com.termux/files/home/test_fx.psd"
OUT = sys.argv[2] if len(sys.argv) > 2 else "/data/data/com.termux/files/usr/tmp/style_demo.png"

def open_psd():
    return PSDImage.open(P)

def layer_at(psd, path):
    node = psd
    for i in path:
        node = list(node)[i]
    return node

panels = []

# 1 基准（真实不透明度 31%/39% 叠加）
psd = open_psd()
panels.append(("1. baseline (real opacity)", L.render(psd, {})))

# 2 红圆：投影 + 描边 8px
psd = open_psd()
st = L.new_style()
st["投影"]["on"] = True
st["投影"]["size"] = 12
st["投影"]["distance"] = 8
st["投影"]["angle"] = 120
st["投影"]["opacity"] = 0.75
st["描边"]["on"] = True
st["描边"]["size"] = 8
st["描边"]["position"] = "外部"
st["描边"]["color"] = (20, 20, 20, 255)
panels.append(("2. drop shadow + 8px stroke", L.render(psd, {(0,): st})))

# 3 蓝圆（组内）混合模式 正片叠底 + 不透明度 60% -> 100%
psd = open_psd()
blue = layer_at(psd, (1, 0))
blue.blend_mode = BlendMode.MULTIPLY
blue.opacity = 255
panels.append(("3. blue circle: multiply 100%", L.render(psd, {})))

# 4 隐藏 Shapes 组 + 红圆 颜色叠加
psd = open_psd()
layer_at(psd, (1,)).visible = False
st = L.new_style()
st["颜色叠加"]["on"] = True
st["颜色叠加"]["color"] = (255, 200, 0, 255)
st["颜色叠加"]["opacity"] = 0.85
panels.append(("4. hide group + color overlay", L.render(psd, {(0,): st})))

# 拼接
W, H = 400, 300
CAP = 22
sheet = Image.new("RGB", (W * 2 + 12, (H + CAP) * 2 + 12), (32, 32, 34))
d = ImageDraw.Draw(sheet)
for idx, (cap, img) in enumerate(panels):
    x = (idx % 2) * (W + 4) + 4
    y = (idx // 2) * (H + CAP + 4) + 4
    thumb = img.convert("RGB").resize((W, H), Image.LANCZOS)
    sheet.paste(thumb, (x, y + CAP))
    d.text((x + 4, y + 5), cap, fill=(235, 235, 235))

sheet.save(OUT)
print("saved", OUT, sheet.size)

# 像素抽查
psd = open_psd()
st = L.new_style()
st["投影"]["on"] = True
st["投影"]["size"] = 12
st["投影"]["opacity"] = 0.75
st["描边"]["on"] = True
st["描边"]["size"] = 8
img = L.render(psd, {(0,): st})
print("px(300,300)=", img.getpixel((300, 300)), "px(250,180)=", img.getpixel((250, 180)))
print("describe:", L.describe(layer_at(psd, (0,)), st, {"全部"}))
