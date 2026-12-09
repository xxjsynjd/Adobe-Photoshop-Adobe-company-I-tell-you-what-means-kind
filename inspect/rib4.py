import os, subprocess, time
from psd_tools import PSDImage
import psdstudio
p=os.path.expanduser("~/abr_demo.psd")
app=psdstudio.Studio(); app.add_doc(PSDImage.open(p),p)
app.update(); app.deiconify(); app.geometry("2010x1080+36+36"); app.update()
print("ribbon 高 =", app.ribbon.winfo_height())
subprocess.run(["import","-window","root",os.path.expanduser("~/ic4.png")])
app.ribbon.show("图像"); app.update(); time.sleep(0.3); app.update()
subprocess.run(["import","-window","root",os.path.expanduser("~/ic5.png")])
app.ribbon.show("图层"); app.update(); time.sleep(0.3); app.update()
subprocess.run(["import","-window","root",os.path.expanduser("~/ic6.png")])
app.destroy(); print("OK")
