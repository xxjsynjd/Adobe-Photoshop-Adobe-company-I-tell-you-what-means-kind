# -*- coding: utf-8 -*-
import os, numpy as np
from psd_tools import PSDImage
import psdstudio, psdmenus as M

app = psdstudio.Studio()
app.add_doc(PSDImage.open(os.path.expanduser("~/abr_demo.psd")), os.path.expanduser("~/abr_demo.psd"))
app.update()
tab = app.current()
print("文档:", tab.title(), tab.psd.width, "x", tab.psd.height)

def st():
    m = M._mask_of(tab)
    return "无选区" if m is None else f"{int(m.sum())} px / {round(100.0*m.sum()/m.size,1)}%"

print("初始       :", st())
M.sel_all(tab);    print("全部       :", st())
M.sel_invert(tab); print("反选       :", st())
M.sel_all(tab)
m = M._mask_of(tab)
for op in ("expand", "contract", "smooth", "feather"):
    out = M._morph(m, 6, op)
    print(f"修改-{op:8s}: {int(np.asarray(out).sum())} px")
print("修改-边界  :", int(np.asarray(M._boundary(m, 6)).sum()), "px")
tab.saved_sels = {"probe": m.copy()}
M._set_mask(tab, np.zeros_like(m), "清空")
print("清空后     :", st())
M.load_sel(app, "probe"); print("载入选区   :", st())
M.grow_selection(app, False); print("扩大选取   :", st())
M.grow_selection(app, True);  print("选取相似   :", st())

v = M.view_of(tab)
print("视图初始   :", {k: v[k] for k in sorted(v)})
tab.zoom(1.25); print("放大 ->", round(tab.scale, 3))
tab.zoom(0.8);  print("缩小 ->", round(tab.scale, 3))
M.zoom_abs(tab, 1.0); print("100% ->", round(tab.scale, 3))
v["grid"] = True; M.redraw_overlays(tab); print("网格 ->", v["grid"])
v["rulers"] = True; M.redraw_overlays(tab); print("标尺 ->", v["rulers"])
v["show_sel"] = True; M.redraw_overlays(tab); print("选区边缘 ->", v["show_sel"])
v["guides"].append(("h", 300)); v["guides"].append(("v", 400)); M.redraw_overlays(tab)
print("参考线 ->", v["guides"])
for mode in (0, 1, 2):
    M.screen_mode(app, mode)
print("屏幕模式 ->", app.toolbox.screen_mode)
app.destroy()
print("PROBE-OK")
