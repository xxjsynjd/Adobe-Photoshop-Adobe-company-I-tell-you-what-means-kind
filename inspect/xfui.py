# -*- coding: utf-8 -*-
import os, subprocess, time
import numpy as np
from psd_tools import PSDImage
import psdstudio, psdedit_ui as EDU, psdmenus as PM

app = psdstudio.Studio()
app.add_doc(PSDImage.open(os.path.expanduser("~/abr_demo.psd")), os.path.expanduser("~/abr_demo.psd"))
app.update(); app.deiconify(); app.geometry("2080x1140+0+32"); app.update()
tab = app.current()

bar = app.nametowidget(app.cget("menu"))
labels = [bar.entrycget(k, "label") for k in range(bar.index("end") + 1)]
print("菜单栏:", labels)
i = labels.index("选择")
sub = app.nametowidget(bar.entrycget(i, "menu"))
j = sub.index("变换选区")
print("菜单项存在，state =", sub.entrycget(j, "state"), " accelerator =", sub.entrycget(j, "accelerator"))

PM.sel_all(tab); app.update()
sub.invoke(j); app.update()
print("invoke 后 xform 激活 =", bool(tab.xform), " 手柄 =", len(tab.canvas.find_withtag("xform_h")))
subprocess.run(["import", "-window", "root", os.path.expanduser("~/xf3.png")])

tab.canvas.focus_force(); app.update()
tab.canvas.event_generate("<Return>"); app.update()
for _ in range(4):
    app.update(); time.sleep(0.08)
print("Enter 后 面积 =", int(np.asarray(tab.selarr).sum()), " xform =", bool(tab.xform),
      " ants =", len(tab.canvas.find_withtag("ants_dyn")))
subprocess.run(["import", "-window", "root", os.path.expanduser("~/xf4.png")])

# Esc 取消路径（真实键盘事件走 canvas 绑定）
PM.sel_all(tab); app.update()
sub.invoke(j); app.update()
tab.canvas.event_generate("<Escape>"); app.update()
print("Esc 后 xform =", bool(tab.xform), " 面积 =", int(np.asarray(tab.selarr).sum()))
app.destroy(); print("XFUI-OK")
