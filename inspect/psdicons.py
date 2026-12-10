#!/usr/bin/env python3
"""psdicons —— 功能区别用的单色线条图标（PIL 画，Tk 直接吃）

Word 的 ribbon 按钮一律带图标：主按钮是大图标（图标上、文字下），
其余是小图标（图标左、文字右）。这里做一套同风格的线条图标，
按菜单项名字猜语义，猜不到的给一个中性圆点。
"""
import os

from PIL import Image, ImageDraw
from tkinter import PhotoImage

BG = "#F3F2F1"          # 仅作历史参数保留；图标现在是透明底，底色由控件决定
INK = "#1F1F1F"
ACCENT = "#2B579A"
MUTED = "#A19F9D"
TAG = "light"           # 缓存/文件名用的主题标记


def set_theme(dark=False):
    """深色皮肤：换线条/强调色，并清掉所有已生成的图标缓存。"""
    global INK, ACCENT, MUTED, TAG
    INK = "#E8E8E8" if dark else "#1F1F1F"
    ACCENT = "#4CC2FF" if dark else "#2B579A"
    MUTED = "#9A9A9A" if dark else "#A19F9D"
    TAG = "dark" if dark else "light"
    _OLD.extend(_CACHE.values())
    _CACHE.clear()


def ink_hex():
    return INK

BIG = 56
SMALL = 28

_CACHE = {}
_OLD = []           # 换肤时把旧 PhotoImage 留住，别让 Tk 把还在用的图片名回收掉
_DIR = None


def _dir():
    global _DIR
    if _DIR is None:
        base = os.environ.get("TMPDIR") or os.path.expanduser("~/.psdicons")
        try:
            os.makedirs(base, exist_ok=True)
        except Exception:
            base = os.path.expanduser(".")
        _DIR = base
    return _DIR


# -- 关键词 → 图标语义
RULES = (
    ("撤销", "undo"), ("重做", "redo"), ("历史记录", "history"), ("历史", "history"),
    ("格式刷", "formatbrush"),
    ("剪切", "cut"), ("复制", "copy"), ("拷贝", "copy"), ("粘贴", "paste"),
    ("清除", "eraser"), ("删除", "eraser"), ("清理", "eraser"),
    ("填充", "fill"), ("描边", "pen"), ("图案", "pattern"), ("预设", "swatch"),
    ("变换", "transform"), ("旋转", "rotate"), ("翻转", "flip"),
    ("交换", "swap"), ("恢复默认", "default"),
    ("前景色", "fg"), ("背景色", "bg"),
    ("首选项", "gear"), ("键盘", "keyboard"),
    ("放大", "zoomin"), ("缩小", "zoomout"), ("缩放", "zoom"),
    ("标尺", "ruler"), ("网格", "grid"), ("参考线", "guide"),
    ("左对齐", "alignleft"), ("右对齐", "alignr"), ("居中", "alignc"),
    ("字体颜色", "colorA"), ("文字颜色", "colorA"), ("字号", "fontsize"), ("字体", "font"),
    ("加粗", "bold"), ("斜体", "italic"), ("下划线", "underline"),
    ("轮廓", "outline"), ("阴影", "shadow"), ("环绕", "wrap"), ("效果", "effects"),
    ("对齐", "align"),
    ("屏幕", "monitor"),
    ("新建", "new"), ("打开", "open"), ("保存", "save"), ("打印", "print"),
    ("导入", "import"), ("导出", "export"),
    ("图层", "layers"), ("选区", "select"), ("选择", "select"),
    ("滤镜", "filter"), ("工具", "tool"), ("窗口", "window"),
    ("图像", "image"), ("模式", "image"), ("调整", "slider"),
    ("全部保存", "save"), ("全部", "selectall"), ("反选", "invert"),
    ("色彩范围", "eyedropper"), ("扩大选取", "selectplus"), ("选取相似", "selectsim"),
    ("相似", "selectsim"), ("合并", "merge"), ("向下合并", "merge"),
    ("不透明度", "opacity"), ("透明度", "opacity"), ("锁定", "lock"),
    ("混合模式", "blend"), ("100%", "percent"), ("200%", "percent"), ("%", "percent"),
    ("自动", "magic"), ("画布", "canvas"), ("裁剪", "crop"), ("裁切", "crop"),
    ("显示", "eye"), ("计算", "calc"), ("变量", "var"), ("数据", "data"),
)


