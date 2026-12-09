import os, sys, subprocess, types
sys.path.insert(0, os.path.expanduser("~/PSD-Tools/inspect"))
os.environ.setdefault("DISPLAY", ":99")
from PIL import Image
from psd_tools import PSDImage
import psdstudio as S, psdedit as E
st = S.Studio(); st.update()
psd = PSDImage.new("RGB", (1200, 800))
E.add_pixel_layer(psd, Image.new("RGBA",(1200,800),(236,236,236,255)),0,0,"背景")
E.add_pixel_layer(psd, Image.new("RGBA",(420,320),(52,120,200,255)),80,80,"素材")
t = st.add_doc(psd, select=True)
st.geometry("1400x900+0+0"); st.update(); t.fit(); st.update()
def dump(p):
    m = p._build_menu()
    out=[]
    for i in range(m.index("end")+1):
        if m.type(i)=="separator": out.append("-"); continue
        lbl=m.entrycget(i,"label")
        out.append(lbl)
        if m.type(i)=="cascade":
            sub=m.nametowidget(m.entrycget(i,"menu"))
            out.append("[" + " / ".join(sub.entrycget(j,"label") for j in range(sub.index("end")+1) if sub.type(j)!="separator") + "]")
    p._menu=m
    return out
for k in ("tools","layers","info"):
    print(k, dump(st.docks.panels[k]))
lp = st.docks.panels["layers"]; m=lp._build_menu(); lp._menu=m
m.post(lp.winfo_rootx()+10, lp.winfo_rooty()+55); st.update()
st.after(300, lambda: subprocess.run("import -window root ~/m_menu.png", shell=True))
st.after(500, m.unpost)
st.after(700, lambda: (lp._hide(), st.update()))
st.after(900, lambda: print("隐藏后 canvas", t.canvas.winfo_width(), "mapped", lp.winfo_ismapped()))
st.after(1100, lambda: (setattr(lp,"hidden",False), st.docks.relayout(), st.update()))
st.after(1300, lambda: print("恢复后 canvas", t.canvas.winfo_width(), "mapped", lp.winfo_ismapped()))
st.after(1500, lambda: (st.docks.panels["info"]._set_unit("英寸"), t.on_motion(types.SimpleNamespace(x=400,y=300)), st.info_panel.refresh()))
st.after(1700, lambda: print("英寸光标", st.info_panel.vars["cursor"].get()))
st.after(2000, st.destroy); st.mainloop()
