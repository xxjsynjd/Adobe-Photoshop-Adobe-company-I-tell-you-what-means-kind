# -*- coding: utf-8 -*-
import os, subprocess, time
from psd_tools import PSDImage
import psdstudio
p = os.path.expanduser("~/abr_demo.psd")
app = psdstudio.Studio()
app.add_doc(PSDImage.open(p), p)
app.update(); app.deiconify(); app.geometry("2010x1080+36+36"); app.update(); time.sleep(0.4)
app.ribbon.show("编辑"); app.update(); time.sleep(0.6)
subprocess.run(["import", "-window", "root", os.path.expanduser("~/ud1.png")])
app.destroy(); print("SHOT-OK")
