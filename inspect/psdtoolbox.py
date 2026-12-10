#!/usr/bin/env python3
"""psdtoolbox —— Photoshop 2022 风格的左侧工具箱面板

- 双列图标栏，按 2022 版顺序分组（同组工具点一次换一个，和 PS 一致）
- 每组一个快捷键，重复按只在本组内切换
- 底部前景/背景色、默认色、交换、快速蒙版、屏幕模式
- 图标用 PIL 现画（26×26），不依赖外部素材

对外只暴露 ToolBox(host) 与当前工具：host.toolbox.current_tool()
"""
import tkinter as tk
from tkinter import ttk, colorchooser, messagebox

from PIL import Image, ImageDraw, ImageTk

# ---------------------------------------------------------------- 图标绘制

S = 26                      # 图标画布边长
INK = (38, 38, 38)
ACC = (60, 120, 210)
DARK = False          # 深色皮肤：线条换成浅色、格子底色压暗


def set_theme_dark(dark):
    global INK, ACC, DARK
    DARK = bool(dark)
    INK = (232, 232, 232) if dark else (38, 38, 38)
    ACC = (124, 196, 255) if dark else (60, 120, 210)


def _dash_rect(d, box, dash=3, gap=2, w=1, fill=None):
    x0, y0, x1, y1 = box
    if fill:
        d.rectangle(box, fill=fill)
    for x in range(x0, x1, dash + gap):
        d.line([(x, y0), (min(x + dash, x1), y0)], fill=INK, width=w)
        d.line([(x, y1), (min(x + dash, x1), y1)], fill=INK, width=w)
    for y in range(y0, y1, dash + gap):
        d.line([(x0, y), (x0, min(y + dash, y1))], fill=INK, width=w)
        d.line([(x1, y), (x1, min(y + dash, y1))], fill=INK, width=w)


def _arrow(d, cx, cy, s=7):
    """移动工具：四向箭头（与 PS 的移动图柄同形）。"""
    d.line([(cx - s, cy), (cx + s, cy)], fill=INK, width=2)
    d.line([(cx, cy - s), (cx, cy + s)], fill=INK, width=2)
    for (px, py, dx, dy) in ((cx - s, cy, 1, 0), (cx + s, cy, -1, 0),
                             (cx, cy - s, 0, 1), (cx, cy + s, 0, -1)):
        # 三角箭头尖朝外
        if dx:
            pts = [(px, py), (px + 4 * dx, py - 3), (px + 4 * dx, py + 3)]
        else:
            pts = [(px, py), (px - 3, py + 4 * dy), (px + 3, py + 4 * dy)]
        d.polygon(pts, fill=INK)


def _dash_ellipse(d, box, dash=3, gap=2):
    import math
    x0, y0, x1, y1 = box
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    rx, ry = (x1 - x0) / 2, (y1 - y0) / 2
    n = 60
    for i in range(n):
        if i % 3 == 0:      # 交替断开
            continue
        a0 = 2 * math.pi * i / n
        a1 = 2 * math.pi * (i + 1) / n
        d.line([(cx + rx * math.cos(a0), cy + ry * math.sin(a0)),
                (cx + rx * math.cos(a1), cy + ry * math.sin(a1))], fill=INK, width=1)


def _loop(d, pts, w=2):
    d.line(pts + [pts[0]], fill=INK, width=w, joint="curve")


def _magnet(d, cx, cy):
    d.arc([cx - 8, cy - 9, cx + 8, cy + 7], 180, 360, fill=INK, width=3)
    d.line([(cx - 8, cy - 1), (cx - 8, cy + 6)], fill=INK, width=3)
    d.line([(cx + 8, cy - 1), (cx + 8, cy + 6)], fill=INK, width=3)
    d.polygon([(cx - 10, cy + 6), (cx - 6, cy + 6), (cx - 6, cy + 10)], fill=ACC)


def _wand(d):
    d.line([(7, 19), (18, 8)], fill=INK, width=2)
    d.polygon([(4, 22), (8, 18), (10, 20), (6, 24)], fill=INK)
    for (x, y, r) in ((19, 6, 2), (22, 11, 1), (15, 5, 1)):
        d.ellipse([x - r, y - r, x + r, y + r], fill=INK)


def _crop(d):
    d.line([(8, 4), (8, 20)], fill=INK, width=2)
    d.line([(4, 8), (20, 8)], fill=INK, width=2)
    d.line([(18, 6), (18, 22)], fill=INK, width=2)
    d.line([(6, 18), (22, 18)], fill=INK, width=2)


def _drop(d, cx=21, cy=5):
    d.polygon([(cx, cy - 3), (cx + 3, cy + 2), (cx + 1, cy + 5), (cx - 2, cy + 3)], fill=INK)


def _pen(d, cx=12, cy=14):
    d.polygon([(cx - 6, cy + 6), (cx - 2, cy - 6), (cx + 4, cy - 2), (cx + 6, cy + 6)], fill=INK)
    d.line([(cx - 2, cy - 6), (cx + 4, cy - 2)], fill=ACC, width=1)
    d.line([(cx - 1, cy + 1), (cx + 2, cy + 3)], fill=(255, 255, 255), width=1)


def _stamp(d, cx, cy):
    d.rectangle([cx - 8, cy + 4, cx + 8, cy + 8], fill=INK)
    d.polygon([(cx - 4, cy + 3), (cx - 4, cy - 2), (cx - 2, cy - 6), (cx + 2, cy - 6),
               (cx + 4, cy - 2), (cx + 4, cy + 3)], fill=INK)


