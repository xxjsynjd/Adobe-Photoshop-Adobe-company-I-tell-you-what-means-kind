import os, subprocess, time
from psd_tools import PSDImage
import psdstudio, psdicons as ICO
p=os.path.expanduser("~/abr_demo.psd")
app=psdstudio.Studio(); app.add_doc(PSDImage.open(p),p)
app.update(); app.deiconify(); app.geometry("2010x1080+36+36"); app.update()
dots={}
for name, menu in app.ribbon._menus.items():
    for i in range(menu.index("end")+1):
        if menu.type(i) == "separator": continue
        lb = menu.entrycget(i,"label")
        if ICO.kind_of(lb)=="dot": dots.setdefault(name,[]).append(lb)
print("仍无图标:", dots)
app.ribbon.show("图层"); app.update(); time.sleep(0.3); app.update()
subprocess.run(["import","-window","root",os.path.expanduser("~/ic7.png")])
app.ribbon.show("选择"); app.update(); time.sleep(0.3); app.update()
subprocess.run(["import","-window","root",os.path.expanduser("~/ic8.png")])
app.destroy(); print("OK")
