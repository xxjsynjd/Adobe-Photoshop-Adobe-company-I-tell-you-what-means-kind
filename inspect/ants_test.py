# -*- coding: utf-8 -*-
import os, time, types, subprocess
from psd_tools import PSDImage
import psdstudio, psdedit_ui as EDU

app = psdstudio.Studio()
app.add_doc(PSDImage.open(os.path.expanduser("~/abr_demo.psd")), os.path.expanduser("~/abr_demo.psd"))
app.update(); app.deiconify(); app.geometry("2080x1140+0+32"); app.update()
tab = app.current()
tool = None
for grp in app.toolbox.groups:
    for t in grp:
        if t["cn"] == "矩形选框工具": tool = t
app.toolbox.select_by_id(tool["id"]); app.update()

def E(x, y):
    return types.SimpleNamespace(x=x, y=y, widget=tab.canvas, state=0, num=1,
                                 x_root=x, y_root=y, delta=0)

def draw(x0, y0, x1, y1):
    EDU.on_press(tab, E(x0, y0)); EDU.on_motion_paint(tab, E(x1, y1)); EDU.on_release(tab, E(x1, y1))
    app.update()

app.tool_opts.setdefault("矩形选框工具", {})["选区模式"] = "添加到选区"
app.options.sync(); app.update()
draw(150, 120, 400, 330)
draw(330, 230, 560, 430)

# 量一下每帧耗时
t0 = time.time()
for _ in range(10):
    EDU._ants_frame(tab, 3); app.update()
print("每帧耗时 ms =", round((time.time() - t0) * 100, 2))
print("蚂蚁线段数 =", len(tab.canvas.find_withtag("ants_dyn")))
print("相位 =", tab._ants_phase, " job=", bool(getattr(tab, "_ants_job", None)))

for i in range(10):
    app.update(); time.sleep(0.1)
    if i in (1, 3, 5):
        subprocess.run(["import", "-window", "root", os.path.expanduser(f"~/u{i}.png")])
print("相位推进后 =", tab._ants_phase)
app.destroy(); print("ANT-OK")