def _brush(d, tip=(5, 20)):
    d.line([(tip[0], tip[1]), (18, 6)], fill=INK, width=3)
    d.polygon([(18, 3), (22, 9), (24, 4)], fill=INK)


def _pencil(d):
    d.polygon([(5, 21), (7, 15), (19, 5), (23, 9), (13, 19)], fill=INK)
    d.polygon([(5, 21), (7, 15), (13, 19), (9, 23)], fill=(255, 255, 255))


def _eraser(d):
    d.polygon([(6, 18), (14, 8), (21, 15), (13, 23)], fill=INK)
    d.polygon([(6, 18), (11, 12), (16, 17), (13, 22)], fill=(255, 255, 255))


def _hist(d):
    d.arc([5, 5, 21, 21], 120, 360, fill=INK, width=2)
    d.polygon([(5, 12), (2, 8), (9, 8)], fill=INK)
    d.line([(13, 13), (13, 8)], fill=INK, width=2)
    d.line([(13, 13), (17, 16)], fill=INK, width=2)


def _grad(d):
    for i in range(14):
        v = int(255 - i * 17)
        d.rectangle([5 + i, 8, 6 + i, 20], fill=(v, v, v))


def _bucket(d):
    d.polygon([(5, 12), (12, 5), (22, 13), (13, 22)], outline=INK, fill=(235, 235, 235))
    d.ellipse([17, 2, 25, 10], fill=INK)


def _blur(d, cx, cy):
    for r in (3, 6, 9):
        d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=INK)


def _dodge(d, cx, cy):
    d.ellipse([cx - 8, cy - 8, cx + 8, cy + 8], outline=INK)
    d.ellipse([cx - 3, cy - 3, cx + 3, cy + 3], fill=INK)


def _sponge(d):
    d.ellipse([5, 9, 21, 23], outline=INK, fill=(240, 240, 240))
    for (x, y) in ((9, 13), (14, 12), (17, 16), (10, 18), (13, 20)):
        d.ellipse([x - 1, y - 1, x + 1, y + 1], fill=INK)


def _type(d, dashed=False):
    if dashed:
        _dash_rect(d, (3, 5, 23, 21))
    d.line([(7, 7), (19, 7)], fill=INK, width=3)
    d.line([(13, 7), (13, 20)], fill=INK, width=3)
    if not dashed:
        d.line([(10, 20), (16, 20)], fill=INK, width=2)


def _cube(d):
    d.polygon([(13, 4), (23, 9), (13, 14), (3, 9)], outline=INK)
    d.line([(3, 9), (3, 19)], fill=INK)
    d.line([(13, 14), (13, 24)], fill=INK)
    d.line([(23, 9), (23, 19)], fill=INK)
    d.line([(3, 19), (13, 24)], fill=INK)
    d.line([(23, 19), (13, 24)], fill=INK)


def _hand(d):
    """抓手：四指 + 拇指 + 掌心（描边式，PS 手掌图柄的简化）。"""
    # 掌心
    d.rounded_rectangle([6, 9, 19, 22], radius=4, fill=INK)
    # 四指
    for x0 in (7, 10, 13, 16):
        d.rounded_rectangle([x0, 4, x0 + 2, 12], radius=1, fill=INK)
    # 拇指
    d.polygon([(6, 14), (2, 12), (2, 15), (6, 19)], fill=INK)
    # 手腕
    d.rectangle([9, 22, 17, 25], fill=INK)


def _zoom(d, plus=True):
    d.ellipse([4, 4, 18, 18], outline=INK, width=2)
    d.line([(17, 17), (23, 23)], fill=INK, width=3)
    d.line([(7, 11), (15, 11)], fill=INK)
    if plus:
        d.line([(11, 7), (11, 15)], fill=INK)


def _patch(d):
    d.ellipse([5, 5, 16, 16], outline=INK, fill=(235, 235, 235))
    d.ellipse([10, 10, 21, 21], outline=INK)


def _bandage(d):
    d.line([(6, 18), (18, 6)], fill=INK, width=7)
    d.rectangle([11, 11, 15, 15], fill=(255, 255, 255))


def _eye(d):
    d.ellipse([4, 9, 22, 18], outline=INK)
    d.ellipse([10, 10, 16, 17], fill=ACC)


def _sampler(d):
    d.ellipse([4, 4, 20, 20], outline=INK)
    d.ellipse([9, 9, 15, 15], fill=INK)
    d.line([(4, 20), (2, 22)], fill=INK, width=2)


def _ruler(d):
    d.rectangle([3, 12, 23, 18], outline=INK, fill=(245, 245, 245))
    for x in range(5, 22, 4):
        d.line([(x, 12), (x, 15)], fill=INK)


def _note(d):
    d.rectangle([5, 4, 21, 18], outline=INK, fill=(250, 250, 250))
    d.line([(8, 9), (18, 9)], fill=INK)
    d.line([(8, 12), (18, 12)], fill=INK)
    d.line([(8, 15), (14, 15)], fill=INK)


def _count(d):
    d.text((7, 6), "#", fill=INK)
    d.ellipse([16, 14, 22, 20], outline=INK)


def _knife(d):
    d.polygon([(4, 20), (10, 6), (14, 10), (8, 22)], fill=INK)
    d.line([(12, 5), (21, 9)], fill=ACC, width=2)


def _frame(d):
    d.rectangle([6, 6, 20, 20], outline=INK)
    for (x, y) in ((6, 6), (20, 6), (6, 20), (20, 20)):
        d.line([(x - 2, y), (x + 2, y)], fill=INK, width=3)
        d.line([(x, y - 2), (x, y + 2)], fill=INK, width=3)


