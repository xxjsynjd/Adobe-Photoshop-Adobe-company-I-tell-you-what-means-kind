# -*- coding: utf-8 -*-
import os, time
from psd_tools import PSDImage
import psdstudio, psdedit_ui as EDU, psdlayers as LAY
p = os.path.expanduser("~/abr_demo.psd")
app = psdstudio.Studio()
tab = app.add_doc(PSDImage.open(p), p)
app.update(); time.sleep(0.5)
print("点击换算 dx,dy 试算:", tab.ox, tab.oy, tab.scale)
EDU.raster_text(tab, "Hello PSD", 200, 220, tab.scale)
app.update(); time.sleep(0.5)
print("图层总数", len(list(tab.psd)))
for l in tab.psd:
    print("  ", l.name, "| visible", l.visible, "| bbox", getattr(l, "bbox", None),
          "| top/left", getattr(l, "top", None), getattr(l, "left", None))
lay = tab.psd[-1]
im = lay.topil()
print("toPIL 尺寸", im.size, "mode", im.mode)
if im.mode == "RGBA":
    a = im.getchannel("A")
    print("不透明像素", sum(1 for v in a.getdata() if v > 0))
comp = LAY.render(tab.psd, tab.styles)
print("合成尺寸", comp.size, "在(210,230)处", comp.getpixel((210, 230)), comp.getpixel((230, 245)))
app.destroy(); print("DIAG2-OK")
