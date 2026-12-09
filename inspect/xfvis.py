# -*- coding: utf-8 -*-
import os, types, time, subprocess
import numpy as np
from psd_tools import PSDImage
import psdstudio, psdedit_ui as EDU, psdmenus as PM

app = psdstudio.Studio()
app.add_doc(PSDImage.open(os.path.expanduser("~/abr_demo.psd")), os.path.expanduser("~/abr_demo.psd"))
app.update(); app.deiconify(); app.geometry("2080x1140+0+32"); app.update()
tab = app.current()
PM.sel_all(tab); app.update()
EDU.xform_start(tab); app.update()

h = EDU._xform_handles(tab)["se"]
ev = types.SimpleNamespace(x=h[0]*tab.scale+tab.ox, y=h[1]*tab.scale+tab.oy)
EDU._xform_press(tab, ev)
EDU._xform_motion(tab, types.SimpleNamespace(x=560*tab.scale+tab.ox, y=420*tab.scale+tab.oy, state=0))
EDU._xform_release(tab, ev); app.update()
print("框内 sx,sy =", round(tab.xform["sx"],2), round(tab.xform["sy"],2))
subprocess.run(["import", "-window", "root", os.path.expanduser("~/xf1.png")])

EDU.xform_commit(tab)
for _ in range(6):
    app.update(); time.sleep(0.1)
print("commit 后 面积", int(tab.selarr.sum()), "bbox", tab.sel, "ants 段", len(tab.canvas.find_withtag("ants_dyn")))
subprocess.run(["import", "-window", "root", os.path.expanduser("~/xf2.png")])
app.destroy(); print("XFV-OK")
