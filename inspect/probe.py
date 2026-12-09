import os, sys, types
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import psdstudio as ST, psdedit as E, psdedit_ui as EDU
from psd_tools import PSDImage
from PIL import Image

st = ST.Studio(); st.withdraw()
psd = PSDImage.open(os.path.expanduser("~/abr_demo.psd"))
tab = st.add_doc(psd, os.path.expanduser("~/abr_demo.psd"), select=True)
st.update()

brush_tool = [g for g in st.toolbox.groups if g[0]["id"] == "brush"][0][0]
EDU.set_tool(tab, brush_tool)

def ev(x, y, state=0):
    return types.SimpleNamespace(x=x, y=y, state=state, widget=tab.canvas)

print("press 前 sel=", tab.sel, "selarr=", tab.selarr, "sel_drag=", getattr(tab, "sel_drag", None))
EDU.on_press(tab, ev(600, 420))
for p in [(640, 400), (680, 380), (720, 370)]:
    EDU.on_motion_paint(tab, ev(*p))
EDU.on_release(tab, ev(720, 370))
st.update()
print("画笔后 sel=", tab.sel, "sel_drag=", getattr(tab, "sel_drag", None))
print("selrect items=", len(tab.canvas.find_withtag("selrect")))
print("stroke items=", len(tab.canvas.find_withtag("stroke")))
print("图层数=", len(list(tab.psd)))
print("状态栏=", st.statusbar.cget("text"))
