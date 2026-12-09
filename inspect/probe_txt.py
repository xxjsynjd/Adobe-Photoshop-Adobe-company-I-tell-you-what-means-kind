# -*- coding: utf-8 -*-
import os
from psd_tools import PSDImage
p = os.path.expanduser("~/abr_demo.psd")
psd = PSDImage.open(p)
def walk(ls, d=0):
    for l in ls:
        k = getattr(l, "kind", None)
        print("  "*d, l.name, "| kind =", k, "| 可见", l.visible, "| 尺寸", l.width, l.height)
        if hasattr(l, "__iter__"):
            try: walk(list(l), d+1)
            except Exception: pass
walk(list(psd))
print("共", len(list(psd)), "个顶层图层")
