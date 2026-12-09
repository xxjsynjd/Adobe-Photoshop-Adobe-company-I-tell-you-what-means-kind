# -*- coding: utf-8 -*-
import os, subprocess, time
from psd_tools import PSDImage
import psdstudio, psdoptions as OPT

p = os.path.expanduser("~/abr_demo.psd")
app = psdstudio.Studio()
for _ in range(2):
    app.add_doc(PSDImage.open(p), p)
app.update(); app.deiconify(); app.geometry("2080x1140+0+32"); app.update()
subprocess.run(["termux-notification", "--title", "正在执行任务", "--content", "选项卡主题自绘标签条"])

def shot(name):
    app.update(); time.sleep(0.35); app.update()
    subprocess.run(["import", "-window", "root", os.path.expanduser(name)])

print("nb 类型 =", type(app.nb).__name__, " 文档数 =", len(app.docs))
print("标签 =", app.nb.tabs())
print("当前 =", app.nb.select(), " hit =", app.nb._hit)
shot("~/tb1.png")

OPT.apply_tab_theme(app, "Microsoft Office Operation Panel", note=False)
app.update(); time.sleep(0.3)
print("切 Office：theme =", OPT.tab_theme_of(app), " hit =", app.nb._hit)
print("状态栏 =", app.statusbar.cget("text"))
shot("~/tb2.png")

# 点第二个标签，验证点击切换
h = list(app.nb._hit.items())[1]
cx = int((h[1][0] + h[1][1]) / 2)
app.nb.header.event_generate("<Button-1>", x=cx, y=16)
app.update(); time.sleep(0.25); app.update()
print("点击第二标签后 当前 =", app.nb.select(), " mapped =", [d.winfo_ismapped() for d in app.docs])
shot("~/tb3.png")

# 关闭一个文档，验证 forget 后回落到第一个
app.docs[1].dirty = False
app.nb.forget = app.nb.forget  # noop
cur = app.nametowidget(app.nb.select())
app.docs.remove(cur); app.nb.forget(cur); cur.destroy()
app.update(); time.sleep(0.2)
print("关掉当前后 文档数 =", len(app.docs), " 当前 =", app.nb.select(), " 标签 =", app.nb.tabs())
shot("~/tb4.png")
app.destroy(); print("TB-OK")
