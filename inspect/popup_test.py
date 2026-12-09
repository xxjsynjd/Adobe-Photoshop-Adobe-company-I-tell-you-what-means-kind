# -*- coding: utf-8 -*-
import os, subprocess, time, tkinter as tk
from psd_tools import PSDImage
import psdstudio
p = os.path.expanduser("~/abr_demo.psd")
app = psdstudio.Studio()
app.add_doc(PSDImage.open(p), p)
app.update(); app.deiconify(); app.geometry("2010x1080+36+36"); app.update()

def buttons(w, out=None):
    out = [] if out is None else out
    for c in w.winfo_children():
        if isinstance(c, tk.Button):
            out.append(c)
        buttons(c, out)
    return out

app.ribbon.show("窗口"); app.update(); time.sleep(0.3)
tg = [b for b in buttons(app.ribbon.panel) if b.cget("text") == "选项卡主题"][0]
tg.invoke(); app.update(); time.sleep(0.4)
print("弹出后 grab =", app.grab_current(), " 菜单 mapped =",
      app.ribbon._menus["窗口"].nametowidget(
          app.ribbon._menus["窗口"].entrycget(3, "menu")).winfo_ismapped())
subprocess.run(["import", "-window", "root", os.path.expanduser("~/pp1.png")])
# 点屏幕右侧空白
subprocess.run(["xdotool", "mousemove", "1560", "820", "click", "1"])
app.update(); time.sleep(0.5)
print("点空白后 grab =", app.grab_current())
subprocess.run(["import", "-window", "root", os.path.expanduser("~/pp2.png")])
# 再来一次，这次点另一个选项卡按钮
tg.invoke(); app.update(); time.sleep(0.4)
print("再次弹出 grab =", app.grab_current())
subprocess.run(["xdotool", "mousemove", "300", "150", "click", "1"])
app.update(); time.sleep(0.5)
print("点选项卡后 grab =", app.grab_current(), " 当前选项卡 =", app.ribbon.cur)
subprocess.run(["import", "-window", "root", os.path.expanduser("~/pp3.png")])
app.destroy(); print("PP-OK")
