import os, subprocess, time
from psd_tools import PSDImage
import psdstudio, psdicons as ICO
p=os.path.expanduser("~/abr_demo.psd")
app=psdstudio.Studio(); app.add_doc(PSDImage.open(p),p)
app.update(); app.deiconify(); app.geometry("2010x1080+36+36"); app.update()
dots={}
for name, menu in app.ribbon._menus.items():
    for i in range(menu.index("end")+1):
        if menu.type(i)=="separator": continue
        lb=menu.entrycget(i,"label"); kd=ICO.kind_of(lb)
        if kd=="dot": dots.setdefault(name,[]).append((lb, menu.type(i)))
print("dot 残留:", dots if dots else "无")
for n, f in (("图层","ic9"),("滤镜","ic10"),("窗口","ic11")):
    app.ribbon.show(n); app.update(); time.sleep(0.35); app.update()
    subprocess.run(["import","-window","root",os.path.expanduser("~/"+f+".png")])
app.destroy(); print("OK")
