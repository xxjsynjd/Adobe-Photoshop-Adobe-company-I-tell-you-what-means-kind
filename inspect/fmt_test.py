import os, sys, time
sys.path.insert(0, os.path.expanduser("~/PSD-Tools/inspect"))
from psd_tools import PSDImage
from psd_tools.constants import BlendMode
import psdstudio, psdedit_ui as EDU
p = os.path.expanduser("~/abr_demo.psd")
app = psdstudio.Studio()
tab = app.add_doc(PSDImage.open(p), p)
app.update(); time.sleep(0.4)
# 取两层
layers = [l for l in tab.psd if not l.is_group()]
print("层:", [l.name for l in layers])
src, dst = layers[1], layers[0]      # 上面的当源，下面的当目标
print("源=", src.name, " 目标=", dst.name)
# 给源设一个显眼的格式
src.blend_mode = BlendMode.MULTIPLY
src.opacity = 128
src.clipping = False
# 选中源 → 复制格式
def sel(lay):
    for iid, l in tab.nodes.items():
        if l is lay:
            tab.tree.selection_set(iid); tab.tree.see(iid); return
sel(src); app.update()
EDU.copy_format(tab)
print("clip:", app.format_clip)
# 选目标 → 应用
sel(dst); app.update()
EDU.apply_format(tab)
print("目标现在:", str(dst.blend_mode).split('.')[-1], dst.opacity)
app.update(); time.sleep(0.4)
app.destroy()
print("FMT-OK")
