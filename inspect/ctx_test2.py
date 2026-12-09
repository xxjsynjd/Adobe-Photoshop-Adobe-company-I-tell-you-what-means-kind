# -*- coding: utf-8 -*-
import os, subprocess, time
from psd_tools import PSDImage
import psdstudio
p = os.path.expanduser("~/PSD-Tools/samples/text.psd")
app = psdstudio.Studio()
app.add_doc(PSDImage.open(p), p)
app.update(); app.deiconify(); app.geometry("2010x1080+36+36"); app.update(); time.sleep(0.8)
print("初始 ctx =", app.ribbon.ctx)
# 1) 用文字工具触发
app.toolbox.select_by_id("type-h")
app.update(); time.sleep(0.5)
print("文字工具后 ctx =", app.ribbon.ctx, "子标签 =", app.ribbon.ctx_cur)
subprocess.run(["import", "-window", "root", os.path.expanduser("~/cx4.png")])
# 2) 换回移动工具 → 组应消失
app.toolbox.select_by_id("move")
app.update(); time.sleep(0.4)
print("移动工具后 ctx =", app.ribbon.ctx)
# 3) 程序化选中文字图层 → 组出现
tab = app.current()
key = [k for k, v in tab.nodes.items() if getattr(v, "kind", None) == "type"]
print("图层节点 key =", key)
if key:
    tab.tree.selection_set(key[0])
    tab.on_select()
    app.update(); time.sleep(0.5)
    print("选中文字图层后 ctx =", app.ribbon.ctx)
    subprocess.run(["import", "-window", "root", os.path.expanduser("~/cx5.png")])
    # 点「加粗」按钮看反馈
    app.ribbon.show_ctx("文本"); app.update(); time.sleep(0.3)
    app.ctx_flag("bold", "加粗")
    print("状态栏 =", app.statusbar.cget("text"))
app.destroy(); print("CTX2-OK")
