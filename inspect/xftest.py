# -*- coding: utf-8 -*-
import os, types
import numpy as np
from psd_tools import PSDImage
import psdstudio, psdedit_ui as EDU, psdmenus as PM

app = psdstudio.Studio()
app.add_doc(PSDImage.open(os.path.expanduser("~/abr_demo.psd")), os.path.expanduser("~/abr_demo.psd"))
app.update(); app.deiconify(); app.geometry("2080x1140+0+32"); app.update()
tab = app.current()

def cxy(dx, dy):
    return types.SimpleNamespace(x=dx * tab.scale + tab.ox, y=dy * tab.scale + tab.oy, state=0)

PM.sel_all(tab); app.update()
print("初始选区 =", int(np.asarray(tab.selarr).sum()), tab.sel)

EDU.xform_start(tab); app.update()
print("变换框存在 =", bool(tab.canvas.find_withtag("xform")), "手柄数 =", len(tab.canvas.find_withtag("xform_h")))

# 抓 se 手柄，拖到 (700,520)：锚点是 nw(0,0)，撑大
h = EDU._xform_handles(tab)["se"]
ev0 = types.SimpleNamespace(x=h[0] * tab.scale + tab.ox, y=h[1] * tab.scale + tab.oy, state=0)
EDU._xform_press(tab, ev0)
EDU._xform_motion(tab, types.SimpleNamespace(x=700 * tab.scale + tab.ox, y=520 * tab.scale + tab.oy, state=0))
EDU._xform_release(tab, ev0)
print("缩放后 sx,sy =", round(tab.xform["sx"], 3), round(tab.xform["sy"], 3))

# 再旋转 30°：Alt 拖框外
cy = tab.xform["bbox"]
p0 = types.SimpleNamespace(x=(cy[2] + 40) * tab.scale + tab.ox, y=(cy[3] + 40) * tab.scale + tab.oy, state=1)
EDU._xform_press(tab, p0)
import math
pm = types.SimpleNamespace(x=160 * tab.scale + tab.ox, y=600 * tab.scale + tab.oy, state=1)
EDU._xform_motion(tab, pm)
EDU._xform_release(tab, p0)
print("旋转后角度 =", round(tab.xform["angle"], 1))

EDU.xform_commit(tab); app.update()
m = np.asarray(tab.selarr)
print("提交后 面积 =", int(m.sum()), "bbox =", tab.sel)
print("蚂蚁线元素 =", len(tab.canvas.find_withtag("ants_dyn")), "xform 残留 =", bool(tab.canvas.find_withtag("xform")))

# 取消路径
PM.sel_all(tab); app.update(); before = int(np.asarray(tab.selarr).sum())
EDU.xform_start(tab); EDU.xform_cancel(tab); app.update()
print("取消后 面积 =", int(np.asarray(tab.selarr).sum()), "（应等于", before, "）")
app.destroy(); print("XFTEST-OK")
