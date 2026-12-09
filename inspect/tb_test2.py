# -*- coding: utf-8 -*-
import os, subprocess, time
from psd_tools import PSDImage
import psdstudio
p = os.path.expanduser("~/abr_demo.psd")
app = psdstudio.Studio()
app.add_doc(PSDImage.open(p), p)
app.update(); app.deiconify(); app.geometry("2010x1080+36+36"); app.update(); time.sleep(1.0)
got = []
app.bind_all("<Control-KeyPress-k>", lambda e: (got.append(1), print("GOT-KEY", flush=True)))
subprocess.run(["xdotool", "key", "ctrl+k"]); time.sleep(0.4); app.update()
print("启动即收键 =", bool(got))
print("X 焦点 =", subprocess.run(["xdotool","getwindowfocus","getwindowname"],capture_output=True,text=True).stdout.strip())
subprocess.run(["import", "-window", "root", os.path.expanduser("~/tq4.png")])
# 点 QAT 的撤销按钮 -> 状态栏应变化
subprocess.run(["xdotool", "mousemove", "190", "60", "click", "1"])
app.update(); time.sleep(0.4)
print("状态栏 =", app.statusbar.cget("text"))
# 最大化
app.titlebar._toggle_max(); app.update(); time.sleep(0.4)
subprocess.run(["import", "-window", "root", os.path.expanduser("~/tq5.png")])
print("最大化 =", app.winfo_geometry(), "分屏满宽 =", app.winfo_screenwidth())
app.titlebar._toggle_max(); app.update()
app.destroy(); print("TB2-OK")