def kind_of(label):
    for word, kind in RULES:
        if word in label:
            return kind
    return "dot"


def icon(label, size=SMALL, bg=None):
    return icon_kind(kind_of(label), size, bg)


def icon_kind(kind, size=SMALL, bg=None):
    key = (kind, size, TAG, bg)
    if key in _CACHE:
        return _CACHE[key]
    im = _draw(kind, size)
    if bg:      # 给 Button 用的要实底：Tk 的 Button 不合成 alpha，透明图会画不出来
        base = Image.new("RGB", im.size, bg)
        base.paste(im, (0, 0), im)
        im = base
    path = os.path.join(_dir(), f"psdic_{kind}_{size}_{TAG}_{(bg or 'none').lstrip('#')}.png")
    try:
        im.save(path)
        ph = PhotoImage(file=path)
    except Exception:
        ph = None
    _CACHE[key] = ph
    return ph


# -- 绘制
SS = 6          # 超采样倍数：先画大图再 LANCZOS 缩回，边缘才干净


def _bez(p0, p1, p2, p3, n=64):
    """三次贝塞尔采样点。"""
    out = []
    for i in range(n + 1):
        t = i / float(n)
        u = 1 - t
        out.append((u*u*u*p0[0] + 3*u*u*t*p1[0] + 3*u*t*t*p2[0] + t*t*t*p3[0],
                    u*u*u*p0[1] + 3*u*u*t*p1[1] + 3*u*t*t*p2[1] + t*t*t*p3[1]))
    return out


def _stroke(d, pts, w, fill):
    """圆头线条：逐段画线 + 两端补圆。"""
    r = w / 2.0
    for i in range(len(pts) - 1):
        d.line([pts[i], pts[i + 1]], fill=fill, width=max(1, int(round(w))))
    for pt in (pts[0], pts[-1]):
        d.ellipse([pt[0] - r, pt[1] - r, pt[0] + r, pt[1] + r], fill=fill)


def _ring(d, cx, cy, r, a0, a1, w, fill, n=72):
    pts = [(cx + r * __import__("math").cos(__import__("math").radians(a0 + (a1 - a0) * i / float(n))),
            cy - r * __import__("math").sin(__import__("math").radians(a0 + (a1 - a0) * i / float(n))))
           for i in range(n + 1)]
    _stroke(d, pts, w, fill)


def _head(d, tip, dxy, w, fill, wing=4.8):
    """箭头三角：tip 为尖，dxy 为指向单位向量。"""
    import math
    dx, dy = dxy
    L = math.hypot(dx, dy) or 1.0
    dx, dy = dx / L, dy / L
    bx, by = tip[0] - dx * w, tip[1] - dy * w
    px, py = -dy, dx
    d.polygon([tuple(tip), (bx + px * wing, by + py * wing),
               (bx - px * wing, by - py * wing)], fill=fill)


