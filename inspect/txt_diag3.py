# -*- coding: utf-8 -*-
import os, time
import numpy as np
from psd_tools import PSDImage
import psdstudio, psdedit_ui as EDU, psdlayers as LAY
p = os.path.expanduser("~/abr_demo.psd")
app = psdstudio.Studio()
tab = app.add_doc(PSDImage.open(p), p)
app.update(); time.sleep(0.4)
def has_text(psd):
    im = LAY.render(psd, {})
    a = np.array(im.convert("RGB"))
    dark = (a.sum(2) < 200).sum()
    return dark
print("原始黑像素数", has_text(tab.psd))
EDU.raster_text(tab, "TEST 文字", 240, 300, tab.scale)
app.update()
print("append 后黑像素", has_text(tab.psd))
lay = tab.psd[-1]
tab.psd.remove(lay)
tab.psd.insert(0, lay)
print("insert(0) 后黑像素", has_text(tab.psd))
print("列表顺序", [l.name for l in tab.psd])
app.destroy(); print("DIAG3-OK")
