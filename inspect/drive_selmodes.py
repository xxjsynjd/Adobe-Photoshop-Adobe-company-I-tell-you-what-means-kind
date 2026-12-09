# -*- coding: utf-8 -*-
import os, time, subprocess, types
from psd_tools import PSDImage
import psdstudio, psdedit_ui as EDU

app = psdstudio.Studio()
app.add_doc(PSDImage.open(os.path.expanduser("~/abr_demo.psd")), os.path.expanduser("~/abr_demo.psd"))
app.update(); app.deiconify()
app.geometry("2080x1140+0+32"); app.update(); time.sleep(1); app.update()
tab = app.current()

# 选矩形选框工具
tool = None
for grp in app.toolbox.groups:
    for t in grp:
        if t["cn"] == "矩形选框工具":
            tool = t
print("工具:", tool and tool["cn"])
app.toolbox._apply(tool); app.update()

def E(x, y):
    return types.SimpleNamespace(x=x, y=y, widget=tab.canvas, state=0, num=1,
                                 x_root=x, y_root=y, delta=0)

def draw(x0, y0, x1, y1):
    EDU.on_press(tab, E(x0, y0))
    EDU.on_motion_paint(tab, E((x0+x1)//2, (y0+y1)//2))
    EDU.on_motion_paint(tab, E(x1, y1))
    EDU.on_release(tab, E(x1, y1))
    app.update()

def px():
    return 0 if tab.selarr is None else int(tab.selarr.sum())

def set_mode(m):
    app.tool_opts.setdefault("矩形选框工具", {})["选区模式"] = m
    app.options.sync(); app.update()

# 清空
tab.sel = None; tab.selarr = None; tab.sel_pts = None
EDU.redraw_selection(tab); app.update()

set_mode("新选区"); draw(500, 300, 700, 450)
print("新选区      :", px(), "sel=", tab.sel)
set_mode("添加到选区"); draw(650, 350, 850, 500)
print("添加到选区  :", px())
set_mode("从选区减去"); draw(700, 380, 800, 430)
print("从选区减去  :", px())
set_mode("与选区交叉"); draw(780, 420, 900, 560)
print("与选区交叉  :", px())

# 蚂蚁线相位是否在走
def phase():
    try:
        return tab.canvas.itemcget(tab.canvas.find_withtag("ants_white")[-1], "dashoffset")
    except Exception as e:
        return f"none({e})"
p1 = phase(); app.update(); time.sleep(0.35); app.update()
p2 = phase()
print("蚂蚁线相位  :", p1, "->", p2)

subprocess.run(["import", "-window", "root", os.path.expanduser("~/sm_1.png")])
app.update(); time.sleep(0.3); app.update()
subprocess.run(["import", "-window", "root", os.path.expanduser("~/sm_2.png")])
print("选项栏控件  :", [w.winfo_class() for w in app.options.holder.winfo_children()][:8])
app.destroy(); print("SM-OK")