def _draw(kind, sz, bg=None):
    im = Image.new("RGBA", (sz * SS, sz * SS), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    k = sz * SS / 44.0
    def S(*vals):
        return [v * k for v in vals]
    w = max(1, int(round(2.2 * k)))
    ink, acc = INK, ACCENT

    if kind in ("undo", "redo"):
        # 一条回旋的弧：右下起笔 → 顶部 → 左下收，收笔处挂蓝箭头
        p0, p1, p2, p3 = (33.2, 33.6), (34.4, 12.4), (15.2, 8.2), (9.2, 18.8)
        pts = _bez(tuple(v * k for v in p0), tuple(v * k for v in p1),
                   tuple(v * k for v in p2), tuple(v * k for v in p3))
        lw = 2.4 * k
        cut = pts[:-5]                       # 线尾留空，给箭头腾位，避免叠成黑块
        _stroke(d, cut, lw, ink)
        tail, tipv = cut[-3], pts[-1]
        dx, dy = tipv[0] - tail[0], tipv[1] - tail[1]
        _head(d, (tipv[0] + dx * 0.8, tipv[1] + dy * 0.8), (dx, dy),
              max(7.4 * k, 3.6), acc, max(3.3 * k, 2.0))
        if kind == "redo":
            im = im.transpose(Image.FLIP_LEFT_RIGHT)
    elif kind == "history":
        _ring(d, 22 * k, 22 * k, 12.4 * k, 84, 372, 2.4 * k, ink)
        # 12 点位置的小箭头（时间倒回）
        _head(d, (20.6 * k, 5.6 * k), (-0.30, -1.0), 6.4 * k, acc, 3.2 * k)
        _stroke(d, [(22 * k, 22 * k), (22 * k, 13.6 * k)], 2.0 * k, ink)
        _stroke(d, [(22 * k, 22 * k), (28.6 * k, 26.0 * k)], 2.0 * k, ink)
        d.ellipse([21.4 * k, 21.4 * k, 22.6 * k, 22.6 * k], fill=ink)
    elif kind == "formatbrush":
        # 斜 45° 的刷头 + 细柄，右下角一排虚线表示“把格式刷过去”
        d.polygon([(8.6 * k, 33.6 * k), (15.2 * k, 40.2 * k),
                   (25.6 * k, 29.8 * k), (19.0 * k, 23.2 * k)], fill=ink)
        _stroke(d, [(12.6 * k, 31.2 * k), (16.6 * k, 35.2 * k)], 1.5 * k, (0, 0, 0, 0))
        _stroke(d, [(15.8 * k, 27.4 * k), (19.2 * k, 30.8 * k)], 1.5 * k, (0, 0, 0, 0))
        d.polygon([(20.0 * k, 24.0 * k), (23.5 * k, 27.5 * k),
                   (35.2 * k, 15.8 * k), (31.7 * k, 12.3 * k)], fill=acc)
        for x in (22.6, 27.2, 31.8, 36.4):
            d.rectangle([x * k, 35.6 * k, (x + 2.8) * k, 37.4 * k], fill=ink)
    elif kind == "cut":
        d.line(S(14, 30, 30, 12), fill=ink, width=w)
        d.line(S(30, 30, 14, 12), fill=ink, width=w)
        d.ellipse(S(8, 26, 18, 36), outline=ink, width=w)
        d.ellipse(S(26, 26, 36, 36), outline=ink, width=w)
    elif kind == "copy":
        d.rectangle(S(9, 9, 29, 31), outline=ink, width=w)
        d.rectangle(S(16, 15, 36, 37), outline=ink, width=w)
    elif kind == "paste":
        d.rectangle(S(10, 12, 34, 38), outline=ink, width=w)
        d.rectangle(S(17, 6, 27, 14), fill=acc)
        d.line(S(15, 20, 29, 20), fill=ink, width=w)
        d.line(S(15, 27, 29, 27), fill=ink, width=w)
    elif kind == "eraser":
        d.polygon([tuple(S(8, 28)), tuple(S(20, 12)), tuple(S(32, 20)), tuple(S(20, 36))],
                  outline=ink, fill=None)
        d.line(S(20, 12, 12, 24), fill=acc, width=w)
        d.line(S(6, 40, 38, 40), fill=MUTED, width=max(1, w - 1))
    elif kind == "fill":
        d.polygon([tuple(S(10, 22)), tuple(S(20, 14)), tuple(S(34, 28)), tuple(S(14, 36))],
                  outline=ink)
        d.ellipse(S(30, 8, 38, 16), fill=acc)
    elif kind == "pen":
        d.polygon([tuple(S(10, 34)), tuple(S(16, 20)), tuple(S(24, 28))], outline=ink)
        d.rectangle(S(8, 34, 34, 38), fill=acc)
    elif kind == "pattern":
        for gx in range(4):
            for gy in range(4):
                if (gx + gy) % 2 == 0:
                    d.rectangle(S(10 + gx * 6, 10 + gy * 6, 14 + gx * 6, 14 + gy * 6), fill=ink)
    elif kind == "transform":
        d.rectangle(S(12, 12, 32, 32), outline=ink, width=w)
        for x, y in ((10, 10), (30, 10), (10, 30), (30, 30)):
            d.rectangle(S(x, y, x + 4, y + 4), fill=acc)
    elif kind == "rotate":
        d.arc(S(8, 8, 36, 36), 20, 320, fill=ink, width=w)
        d.polygon([tuple(S(34, 10)), tuple(S(38, 20)), tuple(S(28, 20))], fill=ink)
    elif kind == "flip":
        d.line(S(22, 8, 22, 36), fill=acc, width=w)
        d.polygon([tuple(S(18, 12)), tuple(S(18, 32)), tuple(S(8, 32))], outline=ink)
        d.polygon([tuple(S(26, 12)), tuple(S(26, 32)), tuple(S(36, 32))], fill=ink)
    elif kind == "swap":
        d.line(S(10, 16, 34, 16), fill=ink, width=w)
        d.polygon([tuple(S(34, 12)), tuple(S(34, 20)), tuple(S(40, 16))], fill=ink)
        d.line(S(34, 30, 10, 30), fill=acc, width=w)
        d.polygon([tuple(S(10, 26)), tuple(S(10, 34)), tuple(S(4, 30))], fill=acc)
    elif kind == "default":
        d.rectangle(S(10, 10, 22, 22), fill=ink)
        d.rectangle(S(22, 22, 34, 34), outline=ink, width=w)
    elif kind == "fg":
        d.rectangle(S(9, 18, 27, 36), fill=ink)
        d.rectangle(S(18, 8, 36, 26), outline=acc, width=w)
    elif kind == "bg":
        d.rectangle(S(9, 18, 27, 36), outline=ink, width=w)
        d.rectangle(S(18, 8, 36, 26), fill=acc)
    elif kind == "swatch":
        for i, c in enumerate((ink, acc, "#C43E1C")):
            d.rectangle(S(8 + i * 10, 12, 16 + i * 10, 32), fill=c)
    elif kind == "gear":
        d.ellipse(S(14, 14, 30, 30), outline=ink, width=w)
        for dx, dy in ((0, -1), (0, 1), (-1, 0), (1, 0)):
            d.rectangle(S(19 + dx * 12, 19 + dy * 12, 25 + dx * 12, 25 + dy * 12), fill=ink)
    elif kind == "keyboard":
        d.rectangle(S(6, 14, 38, 32), outline=ink, width=w)
        for i in range(3):
            d.rectangle(S(10 + i * 8, 19, 14 + i * 8, 22), fill=acc)
        d.line(S(12, 27, 32, 27), fill=ink, width=w)
    elif kind in ("zoom", "zoomin", "zoomout"):
        d.ellipse(S(10, 10, 30, 30), outline=ink, width=w)
        d.line(S(28, 28, 38, 38), fill=ink, width=w)
        if kind != "zoomout":
            d.line(S(20, 15, 20, 25), fill=acc, width=w)
        if kind != "zoomin":
            d.line(S(15, 20, 25, 20), fill=acc, width=w)
    elif kind == "ruler":
        d.rectangle(S(6, 16, 38, 28), outline=ink, width=w)
        for i in range(4):
            d.line(S(12 + i * 7, 16, 12 + i * 7, 22), fill=ink, width=max(1, w - 1))
    elif kind == "grid":
        d.rectangle(S(8, 8, 36, 36), outline=ink, width=w)
        d.line(S(8, 22, 36, 22), fill=ink, width=max(1, w - 1))
        d.line(S(22, 8, 22, 36), fill=ink, width=max(1, w - 1))
    elif kind == "guide":
        for y in (14, 22, 30):
            for x in range(10, 36, 8):
                d.line(S(x, y, x + 5, y), fill=acc if y == 22 else ink, width=w)
    elif kind == "align":
        for i, L in enumerate((26, 34, 18)):
            d.rectangle(S(10, 12 + i * 9, 10 + L, 16 + i * 9), fill=ink if i != 1 else acc)
    elif kind == "monitor":
        d.rectangle(S(8, 10, 36, 30), outline=ink, width=w)
        d.line(S(22, 30, 22, 36), fill=ink, width=w)
        d.line(S(14, 36, 30, 36), fill=ink, width=w)
    elif kind == "new":
        d.rectangle(S(10, 8, 30, 36), outline=ink, width=w)
        d.polygon([tuple(S(30, 8)), tuple(S(38, 16)), tuple(S(30, 16))], fill=acc)
        d.line(S(20, 22, 20, 32), fill=acc, width=w)
        d.line(S(15, 27, 25, 27), fill=acc, width=w)
    elif kind == "open":
        d.polygon([tuple(S(6, 14)), tuple(S(17, 14)), tuple(S(21, 19)), tuple(S(22, 14)),
                   tuple(S(38, 14)), tuple(S(34, 34)), tuple(S(8, 34))], outline=ink)
        d.line(S(8, 20, 36, 20), fill=acc, width=max(1, w - 1))
    elif kind == "save":
        d.rectangle(S(8, 10, 36, 34), outline=ink, width=w)
        d.rectangle(S(14, 10, 30, 20), fill=acc)
        d.rectangle(S(12, 24, 32, 34), outline=ink, width=max(1, w - 1))
    elif kind == "print":
        d.rectangle(S(13, 8, 31, 18), outline=ink, width=max(1, w - 1))   # 进纸
        d.rectangle(S(8, 18, 36, 30), fill=acc)                            # 机身
        d.rectangle(S(13, 28, 31, 38), outline=ink, width=w)               # 出纸
        d.ellipse(S(29, 21, 33, 25), fill=BG)
    elif kind == "import":
        d.line(S(22, 8, 22, 26), fill=ink, width=w)
        d.polygon([tuple(S(16, 24)), tuple(S(28, 24)), tuple(S(22, 34))], fill=acc)
        d.line(S(10, 36, 34, 36), fill=ink, width=w)
    elif kind == "export":
        d.line(S(22, 34, 22, 16), fill=ink, width=w)
        d.polygon([tuple(S(16, 18)), tuple(S(28, 18)), tuple(S(22, 8))], fill=acc)
        d.line(S(10, 36, 34, 36), fill=ink, width=w)
    elif kind == "layers":
        for i in range(3):
            d.polygon([tuple(S(22, 10 + i * 10)), tuple(S(34, 16 + i * 10)),
                       tuple(S(22, 22 + i * 10)), tuple(S(10, 16 + i * 10))],
                      outline=ink if i != 2 else acc, width=w)
    elif kind == "select":
        for x in range(10, 34, 8):
            d.line(S(x, 10, x + 4, 10), fill=acc, width=w)
            d.line(S(x, 34, x + 4, 34), fill=acc, width=w)
        for y in range(10, 34, 8):
            d.line(S(10, y, 10, y + 4), fill=acc, width=w)
            d.line(S(34, y, 34, y + 4), fill=acc, width=w)
    elif kind == "filter":
        d.polygon([tuple(S(8, 10)), tuple(S(36, 10)), tuple(S(26, 24)), tuple(S(26, 36)),
                   tuple(S(18, 36)), tuple(S(18, 24))], outline=ink)
    elif kind == "tool":
        d.line(S(12, 34, 30, 12), fill=ink, width=w)
        d.ellipse(S(26, 6, 38, 18), outline=acc, width=w)
    elif kind == "window":
        d.rectangle(S(8, 10, 36, 34), outline=ink, width=w)
        d.rectangle(S(8, 10, 36, 17), fill=acc)
    elif kind == "image":
        d.rectangle(S(8, 12, 36, 34), outline=ink, width=w)
        d.polygon([tuple(S(12, 30)), tuple(S(21, 18)), tuple(S(30, 30))], fill=acc)
        d.ellipse(S(26, 16, 31, 21), fill=ink)
    elif kind == "slider":
        d.line(S(8, 22, 36, 22), fill=ink, width=w)
        d.rectangle(S(18, 15, 24, 29), fill=acc)
    elif kind == "merge":
        d.rectangle(S(10, 8, 24, 18), outline=ink, width=max(1, w - 1))
        d.rectangle(S(20, 12, 34, 22), outline=ink, width=max(1, w - 1))
        d.line(S(22, 22, 22, 32), fill=acc, width=w)
        d.polygon([tuple(S(17, 30)), tuple(S(27, 30)), tuple(S(22, 38))], fill=acc)
    elif kind == "opacity":
        for gx in range(3):
            for gy in range(3):
                if (gx + gy) % 2 == 0:
                    d.rectangle(S(9 + gx * 9, 9 + gy * 9, 16 + gx * 9, 16 + gy * 9), fill=MUTED)
        d.rectangle(S(9, 9, 34, 34), outline=ink, width=w)
        d.rectangle(S(18, 18, 34, 34), fill=ACCENT)
    elif kind == "lock":
        d.arc(S(14, 8, 30, 26), 180, 360, fill=ink, width=w)
        d.rectangle(S(10, 20, 34, 36), outline=ink, width=w)
        d.ellipse(S(20, 25, 24, 29), fill=acc)
    elif kind == "blend":
        d.ellipse(S(8, 12, 26, 32), fill=ink)
        d.ellipse(S(18, 12, 36, 32), outline=acc, width=w)
    elif kind == "selectall":
        d.rectangle(S(9, 10, 35, 34), outline=ink, width=w)
        for i in range(3):
            d.rectangle(S(14, 15 + i * 6, 30, 18 + i * 6), fill=acc if i == 0 else MUTED)
    elif kind == "invert":
        d.rectangle(S(9, 10, 35, 34), fill=BG)
        d.rectangle(S(9, 10, 22, 34), fill=ink)
        d.rectangle(S(9, 10, 35, 34), outline=ink, width=w)
    elif kind == "eyedropper":
        d.line(S(12, 34, 28, 16), fill=ink, width=w)
        d.ellipse(S(26, 8, 36, 18), outline=acc, width=w)
        d.ellipse(S(9, 31, 15, 37), fill=acc)
    elif kind == "selectplus":
        d.rectangle(S(9, 12, 31, 34), outline=ink, width=w)
        d.line(S(35, 14, 35, 24), fill=acc, width=w)
        d.line(S(30, 19, 40, 19), fill=acc, width=w)
    elif kind == "selectsim":
        d.rectangle(S(12, 14, 30, 32), outline=ink, width=w)
        d.rectangle(S(17, 9, 33, 25), outline=MUTED, width=max(1, w - 1))
    elif kind == "percent":
        d.ellipse(S(9, 24, 19, 34), outline=ink, width=w)
        d.ellipse(S(25, 10, 35, 20), outline=ink, width=w)
        d.line(S(11, 32, 33, 12), fill=acc, width=w)
    elif kind == "submenu":
        for i in range(3):
            d.line(S(9, 14 + i * 8, 29 + (i * 2), 14 + i * 8), fill=ink, width=w)
        d.polygon([tuple(S(31, 26)), tuple(S(39, 26)), tuple(S(35, 34))], fill=acc)
    elif kind == "magic":
        d.line(S(22, 8, 22, 36), fill=acc, width=w)
        d.line(S(8, 22, 36, 22), fill=acc, width=w)
        d.line(S(12, 12, 32, 32), fill=ink, width=w)
        d.line(S(32, 12, 12, 32), fill=ink, width=w)
        d.ellipse(S(19, 19, 25, 25), fill=ink)
    elif kind == "canvas":
        d.rectangle(S(10, 12, 34, 32), outline=ink, width=w)
        for x in (10, 34):
            for y in (12, 32):
                d.rectangle(S(x - 2, y - 2, x + 2, y + 2), fill=acc)
    elif kind in ("trash", "delete"):
        # 图层面板的垃圾桶：盖 + 桶身 + 三道竖纹
        d.line(S(11, 13, 33, 13), fill=ink, width=w)
        d.rectangle(S(16, 9, 28, 13), outline=ink, width=max(1, w - 1))
        d.polygon([tuple(S(13, 15)), tuple(S(31, 15)), tuple(S(29, 36)), tuple(S(15, 36))],
                  outline=ink, width=w)
        for x in (18.5, 22, 25.5):
            d.line(S(x, 19, x, 32), fill=acc, width=max(1, w - 1))
    elif kind == "newlayer":
        # 一张折角纸 + 右下角加号
        d.rectangle(S(11, 7, 33, 33), outline=ink, width=w)
        d.polygon([tuple(S(25, 7)), tuple(S(33, 15)), tuple(S(25, 15))], fill=MUTED)
        d.ellipse(S(27, 25, 41, 39), fill=ACCENT)
        d.line(S(34, 28, 34, 36), fill="#FFFFFF", width=w)
        d.line(S(30, 32, 38, 32), fill="#FFFFFF", width=w)
    elif kind == "newgroup":
        # 文件夹 + 加号
        d.polygon([tuple(S(9, 13)), tuple(S(18, 13)), tuple(S(21, 17)), tuple(S(35, 17)),
                   tuple(S(35, 33)), tuple(S(9, 33))], outline=ink, width=w)
        d.ellipse(S(27, 24, 41, 38), fill=ACCENT)
        d.line(S(34, 27, 34, 35), fill="#FFFFFF", width=w)
        d.line(S(30, 31, 38, 31), fill="#FFFFFF", width=w)
    elif kind in ("filladj", "adjust"):
        # 经典「半黑半白圆」= 填充/调整图层
        d.ellipse(S(9, 9, 35, 35), fill=BG, outline=ink, width=w)
        d.chord(S(9, 9, 35, 35), 90, 270, fill=ink)
        d.ellipse(S(9, 9, 35, 35), outline=ink, width=w)
    elif kind == "mask":
        # 方框里嵌一个圆 = 图层蒙版
        d.rectangle(S(9, 9, 35, 35), outline=ink, width=w)
        d.ellipse(S(16, 18, 30, 32), outline=ACCENT, width=w)
    elif kind == "crop":
        d.line(S(12, 6, 12, 32), fill=ink, width=w)
        d.line(S(12, 32, 38, 32), fill=ink, width=w)
        d.line(S(6, 12, 32, 12), fill=acc, width=w)
        d.line(S(32, 12, 32, 38), fill=acc, width=w)
    elif kind == "eye":
        d.arc(S(6, 14, 38, 30), 0, 180, fill=ink, width=w)
        d.arc(S(6, 14, 38, 30), 180, 360, fill=ink, width=w)
        d.ellipse(S(17, 17, 27, 27), fill=acc)
    elif kind == "calc":
        d.rectangle(S(10, 8, 34, 36), outline=ink, width=w)
        d.rectangle(S(14, 12, 30, 18), fill=acc)
        for gx in range(3):
            for gy in range(3):
                d.rectangle(S(14 + gx * 7, 21 + gy * 5, 18 + gx * 7, 24 + gy * 5),
                            fill=ink if (gx + gy) % 2 else MUTED)
    elif kind == "var":
        d.line(S(16, 10, 12, 16, 12, 22, 16, 22), fill=ink, width=w)
        d.line(S(16, 22, 12, 22, 12, 28, 16, 34), fill=ink, width=w)
        d.line(S(28, 10, 32, 16, 32, 22, 28, 22), fill=ink, width=w)
        d.line(S(28, 22, 32, 22, 32, 28, 28, 34), fill=ink, width=w)
        d.line(S(20, 22, 24, 22), fill=acc, width=w)
    elif kind == "data":
        d.rectangle(S(8, 10, 36, 34), outline=ink, width=w)
        d.line(S(8, 18, 36, 18), fill=acc, width=w)
        d.line(S(22, 10, 22, 34), fill=ink, width=max(1, w - 1))
        d.line(S(8, 26, 36, 26), fill=ink, width=max(1, w - 1))
    elif kind == "font":
        _stroke(d, [(13 * k, 33 * k), (22 * k, 11 * k)], 2.6 * k, ink)
        _stroke(d, [(22 * k, 11 * k), (31 * k, 33 * k)], 2.6 * k, ink)
        _stroke(d, [(16.5 * k, 25 * k), (27.5 * k, 25 * k)], 2.4 * k, acc)
    elif kind == "fontsize":
        _stroke(d, [(7 * k, 34 * k), (14 * k, 15 * k)], 2.4 * k, ink)
        _stroke(d, [(14 * k, 15 * k), (21 * k, 34 * k)], 2.4 * k, ink)
        _stroke(d, [(10 * k, 27 * k), (18 * k, 27 * k)], 2.2 * k, ink)
        _stroke(d, [(32 * k, 11 * k), (32 * k, 33 * k)], 2.2 * k, acc)
        _head(d, (32 * k, 7.5 * k), (0, -1), 5.2 * k, acc, 3.0 * k)
        _head(d, (32 * k, 36.5 * k), (0, 1), 5.2 * k, acc, 3.0 * k)
    elif kind == "bold":
        _stroke(d, [(15 * k, 11 * k), (15 * k, 33 * k)], 2.8 * k, ink)
        _ring(d, 15 * k, 17.5 * k, 6.4 * k, -90, 90, 2.8 * k, ink)
        _ring(d, 15 * k, 27.5 * k, 6.2 * k, -90, 90, 2.8 * k, ink)
    elif kind == "italic":
        _stroke(d, [(26 * k, 12 * k), (17 * k, 32 * k)], 2.8 * k, ink)
        _stroke(d, [(20 * k, 10 * k), (29 * k, 10 * k)], 2.4 * k, ink)
        _stroke(d, [(14 * k, 34 * k), (23 * k, 34 * k)], 2.4 * k, ink)
    elif kind == "underline":
        _stroke(d, [(14 * k, 10 * k), (14 * k, 28 * k)], 2.6 * k, ink)
        _stroke(d, [(14 * k, 28 * k), (26 * k, 28 * k)], 2.6 * k, ink)
        _stroke(d, [(26 * k, 28 * k), (26 * k, 10 * k)], 2.6 * k, ink)
        _stroke(d, [(10 * k, 35 * k), (34 * k, 35 * k)], 2.2 * k, acc)
    elif kind in ("alignleft", "alignc", "alignr"):
        if kind == "alignleft":
            rows = [(10, 34), (10, 26), (10, 30)]
        elif kind == "alignr":
            rows = [(10, 34), (18, 34), (14, 34)]
        else:
            rows = [(10, 34), (15, 29), (13, 31)]
        for i, (x0, x1) in enumerate(rows):
            _stroke(d, [(x0 * k, (12 + i * 7) * k), (x1 * k, (12 + i * 7) * k)], 2.6 * k, ink)
    elif kind == "colorA":
        _stroke(d, [(11 * k, 28 * k), (19 * k, 10 * k)], 2.4 * k, ink)
        _stroke(d, [(19 * k, 10 * k), (27 * k, 28 * k)], 2.4 * k, ink)
        _stroke(d, [(14 * k, 21 * k), (24 * k, 21 * k)], 2.2 * k, ink)
        d.rectangle([9 * k, 33 * k, 35 * k, 37 * k], fill=acc)
    elif kind == "outline":
        d.rectangle([9 * k, 9 * k, 35 * k, 35 * k], outline=ink, width=max(1, int(2.4 * k)))
        d.rectangle([15 * k, 15 * k, 29 * k, 29 * k], outline=acc, width=max(1, int(1.8 * k)))
    elif kind == "shadow":
        d.rectangle([16 * k, 15 * k, 37 * k, 35 * k], fill=MUTED)
        d.rectangle([7 * k, 8 * k, 28 * k, 28 * k], fill=ink)
    elif kind == "wrap":
        for i, (x0, x1) in enumerate([(11, 31), (11, 27), (11, 31)]):
            _stroke(d, [(x0 * k, (11 + i * 6) * k), (x1 * k, (11 + i * 6) * k)], 2.3 * k, ink)
        _stroke(d, [(27 * k, 29 * k), (33 * k, 29 * k)], 2.2 * k, acc)
        _head(d, (37 * k, 29 * k), (1, 0), 5.0 * k, acc, 2.8 * k)
    elif kind == "effects":
        _ring(d, 22 * k, 22 * k, 10.5 * k, 0, 360, 2.4 * k, ink)
        d.ellipse([19 * k, 19 * k, 25 * k, 25 * k], fill=acc)
        for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            _stroke(d, [(22 * k + dx * 3.4 * k, 22 * k + dy * 3.4 * k),
                        (22 * k + dx * 7.0 * k, 22 * k + dy * 7.0 * k)], 2.0 * k, ink)
    else:                                     # 兜底：中性圆点
        d.ellipse(S(18, 18, 26, 26), outline=MUTED, width=w)

    return im.resize((sz, sz), Image.LANCZOS)


if __name__ == "__main__":                    # 自检：拼一张总览图
    kinds = ["undo", "redo", "history", "cut", "copy", "paste", "eraser", "fill", "pen",
             "pattern", "transform", "rotate", "flip", "swap", "default", "fg", "bg",
             "swatch", "gear", "keyboard", "zoom", "ruler", "grid", "guide", "align",
             "monitor", "new", "open", "save", "print", "import", "export", "layers",
             "select", "filter", "tool", "window", "image", "slider", "dot"]
    cols, cell = 10, 52
    rows = (len(kinds) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * cell, rows * cell), "#FFFFFF")
    for i, kd in enumerate(kinds):
        ic = _draw(kd, 40)
        sheet.paste(ic, ((i % cols) * cell + 6, (i // cols) * cell + 6))
    sheet.save("/tmp/icon_sheet.png")
    print("sheet ok", len(kinds))
