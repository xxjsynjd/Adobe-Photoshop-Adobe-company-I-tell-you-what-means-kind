# -*- coding: utf-8 -*-
import os, sys, time, types
from psd_tools import PSDImage
import psdstudio, psdedit_ui as EDU

app = psdstudio.Studio()
app.add_doc(PSDImage.open(os.path.expanduser("~/abr_demo.psd")), os.path.expanduser("~/abr_demo.psd"))
app.update(); tab = app.current()
tool = None
for grp in app.toolbox.groups:
    for t in grp:
        if t["cn"] == "矩形选框工具": tool = t
app.toolbox._apply(tool); app.update()

def E(x, y):
    return types.SimpleNamespace(x=x, y=y, widget=tab.canvas, state=0, num=1,
                                 x_root=x, y_root=y, delta=0)

def draw(x0, y0, x1, y1):
    EDU.on_press(tab, E(x0, y0)); EDU.on_motion_paint(tab, E(x1, y1)); EDU.on_release(tab, E(x1, y1))
    app.update()

def set_mode(m):
    app.tool_opts.setdefault("矩形选框工具", {})["选区模式"] = m
    app.options.sync(); app.update()

def show(tag):
    print(f"{tag:12s} mode={EDU.sel_mode_of(tab):6s} selarr={'None' if tab.selarr is None else int(tab.selarr.sum())} sel={tab.sel}")

print("画布尺寸", tab.canvas.winfo_width(), tab.canvas.winfo_height(), "scale", round(tab.scale,3), "ox,oy", tab.ox, tab.oy)
set_mode("新选区"); draw(120, 100, 320, 260); show("新选区")
set_mode("添加到选区"); draw(260, 180, 460, 340); show("添加")
set_mode("从选区减去"); draw(150, 130, 240, 210); show("减去")
set_mode("与选区交叉"); draw(300, 240, 480, 400); show("交叉")
app.destroy(); print("DBG-OK")
