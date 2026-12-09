# -*- coding: utf-8 -*-
import os, subprocess, time
from psd_tools import PSDImage
import psdstudio
p = os.path.expanduser("~/PSD-Tools/samples/text.psd")
app = psdstudio.Studio()
psd = PSDImage.open(p)
tab = app.add_doc(psd, p)
app.update(); app.deiconify(); app.geometry("2010x1080+36+36"); app.update(); time.sleep(0.8)
print("图层：")
for l in psd: print("   ", l.name, getattr(l, "kind", None))
# 找到文字图层并选中
def find_type(ls):
    for l in ls:
        if getattr(l, "kind", None) == "type":
            return l
        try:
            r = find_type(list(l))
            if r: return r
        except Exception: pass
    return None
tl = find_type(psd)
print("文字图层 =", tl.name if tl else None)
if tl is not None:
    app.sync_context_tab(tl)
    app.update(); time.sleep(0.5)
    print("ctx =", app.ribbon.ctx, " 当前子标签 =", app.ribbon.ctx_cur)
    subprocess.run(["import", "-window", "root", os.path.expanduser("~/cx1.png")])
    app.ribbon.show_ctx("格式")
    app.update(); time.sleep(0.4)
    subprocess.run(["import", "-window", "root", os.path.expanduser("~/cx2.png")])
    # 取消选中 → 上下文组应消失
    app.sync_context_tab(None)
    app.update(); time.sleep(0.4)
    print("取消后 ctx =", app.ribbon.ctx)
    subprocess.run(["import", "-window", "root", os.path.expanduser("~/cx3.png")])
app.destroy(); print("CTX-OK")
