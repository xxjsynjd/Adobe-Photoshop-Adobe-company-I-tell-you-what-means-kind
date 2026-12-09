import numpy as np
from PIL import Image
from psd_tools import PSDImage
import psdedit as E, psdedit_ui as EDU

psd = PSDImage.new("RGB", (400, 300))
lay = E.add_pixel_layer(psd, Image.new("RGB", (400, 300), (200, 60, 60)), 0, 0, "红层")

class St:
    def status(self, m): print("[status]", m)
class Tree:
    def selection(self): return ()
class Tab:
    def __init__(self):
        self.psd = psd; self.studio = St(); self.styles = {}; self.sel = (50, 40, 200, 160)
        self.selarr = None; self.nodes = {}; self.tree = Tree(); self.undo = []; self.redo = []
        self.locks = {}; self.paths = {}
    def mark_dirty(self): pass
    def refresh(self): pass
    def load_source(self, l): pass
    def after(self, *a, **k): pass
tab = Tab()
ok = EDU.clear_selection(tab)
print("ret", ok)
p = E.layer_pixels(EDU.active_layer(tab))[0]
a = np.array(p)
print("after alpha @100,100 =", a[100, 100], " @10,10 =", a[10, 10])
comp = np.array(tab.psd.composite().convert("RGBA"))
print("composite @100,100 =", comp[100, 100], " @10,10 =", comp[10, 10])
