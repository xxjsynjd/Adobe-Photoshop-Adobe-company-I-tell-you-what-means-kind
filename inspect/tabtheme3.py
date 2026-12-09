# -*- coding: utf-8 -*-
import os, subprocess, time
from psd_tools import PSDImage
import psdstudio, psdoptions as OPT
p = os.path.expanduser("~/abr_demo.psd")
app = psdstudio.Studio()
for _ in range(2):
    app.add_doc(PSDImage.open(p), p)
app.update(); app.deiconify(); app.geometry("2080x1140+0+32"); app.update()
def shot(n):
    app.update(); time.sleep(0.35); app.update()
    subprocess.run(["import", "-window", "root", os.path.expanduser(n)])
print("起始 当前 =", app.nb.select())
app.nb.select(app.docs[0])
print("select(第一个) 后 =", app.nb.select(), " mapped =", [d.winfo_ismapped() for d in app.docs])
OPT.apply_tab_theme(app, "Microsoft Office Operation Panel", note=False)
app.update(); time.sleep(0.3)
center = [int((a+b)/2) for a, b in app.nb._hit.values()]
app.nb.header.event_generate("<Button-1>", x=center[1], y=16)
app.update(); time.sleep(0.25)
print("点第二标签后 当前 =", app.nb.select(), " mapped =", [d.winfo_ismapped() for d in app.docs])
shot("~/tb5.png")
app.nb.header.event_generate("<Button-1>", x=center[0], y=16)
app.update(); time.sleep(0.25)
print("点第一标签后 当前 =", app.nb.select(), " mapped =", [d.winfo_ismapped() for d in app.docs])
shot("~/tb6.png")
print("状态栏 =", app.statusbar.cget("text"))
app.destroy(); print("TB3-OK")
