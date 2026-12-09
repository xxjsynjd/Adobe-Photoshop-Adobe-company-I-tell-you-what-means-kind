# -*- coding: utf-8 -*-
import os, subprocess, time
from psd_tools import PSDImage
import psdstudio
p = os.path.expanduser("~/abr_demo.psd")
app = psdstudio.Studio()
app.add_doc(PSDImage.open(p), p)
app.update(); app.deiconify(); app.geometry("2010x1080+36+36"); app.update(); time.sleep(1.0)
tb = app.titlebar
for k, w in tb._qat.items():
    print(k, "x=", w.winfo_rootx(), "y=", w.winfo_rooty(), "w=", w.winfo_width())
# 点“撤销”
x, y = tb._qat["undo"].winfo_rootx() + 11, tb._qat["undo"].winfo_rooty() + 11
subprocess.run(["xdotool", "mousemove", str(x), str(y), "click", "1"])
app.update(); time.sleep(0.4)
print("状态栏 =", app.statusbar.cget("text"))
# 点“保存”（会写盘，先确认当前无 dirty 也应给状态）
x, y = tb._qat["save"].winfo_rootx() + 11, tb._qat["save"].winfo_rooty() + 11
subprocess.run(["xdotool", "mousemove", str(x), str(y), "click", "1"])
app.update(); time.sleep(0.6)
print("保存后状态 =", app.statusbar.cget("text"))
subprocess.run(["import", "-window", "root", os.path.expanduser("~/tq6.png")])
app.destroy(); print("TB3-OK")
