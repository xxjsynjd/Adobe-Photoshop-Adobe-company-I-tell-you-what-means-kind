# -*- coding: utf-8 -*-
import os, subprocess, time
from psd_tools import PSDImage
import psdstudio
p = os.path.expanduser("~/abr_demo.psd")
app = psdstudio.Studio()
tab = app.add_doc(PSDImage.open(p), p)
app.update(); app.deiconify(); app.geometry("2010x1080+36+36"); app.update(); time.sleep(0.8)
app.toolbox.select_by_id("type-h"); app.update(); time.sleep(0.4)
cv = tab.canvas
cx, cy = cv.winfo_width()//2, cv.winfo_height()//3
sx, sy = cv.winfo_rootx()+cx, cv.winfo_rooty()+cy
subprocess.run(["xdotool","mousemove",str(sx),str(sy),"click","1"])
time.sleep(0.4); app.update()
e = getattr(tab, "_text_entry", None)
print("entry =", e, " 焦点 =", app.focus_get(), " 是否 Entry =", app.focus_get() is e)
print("xdotool 焦点窗口 =", subprocess.run(["xdotool","getwindowfocus"],capture_output=True,text=True).stdout.strip())
if e is not None:
    e.focus_force(); app.update(); time.sleep(0.2)
    print("强制后焦点 =", app.focus_get() is e)
    subprocess.run(["xdotool","type","--delay","80","abc"]); time.sleep(0.4); app.update()
    print("输入框内容 =", repr(e.get()))
app.destroy(); print("DIAG-OK")
