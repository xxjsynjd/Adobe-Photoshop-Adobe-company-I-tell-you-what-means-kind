# -*- coding: utf-8 -*-
import os, subprocess, time
from psd_tools import PSDImage
import psdstudio
p = os.path.expanduser("~/abr_demo.psd")
app = psdstudio.Studio()
tab = app.add_doc(PSDImage.open(p), p)
app.update(); app.deiconify(); app.geometry("2010x1080+36+36"); app.update(); time.sleep(0.8)
app.toolbox.select_by_id("type-h")
app.update(); time.sleep(0.5)
# 在画布中央偏上点一下
cv = tab.canvas
cx = cv.winfo_width() // 2
cy = cv.winfo_height() // 3
sx, sy = cv.winfo_rootx() + cx, cv.winfo_rooty() + cy
subprocess.run(["xdotool", "mousemove", str(sx), str(sy), "click", "1"])
time.sleep(0.5); app.update()
print("输入框存在 =", getattr(tab, "_text_entry", None) is not None)
subprocess.run(["xdotool", "type", "--delay", "40", "Hello PSD"])
time.sleep(0.5); app.update()
subprocess.run(["xdotool", "key", "Return"])
time.sleep(0.8); app.update()
print("状态栏 =", app.statusbar.cget("text"))
print("图层数 =", len(list(tab.psd)), " 顶层名 =", [l.name for l in tab.psd])
subprocess.run(["import", "-window", "root", os.path.expanduser("~/tx1.png")])
app.destroy(); print("TXT-OK")
