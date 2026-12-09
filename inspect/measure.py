import sys, time, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import psdstudio as ST
import psdedit as E
import psdedit_ui as EDU
from PIL import Image

def T(label, fn):
    t0 = time.time(); r = fn(); dt = time.time() - t0
    print(f"{label:28s} {dt*1000:8.0f} ms", flush=True); return r

st = T("Studio()", lambda: ST.Studio())
st.withdraw()
tab = T("open_doc", lambda: st.open_doc(os.path.expanduser("~/abr_demo.psd"), select=True))
st.update_idletasks(); st.update()
T("tab.render()", lambda: tab.render())
T("tab.refresh()", lambda: tab.refresh())
T("load_source(None)", lambda: tab.load_source(None))
T("E.snapshot", lambda: E.snapshot(tab.psd))
T("after_edit", lambda: EDU.after_edit(tab, note="测"))

# 选画刷，画一笔 30 个采样点
TOOL = [g for g in st.toolbox.groups if g[0]["id"] == "brush"][0][0]
T("ToolBox._apply(brush)", lambda: st.toolbox._apply(TOOL))
lay = E.add_pixel_layer(tab.psd, Image.new("RGBA", tab.psd.size, (0,0,0,0)), 0, 0, "测笔层")
tab.refresh()
pts = [(100 + 8*i, 120 + 3*i) for i in range(30)]
brush = st.current_brush()
T("brush_stroke(30pts)", lambda: E.brush_stroke(tab.psd, lay, pts, brush, None))
T("after_edit(画完)", lambda: EDU.after_edit(tab, lay, note="画笔"))
T("push_undo", lambda: EDU.push_undo(tab))
T("zoom 1.1", lambda: tab.zoom(1.1))
T("sel_mask 矩形", lambda: E.sel_mask(tab.psd.size, (10, 10, 200, 200)))
print("done", flush=True)
