# -*- coding: utf-8 -*-
import os, subprocess, time
from psd_tools import PSDImage
import psdstudio
p = os.path.expanduser("~/abr_demo.psd")
app = psdstudio.Studio()
app.add_doc(PSDImage.open(p), p)
app.update(); app.deiconify()
app.geometry("2010x1080+36+36"); app.update(); time.sleep(0.6)
tb = app.titlebar
print("标题栏高 =", tb.winfo_height(), " 文本 =", tb.lbl.cget("text"))
print("overrideredirect =", app.overrideredirect(), " 位置 =", app.winfo_geometry())
subprocess.run(["import", "-window", "root", os.path.expanduser("~/tq1.png")])
# 最大化按钮
tb.b_max.invoke() if False else tb._toggle_max()
app.update(); time.sleep(0.4)
print("最大化后 =", app.winfo_geometry())
subprocess.run(["import", "-window", "root", os.path.expanduser("~/tq2.png")])
tb._toggle_max(); app.update(); time.sleep(0.4)
print("还原后 =", app.winfo_geometry())
# 拖动：按住标题栏 (600, 60) 拖到 (-40, +30)
subprocess.run(["xdotool", "mousemove", "600", "60", "mousedown", "1",
                "mousemove", "560", "100", "mouseup", "1"])
app.update(); time.sleep(0.4)
print("拖动后 =", app.winfo_geometry())
subprocess.run(["import", "-window", "root", os.path.expanduser("~/tq3.png")])
app.destroy(); print("TB-OK")
