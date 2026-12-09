# -*- coding: utf-8 -*-
import os, types
from psd_tools import PSDImage
import psdstudio, psdedit_ui as EDU

app = psdstudio.Studio()
app.add_doc(PSDImage.open(os.path.expanduser("~/abr_demo.psd")), os.path.expanduser("~/abr_demo.psd"))
app.update(); app.deiconify()
app.geometry("2080x1140+0+32"); app.update()
tab = app.current()
tool = None
for grp in app.toolbox.groups:
    for t in grp:
        if t["cn"] == "矩形选框工具": tool = t
app.toolbox.select_by_id(tool["id"]); app.update()

def E(x, y):
    return types.SimpleNamespace(x=x, y=y, widget=tab.canvas, state=0, num=1,
                                 x_root=x, y_root=y, delta=0)

def draw(x0, y0, x1, y1):
    EDU.on_press(tab, E(x0, y0)); EDU.on_motion_paint(tab, E(x1, y1)); EDU.on_release(tab, E(x1, y1))
    app.update()

app.tool_opts.setdefault("矩形选框工具", {})["选区模式"] = "添加到选区"
app.options.sync(); app.update()
draw(150, 120, 400, 330)
draw(330, 230, 560, 430)
app.mainloop()
