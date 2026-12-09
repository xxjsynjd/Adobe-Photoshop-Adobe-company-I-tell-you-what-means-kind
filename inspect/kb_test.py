# -*- coding: utf-8 -*-
import os, subprocess, time
from psd_tools import PSDImage
import psdstudio
p = os.path.expanduser("~/abr_demo.psd")
app = psdstudio.Studio()
app.add_doc(PSDImage.open(p), p)
app.update(); app.deiconify(); app.geometry("2010x1080+36+36"); app.update(); time.sleep(0.6)
got = []
app.bind("<Control-KeyPress-k>", lambda e: (got.append(1), print("KEY-RECEIVED", flush=True)))
subprocess.run(["xdotool", "mousemove", "900", "500", "click", "1"])
time.sleep(0.3); app.update()
subprocess.run(["xdotool", "key", "ctrl+k"])
time.sleep(0.5); app.update()
print("键盘送达 =", bool(got), " 焦点窗口 =", app.focus_get())
subprocess.run(["import", "-window", "root", os.path.expanduser("~/tk1.png")])
app.destroy(); print("KB-OK")
