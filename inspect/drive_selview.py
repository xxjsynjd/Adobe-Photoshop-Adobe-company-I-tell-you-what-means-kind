# -*- coding: utf-8 -*-
import os, subprocess, time
from psd_tools import PSDImage
import psdstudio

app = psdstudio.Studio()
app.add_doc(PSDImage.open(os.path.expanduser("~/abr_demo.psd")), os.path.expanduser("~/abr_demo.psd"))
app.update(); app.deiconify(); app.update()

BAR = app.nametowidget(app.cget("menu"))

def entries(menu):
    n = menu.index("end")
    return [] if n is None else list(range(n + 1))

def find(menu, label):
    for i in entries(menu):
        try:
            if menu.entrycget(i, "label") == label:
                return i
        except Exception:
            pass
    return None

def sub(menu, label):
    i = find(menu, label)
    return menu.nametowidget(menu.entrycget(i, "menu")) if i is not None else None

def hit(path):
    menu = BAR
    for name in path[:-1]:
        menu = sub(menu, name)
        assert menu is not None, name
    i = find(menu, path[-1]); assert i is not None, path
    menu.invoke(i)

def shot(tag):
    app.update(); time.sleep(0.8); app.update()
    subprocess.run(["import", "-window", "root", os.path.expanduser(f"~/sv_{tag}.png")])

TAB = app.current()
hit(["选择", "全部"]);       shot("1_all")
print("全选 ->", app.status_text if hasattr(app, "status_text") else "?")
hit(["选择", "反选"]);       shot("2_inv")
hit(["选择", "全部"])
hit(["视图", "显示", "网格"]); shot("3_grid")
hit(["视图", "标尺"]);        shot("4_ruler")
hit(["视图", "200%"]);       shot("5_z200")
print("缩放 ->", round(TAB.scale, 2))
# 视图菜单项清单
men = sub(BAR, "视图")
print("视图项:", [men.entrycget(i, "label") for i in entries(men) if men.type(i) != "separator"])
smen = sub(BAR, "选择")
print("选择项:", [smen.entrycget(i, "label") for i in entries(smen) if smen.type(i) != "separator"])
app.destroy(); print("DRIVE-OK")