def _path(d, filled=False):
    if filled:
        # 路径选择：实心箭头 + 一段锚点路径
        d.line([(4, 20), (11, 13), (17, 16), (22, 9)], fill=INK, width=1)
        for (x, y) in ((4, 20), (11, 13), (17, 16), (22, 9)):
            d.rectangle([x - 2, y - 2, x + 2, y + 2], outline=INK)
        d.polygon([(9, 4), (21, 10), (15, 12), (13, 18)], fill=INK)
    else:
        d.line([(4, 19), (10, 7), (18, 12), (22, 6)], fill=INK, width=2)
        for (x, y) in ((4, 19), (10, 7), (18, 12), (22, 6)):
            d.rectangle([x - 2, y - 2, x + 2, y + 2], outline=INK)


def _anchor(d, sign="+"):
    d.pen = None
    d.rectangle([4, 11, 22, 15], outline=INK, fill=(245, 245, 245))
    d.line([(13, 6), (13, 20)], fill=INK, width=2)
    if sign == "+":
        d.line([(8, 9), (18, 9)], fill=ACC)
    elif sign == "-":
        d.line([(8, 9), (18, 9)], fill=(200, 60, 60))
    else:
        d.line([(8, 9), (13, 4), (18, 9)], fill=ACC, width=1)


def _curve_pen(d):
    d.arc([4, 5, 24, 21], 200, 340, fill=INK, width=2)
    d.rectangle([2, 14, 7, 19], outline=INK)
    d.rectangle([19, 16, 24, 21], outline=INK)


def _mixer(d):
    _brush(d, (5, 22))
    d.ellipse([17, 15, 22, 20], fill=ACC)


# 每种工具一个画法；返回 26×26 灰度图标

def glyph_image(name, active=False):
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    g = name
    if g == "move":
        _arrow(d, 12, 10)
    elif g == "marquee":
        _dash_rect(d, (4, 5, 22, 21))
    elif g == "ellipse-marquee":
        _dash_ellipse(d, (4, 5, 22, 21))
    elif g == "marquee-line":
        _dash_rect(d, (4, 11, 22, 15))
    elif g == "marquee-col":
        _dash_rect(d, (10, 4, 16, 22))
    elif g == "lasso":
        _loop(d, [(6, 8), (9, 5), (17, 5), (20, 9), (18, 14), (11, 15), (6, 13)])
    elif g == "poly-lasso":
        _loop(d, [(5, 7), (13, 4), (21, 10), (17, 19), (7, 17)])
    elif g == "magnet":
        _magnet(d, 13, 11)
    elif g == "magic":
        _wand(d)
    elif g in ("object-select", "quick-select"):
        _dash_ellipse(d, (4, 6, 20, 20))
        d.ellipse([14, 14, 22, 22], fill=ACC)
    elif g == "crop":
        _crop(d)
    elif g == "perspective-crop":
        d.polygon([(4, 9), (14, 4), (22, 9), (22, 21), (4, 21)], outline=INK)
    elif g == "slice":
        _knife(d)
    elif g == "slice-select":
        _knife(d)
        d.line([(4, 4), (10, 4)], fill=ACC, width=2)
    elif g == "frame":
        _frame(d)
    elif g == "dropper":
        d.line([(7, 19), (18, 8)], fill=INK, width=3)
        d.polygon([(6, 20), (9, 16), (12, 19), (9, 22)], fill=INK)
        _drop(d)
    elif g == "sampler":
        _sampler(d)
    elif g == "ruler":
        _ruler(d)
    elif g == "note":
        _note(d)
    elif g == "count":
        _count(d)
    elif g == "bandage":
        _bandage(d)
    elif g == "healing":
        _bandage(d)
        d.ellipse([14, 3, 20, 9], outline=ACC)
    elif g == "patch":
        _patch(d)
    elif g == "red-eye":
        _eye(d)
        d.line([(14, 6), (22, 14)], fill=(200, 60, 60), width=2)
    elif g == "brush":
        _brush(d)
    elif g == "pencil":
        _pencil(d)
    elif g == "color-replace":
        _brush(d)
        d.rectangle([14, 16, 22, 22], fill=ACC)
    elif g == "mixer":
        _mixer(d)
    elif g == "stamp":
        _stamp(d, 13, 10)
    elif g == "pattern-stamp":
        _stamp(d, 13, 10)
        for (x, y) in ((6, 20), (13, 20), (20, 20)):
            d.point((x, y), fill=ACC)
    elif g == "history":
        _hist(d)
    elif g == "art-history":
        _hist(d)
        d.ellipse([16, 4, 22, 10], fill=ACC)
    elif g == "eraser":
        _eraser(d)
    elif g == "bg-eraser":
        _eraser(d)
        d.rectangle([16, 16, 22, 22], outline=ACC)
    elif g == "magic-eraser":
        _eraser(d)
        _wand(d)
    elif g == "gradient":
        _grad(d)
    elif g == "bucket":
        _bucket(d)
    elif g == "blur":
        _blur(d, 13, 13)
    elif g == "sharpen":
        d.polygon([(13, 3), (23, 22), (3, 22)], outline=INK, fill=(245, 245, 245))
    elif g == "smudge":
        d.ellipse([8, 8, 20, 20], outline=INK)
        d.line([(4, 22), (10, 14)], fill=INK, width=3)
    elif g == "dodge":
        _dodge(d, 12, 12)
    elif g == "burn":
        d.ellipse([4, 4, 20, 20], fill=INK)
    elif g == "sponge":
        _sponge(d)
    elif g == "pen":
        _pen(d)
    elif g == "free-pen":
        _pen(d)
        d.line([(3, 23), (7, 17)], fill=ACC, width=2)
    elif g == "curve-pen":
        _curve_pen(d)
    elif g == "add-anchor":
        _anchor(d, "+")
    elif g == "del-anchor":
        _anchor(d, "-")
    elif g == "convert-anchor":
        _anchor(d, "^")
    elif g == "path-select":
        _path(d, True)
    elif g == "direct-select":
        _path(d, False)
    elif g == "type-h":
        _type(d, False)
    elif g == "type-v":
        d.line([(9, 5), (9, 21)], fill=INK, width=3)
        d.line([(9, 5), (17, 5)], fill=INK, width=2)
        d.line([(17, 5), (17, 12)], fill=INK, width=2)
    elif g == "type-h-mask":
        _type(d, True)
    elif g == "shape-rect":
        d.rectangle([4, 6, 22, 20], outline=INK, fill=(238, 238, 238))
    elif g == "shape-round":
        d.rounded_rectangle([4, 6, 22, 20], radius=5, outline=INK, fill=(238, 238, 238))
    elif g == "shape-ellipse":
        d.ellipse([4, 7, 22, 19], outline=INK, fill=(238, 238, 238))
    elif g == "shape-polygon":
        d.polygon([(13, 4), (22, 13), (13, 22), (4, 13)], outline=INK, fill=(238, 238, 238))
    elif g == "shape-line":
        d.line([(4, 20), (21, 6)], fill=INK, width=3)
    elif g == "shape-custom":
        d.polygon([(13, 4), (16, 11), (23, 12), (17, 16), (19, 23),
                   (13, 18), (7, 23), (9, 16), (3, 12), (10, 11)],
                  outline=INK, fill=(238, 238, 238))
    elif g == "type-v-mask":
        _dash_rect(d, (3, 5, 23, 21))
        d.line([(13, 9), (13, 20)], fill=INK, width=3)
        d.line([(9, 9), (17, 9)], fill=INK, width=2)
    elif g.startswith("3d"):
        _cube(d)
    elif g == "hand":
        _hand(d)
    elif g == "zoom-in":
        _zoom(d, True)
    elif g == "zoom-out":
        _zoom(d, False)
    else:
        d.rectangle([6, 6, 20, 20], outline=INK)

    if active:
        bg = Image.new("RGBA", (S, S), (198, 218, 245, 255))
        bg.alpha_composite(im)
        im = bg
    return im


