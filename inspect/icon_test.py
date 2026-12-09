# -*- coding: utf-8 -*-
import os, time, types
from psd_tools import PSDImage
import psdstudio, psdedit_ui as EDU

app = psdstudio.Studio()
app.add_doc(PSDImage.open(os.path.expanduser("~/abr_demo.psd")), os.path.expanduser("~/abr_demo.psd"))
app.update(); app.deiconify(); app.geometry("2080x1140+0+32"); app.update()
tab = app.current()
tool = None
for grp in app.toolbox.groups:
    for t in grp:
        if t["cn"] == "矩形选框工具": tool = t
app.toolbox.select_by_id(tool["id"]); app.update()

bar = app.options
def icons(w=None, out=None):
    if out is None: out = []
    for c in (w or bar.holder).winfo_children():
        if c.winfo_class() == "Canvas" and int(c.cget("width")) == 20:
            out.append(c)
        else:
            icons(c, out)
    return out

print("图标数量 =", len(icons()))
before = app.tool_opts.get("矩形选框工具", {}).get("选区模式")
print("初始模式 =", before)
for idx, target in enumerate(["添加到选区", "从选区减去", "与选区交叉", "新选区"]):
    cv = icons()[idx]
    cv.event_generate("<Button-1>", x=10, y=10)
    app.update(); time.sleep(0.2); app.update()
    got = app.tool_opts.get("矩形选框工具", {}).get("选区模式")
    print(f"点第{idx+1}个 -> {got}", "OK" if got == target else "MISMATCH")
print("状态栏 =", app.status_text if hasattr(app, 'status_text') else '')
app.destroy(); print("ICON-OK")
