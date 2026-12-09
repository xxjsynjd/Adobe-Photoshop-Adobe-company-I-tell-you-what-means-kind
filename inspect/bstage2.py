# -*- coding: utf-8 -*-
import os, subprocess, time
from psd_tools import PSDImage
import psdstudio, psdoptions as OPT
p = os.path.expanduser("~/abr_demo.psd")
app = psdstudio.Studio()
app.add_doc(PSDImage.open(p), p)
app.update(); app.deiconify(); app.geometry("2080x1140+0+32"); app.update()
bs = app.backstage
bs.open("打开"); app.update(); time.sleep(0.3); app.update()
print("Backstage =", bs.winfo_width(), bs.winfo_height(), " ismapped =", bs.winfo_ismapped())
print("left =", bs.left.winfo_width(), bs.left.winfo_height(), " x,y =", bs.left.winfo_x(), bs.left.winfo_y())
print("right=", bs.right.winfo_width(), bs.right.winfo_height())
print("app =", app.winfo_width(), app.winfo_height(), " nb =", app.nb.winfo_width(), app.nb.winfo_height())
subprocess.run(["import", "-window", "root", os.path.expanduser("~/bs5.png")])
bs.close(); app.update()
print("关闭后 菜单栏 =", bool(app.cget("menu")), " backstage 可见 =", bs.winfo_ismapped())
app.destroy(); print("OK2")