# ---------------------------------------------------------------- 工具表
# kind 决定画布行为：move / rect / ellipse / lasso / brush / stamp / eraser /
#                   hand / zoom / dropper / none

GROUPS = [
    [dict(id="move", cn="移动工具", key="v", glyph="move", kind="move",
          tip="移动图层/选区内的像素")],
    [dict(id="marquee", cn="矩形选框工具", key="m", glyph="marquee", kind="rect",
          tip="拖出矩形选区，Shift 正方形"),
     dict(id="ellipse-marquee", cn="椭圆选框工具", key="m", glyph="ellipse-marquee", kind="ellipse",
          tip="拖出椭圆选区"),
     dict(id="marquee-row", cn="单行选框工具", key="m", glyph="marquee-line", kind="row",
          tip="一行像素高、通栏宽的选区（单击即建，可拖动移位）"),
     dict(id="marquee-col", cn="单列选框工具", key="m", glyph="marquee-col", kind="col",
          tip="一列像素宽、通栏高的选区（单击即建，可拖动移位）")],
    [dict(id="lasso", cn="套索工具", key="l", glyph="lasso", kind="lasso",
          tip="按住拖出自由选区"),
     dict(id="poly-lasso", cn="多边形套索工具", key="l", glyph="poly-lasso", kind="poly",
          tip="逐点单击，回到起点闭合"),
     dict(id="magnetic-lasso", cn="磁性套索工具", key="l", glyph="magnet", kind="lasso",
          tip="沿边缘吸附的套索（当前按套索处理）")],
    [dict(id="object-select", cn="对象选择工具", key="w", glyph="object-select", kind="none",
          tip="框选对象自动建选区"),
     dict(id="quick-select", cn="快速选择工具", key="w", glyph="quick-select", kind="none",
          tip="画笔式加选"),
     dict(id="magic-wand", cn="魔棒工具", key="w", glyph="magic", kind="none",
          tip="按颜色容差取选区")],
    [dict(id="crop", cn="裁剪工具", key="c", glyph="crop", kind="crop",
          tip="拖框后回车裁剪画布"),
     dict(id="perspective-crop", cn="透视裁剪工具", key="c", glyph="perspective-crop", kind="none",
          tip="四角定位后拉正"),
     dict(id="slice", cn="切片工具", key="c", glyph="slice", kind="none",
          tip="切片存储用"),
     dict(id="slice-select", cn="切片选择工具", key="c", glyph="slice-select", kind="none",
          tip="选择已有切片")],
    [dict(id="frame", cn="图框工具", key="k", glyph="frame", kind="none",
          tip="把图片装进图框占位符")],
    [dict(id="dropper", cn="吸管工具", key="i", glyph="dropper", kind="dropper",
          tip="取画布颜色为前景色，Alt 取背景色"),
     dict(id="3d-dropper", cn="3D 材质吸管工具", key="i", glyph="dropper", kind="none",
          tip="取 3D 材质"),
     dict(id="sampler", cn="颜色取样器工具", key="i", glyph="sampler", kind="none",
          tip="取色点读数"),
     dict(id="ruler", cn="标尺工具", key="i", glyph="ruler", kind="none",
          tip="量距离角度"),
     dict(id="note", cn="注释工具", key="i", glyph="note", kind="none",
          tip="在图上写备注"),
     dict(id="count", cn="计数工具", key="i", glyph="count", kind="none",
          tip="点一个数一个")],
    [dict(id="spot-heal", cn="污点修复画笔工具", key="j", glyph="bandage", kind="none",
          tip="点掉小脏点"),
     dict(id="heal", cn="修复画笔工具", key="j", glyph="healing", kind="none",
          tip="Alt 取样后修补"),
     dict(id="patch", cn="修补工具", key="j", glyph="patch", kind="none",
          tip="圈选后拖去借纹理"),
     dict(id="content-move", cn="内容感知移动工具", key="j", glyph="patch", kind="none",
          tip="移动对象并补背景"),
     dict(id="red-eye", cn="红眼工具", key="j", glyph="red-eye", kind="none",
          tip="去红眼")],
    [dict(id="brush", cn="画笔工具", key="b", glyph="brush", kind="brush",
          tip="用画笔预设落笔"),
     dict(id="pencil", cn="铅笔工具", key="b", glyph="pencil", kind="brush",
          tip="硬边铅笔"),
     dict(id="color-replace", cn="颜色替换工具", key="b", glyph="color-replace", kind="brush",
          tip="只换色不改明暗"),
     dict(id="mixer", cn="混合画笔工具", key="b", glyph="mixer", kind="brush",
          tip="沿笔画混色")],
    [dict(id="clone-stamp", cn="仿制图章工具", key="s", glyph="stamp", kind="stamp",
          tip="Alt 取样后复制"),
     dict(id="pattern-stamp", cn="图案图章工具", key="s", glyph="pattern-stamp", kind="stamp",
          tip="用图案落笔")],
    [dict(id="history-brush", cn="历史记录画笔工具", key="y", glyph="history", kind="none",
          tip="把局部刷回历史状态"),
     dict(id="art-history", cn="历史记录艺术画笔工具", key="y", glyph="art-history", kind="none",
          tip="带风格的还原")],
    [dict(id="eraser", cn="橡皮擦工具", key="e", glyph="eraser", kind="eraser",
          tip="擦成透明，按画笔大小"),
     dict(id="bg-eraser", cn="背景橡皮擦工具", key="e", glyph="bg-eraser", kind="eraser",
          tip="只擦背景色"),
     dict(id="magic-eraser", cn="魔术橡皮擦工具", key="e", glyph="magic-eraser", kind="none",
          tip="点一下清同色区")],
    [dict(id="gradient", cn="渐变工具", key="g", glyph="gradient", kind="gradient",
          tip="拉线性/径向渐变"),
     dict(id="bucket", cn="油漆桶工具", key="g", glyph="bucket", kind="none",
          tip="按容差填色或图案"),
     dict(id="3d-drop", cn="3D 材质拖放工具", key="g", glyph="bucket", kind="none",
          tip="把材质拖到 3D 面")],
    [dict(id="blur", cn="模糊工具", key="r", glyph="blur", kind="none",
          tip="局部虚化"),
     dict(id="sharpen", cn="锐化工具", key="r", glyph="sharpen", kind="none",
          tip="局部加锐"),
     dict(id="smudge", cn="涂抹工具", key="r", glyph="smudge", kind="none",
          tip="把颜色拖开")],
    [dict(id="dodge", cn="减淡工具", key="o", glyph="dodge", kind="none",
          tip="提亮局部"),
     dict(id="burn", cn="加深工具", key="o", glyph="burn", kind="none",
          tip="压暗局部"),
     dict(id="sponge", cn="海绵工具", key="o", glyph="sponge", kind="none",
          tip="增减饱和度")],
    [dict(id="pen", cn="钢笔工具", key="p", glyph="pen", kind="none",
          tip="画路径"),
     dict(id="free-pen", cn="自由钢笔工具", key="p", glyph="free-pen", kind="none",
          tip="手绘路径"),
     dict(id="curve-pen", cn="弯度钢笔工具", key="p", glyph="curve-pen", kind="none",
          tip="点出平滑曲线"),
     dict(id="add-anchor", cn="添加锚点工具", key="p", glyph="add-anchor", kind="none",
          tip="路径上加锚点"),
     dict(id="del-anchor", cn="删除锚点工具", key="p", glyph="del-anchor", kind="none",
          tip="路径上删锚点"),
     dict(id="convert-anchor", cn="转换点工具", key="p", glyph="convert-anchor", kind="none",
          tip="直线点/平滑点互换")],
    [dict(id="type-h", cn="横排文字工具", key="t", glyph="type-h", kind="none",
          tip="横向打字"),
     dict(id="type-v", cn="直排文字工具", key="t", glyph="type-v", kind="none",
          tip="竖排打字"),
     dict(id="type-h-mask", cn="横排文字蒙版工具", key="t", glyph="type-h-mask", kind="none",
          tip="打字出选区"),
     dict(id="type-v-mask", cn="直排文字蒙版工具", key="t", glyph="type-v-mask", kind="none",
          tip="竖排出选区")],
    [dict(id="path-select", cn="路径选择工具", key="a", glyph="path-select", kind="none",
          tip="整条选路径"),
     dict(id="direct-select", cn="直接选择工具", key="a", glyph="direct-select", kind="none",
          tip="选锚点拖方向线")],
    [dict(id="shape-rect", cn="矩形工具", key="u", glyph="shape-rect", kind="none",
          tip="拖出矩形形状，Shift 正方形"),
     dict(id="shape-round", cn="圆角矩形工具", key="u", glyph="shape-round", kind="none",
          tip="拖出圆角矩形"),
     dict(id="shape-ellipse", cn="椭圆工具", key="u", glyph="shape-ellipse", kind="none",
          tip="拖出椭圆形状"),
     dict(id="shape-polygon", cn="多边形工具", key="u", glyph="shape-polygon", kind="none",
          tip="拖出多边形"),
     dict(id="shape-line", cn="直线工具", key="u", glyph="shape-line", kind="none",
          tip="拖出直线"),
     dict(id="shape-custom", cn="自定形状工具", key="u", glyph="shape-custom", kind="none",
          tip="套自定形状")],
    [dict(id="3d-rotate", cn="3D 旋转工具", key="", glyph="3d-rotate", kind="none",
          tip="转 3D 模型"),
     dict(id="3d-scroll", cn="3D 滚动工具", key="", glyph="3d-scroll", kind="none",
          tip="滚动 3D 场景"),
     dict(id="3d-pan", cn="3D 平移工具", key="", glyph="3d-pan", kind="none",
          tip="平移 3D 场景"),
     dict(id="3d-orbit", cn="3D 环绕工具", key="", glyph="3d-orbit", kind="none",
          tip="绕主体环绕")],
    [dict(id="hand", cn="抓手工具", key="h", glyph="hand", kind="hand",
          tip="拖动画布，空格也一样")],
    [dict(id="zoom", cn="缩放工具", key="z", glyph="zoom-in", kind="zoom",
          tip="点一下放大，Alt 缩小")],
]


