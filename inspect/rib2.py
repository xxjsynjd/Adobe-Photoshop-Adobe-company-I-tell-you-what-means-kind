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
app.ribbon.show("编辑"); app.update(); time.sleep(0.3); app.update()
subprocess.run(["import", "-window", "root", os.path.expanduser("~/rbA.png")])
app.ribbon.show("视图"); app.update(); time.sleep(0.3)
print("视图按钮 =", [b.cget("text") for b in buttons(app.ribbon.panel)][:12])
subprocess.run(["import", "-window", "root", os.path.expanduser("~/rbB.png")])
app.ribbon.show("窗口"); app.update(); time.sleep(0.3)
tg = [b for b in buttons(app.ribbon.panel) if b.cget("text") == "选项卡主题"]
print("窗口按钮 =", [b.cget("text") for b in buttons(app.ribbon.panel)], " 找到选项卡主题 =", bool(tg))
if tg:
    tg[0].invoke(); app.update(); time.sleep(0.4); app.update()
    subprocess.run(["import", "-window", "root", os.path.expanduser("~/rbC.png")])
    print("子菜单弹出后 主题 =", app.tab_theme)
    app.ribbon._menus["窗口"].unpost()
print("RB2-OK")
app.destroy()
