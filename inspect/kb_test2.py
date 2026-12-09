# -*- coding: utf-8 -*-
import os, subprocess, time
from psd_tools import PSDImage
import psdstudio
p = os.path.expanduser("~/abr_demo.psd")
app = psdstudio.Studio()
app.add_doc(PSDImage.open(p), p)
app.update(); app.deiconify(); app.geometry("2010x1080+36+36"); app.update(); time.sleep(0.8)
def sh(*a):
    return subprocess.run(list(a), capture_output=True, text=True).stdout.strip()
print("Tk frame id =", app.frame(), " winfo_id =", hex(app.winfo_id()))
print("X 焦点窗口 =", sh("xdotool", "getwindowfocus"), sh("xdotool", "getwindowfocus", "getwindowname"))
got = []
app.bind("<Control-KeyPress-k>", lambda e: (got.append(1), print("TO-TOPLEVEL", flush=True)))
app.bind_all("<Control-KeyPress-k>", lambda e: (got.append(2), print("TO-ALL", flush=True)))
app.focus_force(); app.update(); time.sleep(0.3)
print("focus_force 后 X 焦点 =", sh("xdotool", "getwindowfocus"), sh("xdotool", "getwindowfocus", "getwindowname"))
subprocess.run(["xdotool", "key", "ctrl+k"])
time.sleep(0.4); app.update()
print("结果 =", got)
# 直接对窗口 id 发键
subprocess.run(["xdotool", "key", "--window", str(app.frame()), "ctrl+k"])
time.sleep(0.4); app.update()
print("直接发窗口后 =", got)
app.destroy(); print("KB2-OK")