# 原先 46 个占位工具都是 kind="none"，这里统一升到 psdtoolkit 里真正的内核名，
# 六个“退化”工具（磁性套索/铅笔/颜色替换/混合画笔/图案图章/背景橡皮）也一起拆开。
_KIND_UPGRADE = {
    "object-select": "object-select", "quick-select": "quick-select", "magic-wand": "wand",
    "magnetic-lasso": "magnetic-lasso",
    "perspective-crop": "persp-crop", "slice": "slice", "slice-select": "slice-select",
    "frame": "frame",
    "3d-dropper": "sdropper", "sampler": "sampler", "ruler": "ruler",
    "note": "note", "count": "count",
    "spot-heal": "spot-heal", "heal": "heal", "patch": "patch",
    "content-move": "content-move", "red-eye": "red-eye",
    "history-brush": "history-brush", "art-history": "art-history",
    "magic-eraser": "magic-eraser", "bg-eraser": "bg-eraser",
    "bucket": "bucket", "3d-drop": "mat-drop",
    "pencil": "pencil", "pattern-stamp": "pattern-stamp",
    "color-replace": "color-replace", "mixer": "mixer",
    "blur": "blur", "sharpen": "sharpen", "smudge": "smudge",
    "dodge": "dodge", "burn": "burn", "sponge": "sponge",
    "pen": "pen", "free-pen": "free-pen", "curve-pen": "curve-pen",
    "add-anchor": "add-anchor", "del-anchor": "del-anchor",
    "convert-anchor": "convert-anchor",
    "path-select": "path-select", "direct-select": "direct-select",
    "shape-rect": "shape-rect", "shape-round": "shape-round",
    "shape-ellipse": "shape-ellipse", "shape-polygon": "shape-polygon",
    "shape-line": "shape-line", "shape-custom": "shape-custom",
    "3d-rotate": "3d-rotate", "3d-scroll": "3d-scroll",
    "3d-pan": "3d-pan", "3d-orbit": "3d-orbit",
}

