# -*- coding: utf-8 -*-
import os, types
import numpy as np
from psd_tools import PSDImage
import psdstudio, psdedit_ui as EDU

app = psdstudio.Studio()
app.add_doc(PSDImage.open(os.path.expanduser("~/abr_demo.psd")), os.path.expanduser("~/abr_demo.psd"))
app.update(); app.deiconify(); app.geometry("2080x1140+0+32"); app.update()
tab = app.current()
print("画布", tab.canvas.winfo_width(), tab.canvas.winfo_height(), "scale", round(tab.scale,3), "ox,oy", tab.ox, tab.oy, "doc", tab.psd.size)

def click(docx, docy):
    cx = docx * tab.scale + tab.ox
    cy = docy * tab.scale + tab.oy
    ev = types.SimpleNamespace(x=cx, y=cy, state=0)
    EDU.on_press(tab, ev); EDU.on_release(tab, ev)
    app.update()
    m = tab.selarr
    return 0 if m is None else int(np.asarray(m).sum()), (None if tab.sel is None else tuple(tab.sel))

def pick(tool_id):
    t = None
    for grp in app.toolbox.groups:
        for x in grp:
            if x["id"] == tool_id: t = x
    app.toolbox.select_by_id(t["id"]); app.update()
    return t

def mode(m):
    app.tool_opts.setdefault("单行选框工具", {}).setdefault("选区模式", "新选区")

pick("marquee-row"); print("工具 =", tab.tool_def["cn"])
app.tool_opts.setdefault("单行选框工具", {})["选区模式"] = "新选区"
print("单行·新选区  ", click(400, 300))
app.tool_opts["单行选框工具"]["选区模式"] = "添加到选区"
print("单行·添加到已有", click(400, 380))
app.tool_opts["单行选框工具"]["选区模式"] = "从选区减去"
print("单行·从已有删除", click(400, 300))
app.tool_opts["单行选框工具"]["选区模式"] = "与选区交叉"
print("单行·交叠      ", click(400, 380))
pick("marquee-col")
app.tool_opts.setdefault("单列选框工具", {})["选区模式"] = "新选区"
print("单列·新选区  ", click(200, 300))
app.tool_opts["单列选框工具"]["选区模式"] = "添加到选区"
print("单列·添加到已有", click(500, 300))
app.destroy(); print("ROWTEST-OK")
