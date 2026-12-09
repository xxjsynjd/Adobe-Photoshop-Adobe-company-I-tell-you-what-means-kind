# -*- coding: utf-8 -*-
import os, time
import numpy as np
from psd_tools import PSDImage
import psdstudio, psdedit_ui as EDU, psdlayers as LAY
p = os.path.expanduser("~/abr_demo.psd")
app = psdstudio.Studio()
tab = app.add_doc(PSDImage.open(p), p)
app.update(); time.sleep(0.4)
EDU.raster_text(tab, "Hello PSD 打字测试", 240, 300, tab.scale)
app.update(); time.sleep(0.5)
im = LAY.render(tab.psd, {})
im.convert("RGB").save(os.path.expanduser("~/r4.png"))
a = np.array(im.convert("RGB"))
sub = a[290:340, 230:520]
print("该区域最暗像素", sub.sum(2).min())
app.destroy(); print("DIAG4-OK")
