# -*- coding: utf-8 -*-
import os, subprocess, time
from psd_tools import PSDImage
import psdstudio, psdoptions as OPT
p = os.path.expanduser("~/abr_demo.psd")
app = psdstudio.Studio()
app.add_doc(PSDImage.open(p), p)
app.update(); app.deiconify(); app.geometry("2080x1140+0+32"); app.update()
OPT.apply_tab_theme(app, "Microsoft Office Operation Panel", note=False)
app.update(); time.sleep(0.4); app.update()
print("文件块 =", app.nb._file_hit, " 主题 =", app.tab_theme)
subprocess.run(["import", "-window", "root", os.path.expanduser("~/bs7.png")])
# 点文件块 → 文件页
app.nb.header.event_generate("<Button-1>", x=int(sum(app.nb._file_hit)/2), y=16)
app.update(); time.sleep(0.4)
print("文件页可见 =", app.backstage.winfo_ismapped(), " 项 =", app.backstage.item)
subprocess.run(["import", "-window", "root", os.path.expanduser("~/bs8.png")])
app.destroy(); print("FT-OK")
