# -*- coding: utf-8 -*-
import os, subprocess, time
from psd_tools import PSDImage
import psdstudio, psdoptions as OPT

app = psdstudio.Studio()
for _ in range(2):
    app.add_doc(PSDImage.open(os.path.expanduser("~/abr_demo.psd")), os.path.expanduser("~/abr_demo.psd"))
app.update(); app.deiconify(); app.geometry("2080x1140+0+32"); app.update()

bar = app.nametowidget(app.cget("menu"))
i = [bar.entrycget(k, "label") for k in range(bar.index("end") + 1)].index("窗口")
win = app.nametowidget(bar.entrycget(i, "menu"))
labels = [win.entrycget(k, "label") if win.type(k) != "separator" else "---"
          for k in range(win.index("end") + 1)]
print("窗口菜单:", labels)
j = labels.index("选项卡主题")
theme = app.nametowidget(win.entrycget(j, "menu"))
n = theme.index("end") + 1
items = [((theme.entrycget(k, "label") if theme.type(k) != "separator" else "---"),
          (theme.entrycget(k, "value") if theme.type(k) != "separator" else "")) for k in range(n)]
print("选项卡主题子菜单:", items)
print("当前默认 =", OPT.tab_theme_of(app), " 选项卡数 =", app.nb.index("end"))
subprocess.run(["import", "-window", "root", os.path.expanduser("~/tt1.png")])

theme.invoke(1); app.update(); time.sleep(0.4); app.update()
print("切到第2项后 tab_theme =", OPT.tab_theme_of(app), " 菜单变量 =", app._tab_theme_var.get())
st = app.nb.tk.call("ttk::style", "configure", "TNotebook.Tab")
print("样式字典片段 =", str(st)[:120])
print("状态栏 =", app.statusbar.cget("text"))
subprocess.run(["import", "-window", "root", os.path.expanduser("~/tt2.png")])

theme.invoke(0); app.update(); time.sleep(0.3); app.update()
print("切回第1项 =", OPT.tab_theme_of(app))
subprocess.run(["import", "-window", "root", os.path.expanduser("~/tt3.png")])
app.destroy(); print("TT-OK")