for _grp in GROUPS:
    for _t in _grp:
        if _t["id"] in _KIND_UPGRADE:
            _t["kind"] = _KIND_UPGRADE[_t["id"]]
        _t.setdefault("builtin", False)

# 工具箱结构自检：不允许还有 kind="none"（文字四个走 psdtoolkit.start_text，单独标出来）
for _grp in GROUPS:
    for _t in _grp:
        if _t["kind"] == "none":
            _t["kind"] = "type"


# ---------------------------------------------------------------- 面板

class ToolBox(ttk.Frame):
    TILE = 30

    def __init__(self, host, parent=None):
        super().__init__(parent or host, padding=(4, 4))
        self.host = host
        self.groups = GROUPS
        self.gid_index = {i: 0 for i in range(len(self.groups))}
        self.gid_of_tool = {}
        for gi, grp in enumerate(self.groups):
            for t in grp:
                self.gid_of_tool[t["id"]] = gi
        self.current_gid = 0
        self._imgs = {}
        self._tiles = {}
        self._build()
        self._select(0, 0, notify=False)
        self.bind_hotkeys()

    # -- 布局
    def _build(self):
        self.title = ttk.Label(self, text="工具", anchor="center")
        self.title.pack(fill="x", pady=(0, 2))

        grid = ttk.Frame(self)
        grid.pack()
        for gi, grp in enumerate(self.groups):
            r, c = divmod(gi, 2)
            cv = tk.Canvas(grid, width=self.TILE, height=self.TILE, highlightthickness=1,
                           highlightbackground="#cfcfcf", bg="#f2f2f2", cursor="hand2")
            cv.grid(row=r, column=c, padx=1, pady=1)
            cv.bind("<Button-1>", lambda e, gi=gi: self._click(gi))
            cv.bind("<Enter>", lambda e, gi=gi: self._hover(gi))
            cv.bind("<Leave>", lambda e: self._unhover())
            self._tiles[gi] = cv
            self._paint_tile(gi)

        # 前景/背景色
        col = ttk.Frame(self)
        col.pack(pady=(6, 0))
        self.cv_color = tk.Canvas(col, width=44, height=44, highlightthickness=0, bg="#f2f2f2")
        self.cv_color.pack()
        self.cv_color.bind("<Button-1>", self._pick_fg)
        self.cv_color.bind("<Button-3>", self._pick_bg)

        row = ttk.Frame(self)
        row.pack(pady=2)
        self.cv_default = self._mini(row, "\u25a3", self._default_colors, "默认黑白 (D)")
        self.cv_swap = self._mini(row, "\u21c4", self._swap_colors, "交换前景/背景 (X)")

        # 快速蒙版 / 屏幕模式
        tk.Frame(self, bg="#A8A8A8", height=1).pack(fill="x", pady=(5, 5))
        qrow = ttk.Frame(self)
        qrow.pack(pady=(0, 2))
        self.cv_mask = tk.Canvas(qrow, width=26, height=26, bg="#f2f2f2", highlightthickness=1,
                                highlightbackground="#cfcfcf", cursor="hand2")
        self.cv_mask.pack(side="left", padx=2)
        self.cv_mask.bind("<Button-1>", lambda e: self._quick_mask())
        self.cv_mask.bind("<Enter>", lambda e: self.host.status(
            "以快速蒙版模式编辑 (Q)：把选区存成临时通道再落笔"))
        self.cv_screen = tk.Canvas(qrow, width=26, height=26, bg="#f2f2f2", highlightthickness=1,
                                   highlightbackground="#cfcfcf", cursor="hand2")
        self.cv_screen.pack(side="left", padx=2)
        self.cv_screen.bind("<Button-1>", lambda e: self._screen_mode())
        self.cv_screen.bind("<Enter>", lambda e: self.host.status(
            "屏幕模式：标准屏幕 / 带菜单全屏 / 全屏 (F)"))
        self._paint_mask()
        self._paint_screen()

        self.lbl_now = ttk.Label(self, text="", wraplength=66, anchor="center",
                                 font=("", 8), foreground="#555")
        self.lbl_now.pack(fill="x", pady=(4, 0))
        self.refresh_colors()

    def _paint_mask(self):
        im = Image.new("RGBA", (26, 26), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.rounded_rectangle([3, 4, 22, 21], radius=4, outline=INK)
        toggle = getattr(self, "mask_on", False)
        d.ellipse([8, 9, 17, 18], outline=(ACC if toggle else INK), width=2)
        for i in range(6):
            import math
            a = math.pi * i / 3
            x, y = 12.5 + 4.5 * math.cos(a), 13.5 + 4.5 * math.sin(a)
            d.ellipse([x - 1, y - 1, x + 1, y + 1], fill=(ACC if toggle else INK))
        ph = ImageTk.PhotoImage(im)
        self._mask_ph = ph
        self.cv_mask.delete("all")
        self.cv_mask.create_image(13, 13, image=ph)

    def _paint_screen(self):
        mode = getattr(self, "screen_mode", 0)      # 0 标准 / 1 带菜单全屏 / 2 全屏
        im = Image.new("RGBA", (26, 26), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.rectangle([3, 5, 22, 20], outline=INK, width=2)
        d.line([(9, 23), (17, 23)], fill=INK, width=2)
        if mode == 0:
            d.line([(5, 9), (20, 9)], fill=ACC, width=2)
            d.rectangle([5, 11, 20, 18], outline=(200, 200, 200))
        elif mode == 1:
            d.line([(5, 9), (20, 9)], fill=ACC, width=2)
        else:
            d.rectangle([5, 7, 20, 18], fill=ACC)
        ph = ImageTk.PhotoImage(im)
        self._screen_ph = ph
        self.cv_screen.delete("all")
        self.cv_screen.create_image(13, 13, image=ph)

    def _screen_mode(self):
        self.screen_mode = (getattr(self, "screen_mode", 0) + 1) % 3
        self._paint_screen()
        self.host.status(["标准屏幕模式", "带菜单栏的全屏模式", "全屏模式"][self.screen_mode])

    def _mini(self, parent, text, cmd, tip):
        c = tk.Canvas(parent, width=18, height=18, bg="#f2f2f2", highlightthickness=0,
                      cursor="hand2")
        c.pack(side="left", padx=2)
        c.create_text(9, 8, text=text, fill="#333", font=("", 9))
        c.bind("<Button-1>", lambda e: cmd())
        c.bind("<Enter>", lambda e: self.host.status(tip))
        return c

    def _paint_tile(self, gi):
        tile = self._tiles[gi]
        tool = self.groups[gi][self.gid_index[gi]]
        im = glyph_image(tool["glyph"], active=(gi == self.current_gid))
        ph = ImageTk.PhotoImage(im)
        self._imgs[(gi, self.gid_index[gi])] = ph
        tile.delete("all")
        tile.create_image(self.TILE // 2, self.TILE // 2, image=ph)
        if len(self.groups[gi]) > 1:          # 右下小三角，表示同组还有别的
            tile.create_polygon(self.TILE - 2, self.TILE - 2, self.TILE - 7, self.TILE - 2,
                                self.TILE - 2, self.TILE - 7, fill="#666", outline="")
        if gi == self.current_gid:
            bg = "#3A5A8C" if DARK else "#dbe7fb"
        else:
            bg = "#2D2D30" if DARK else "#f2f2f2"
        tile.configure(highlightbackground="#5b8fd6" if gi == self.current_gid else ("#4A4A4A" if DARK else "#cfcfcf"),
                       highlightthickness=2 if gi == self.current_gid else 1,
                       bg=bg)

    def repaint_all(self):
        """换肤后把每个格子的图标按新墨色重画一遍。"""
        for gi in list(getattr(self, "_tiles", {})):
            try:
                self._paint_tile(gi)
            except Exception:
                pass

    # -- 选中
    def _click(self, gi):
        idx = self.gid_index[gi]
        if gi == self.current_gid:           # 同组再点就换下一个（PS 行为）
            idx = (idx + 1) % len(self.groups[gi])
            self.gid_index[gi] = idx
        else:
            self.gid_index[gi] = idx
        self._select(gi, self.gid_index[gi])

    def _select(self, gi, idx, notify=True):
        old = self.current_gid
        self.current_gid = gi
        self.gid_index[gi] = idx
        self._paint_tile(old)
        self._paint_tile(gi)
        tool = self.current_tool()
        self.lbl_now.configure(text=tool["cn"].replace("工具", ""))
        if notify:
            self._apply(tool)

    def _hover(self, gi):
        names = " / ".join(t["cn"] for t in self.groups[gi])
        key = self.groups[gi][0].get("key") or ""
        self.host.status(f"{names}" + (f"（快捷键 {key.upper()}）" if key else ""))

    def _unhover(self):
        pass

    def current_tool(self):
        return self.groups[self.current_gid][self.gid_index[self.current_gid]]

    def _apply(self, tool):
        """把当前工具下发到所有文档标签，然后重画选项栏（顺序不能反）。"""
        for tab in getattr(self.host, "docs", []):
            if hasattr(tab, "set_tool"):
                tab.set_tool(tool)
        fn = getattr(self.host, "refresh_options", None)   # 必须是切完之后再刷
        if fn:
            fn()
        ctx = getattr(self.host, "sync_context_tab", None)  # 文字工具 → 图形工具组跟着出现
        if ctx:
            try:
                ctx(None)
            except Exception:
                pass
        self.host.status(f"当前工具：{tool['cn']}　{tool.get('tip','')}")

    def select_by_id(self, tid):
        for gi, grp in enumerate(self.groups):
            for idx, t in enumerate(grp):
                if t["id"] == tid:
                    self._select(gi, idx)
                    return

    def cycle_key(self, key):
        """快捷键：不在本组就跳到本组第 0 个，在本组就换下一个。"""
        for gi, grp in enumerate(self.groups):
            if grp[0].get("key") == key:
                if gi == self.current_gid:
                    self._select(gi, (self.gid_index[gi] + 1) % len(grp))
                else:
                    self._select(gi, 0)
                return True
        return False

    def bind_hotkeys(self):
        keys = {}
        for grp in self.groups:
            k = grp[0].get("key")
            if k:
                keys[k] = True
        for k in keys:
            for seq in (k, k.upper()):
                try:
                    self.host.bind(f"<Key-{seq}>", self._on_key)
                except Exception:
                    pass
        for seq, fn in (("<Key-d>", self._default_colors), ("<Key-D>", self._default_colors),
                        ("<Key-x>", self._swap_colors), ("<Key-X>", self._swap_colors),
                        ("<Key-q>", self._quick_mask), ("<Key-Q>", self._quick_mask)):
            try:
                self.host.bind(seq, fn)
            except Exception:
                pass

    def _typing(self):
        try:
            w = self.host.focus_get()
            return isinstance(w, (tk.Entry, ttk.Entry, tk.Text, ttk.Combobox))
        except Exception:
            return False

    def _on_key(self, e):
        if self._typing():
            return
        if e.state & 0x000C:      # Ctrl(4) / Alt(8) 组合键交给菜单与全局快捷键，别被工具字母抢走
            return
        k = e.keysym.lower()
        if len(k) == 1 and self.cycle_key(k):
            return "break"

    # -- 颜色
    def _pick_fg(self, _e=None):
        c = colorchooser.askcolor(color=self.host.fg_hex, parent=self.host, title="设置前景色")
        if c and c[1]:
            self.host.fg_hex = c[1]
            self.host.refresh_swatches()
            self.refresh_colors()
            self.host.status(f"前景色 {c[1]}")

    def _pick_bg(self, _e=None):
        c = colorchooser.askcolor(color=self.host.bg_hex, parent=self.host, title="设置背景色")
        if c and c[1]:
            self.host.bg_hex = c[1]
            self.host.refresh_swatches()
            self.refresh_colors()
            self.host.status(f"背景色 {c[1]}")

    def _default_colors(self, _e=None):
        self.host.fg_hex, self.host.bg_hex = "#000000", "#FFFFFF"
        self.host.refresh_swatches()
        self.refresh_colors()
        self.host.status("已恢复默认前景黑 / 背景白")

    def _swap_colors(self, _e=None):
        self.host.fg_hex, self.host.bg_hex = self.host.bg_hex, self.host.fg_hex
        self.host.refresh_swatches()
        self.refresh_colors()
        self.host.status("已交换前景/背景色")

    def refresh_colors(self):
        cv = self.cv_color
        cv.delete("all")
        cv.create_rectangle(2, 2, 30, 30, fill=self.host.bg_hex, outline="#666")
        cv.create_rectangle(12, 12, 42, 42, fill=self.host.fg_hex, outline="#666")
        cv.create_text(6, 6, text="", fill="#000")

    def _quick_mask(self):
        self.mask_on = not getattr(self, "mask_on", False)
        self._paint_mask()
        if self.mask_on:
            tabs = [t for t in getattr(self.host, "docs", [])]
            has_sel = any(getattr(t, "sel", None) or getattr(t, "selarr", None) is not None
                          for t in tabs)
            self.host.status("快速蒙版：已进入蒙版编辑" + ("（当前选区已转为蒙版）" if has_sel
                            else "（还没有选区，先画个选区再进来）"))
            if has_sel:
                for t in tabs:
                    if hasattr(t, "render"):
                        t.render()
        else:
            self.host.status("快速蒙版：已退出，回到标准编辑")

    def switch_mask_icon(self, on=False):
        self.mask_on = bool(on)
        self._paint_mask()
