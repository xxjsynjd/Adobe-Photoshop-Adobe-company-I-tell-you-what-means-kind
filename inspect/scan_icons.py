import os
from psd_tools import PSDImage
import psdstudio, psdicons as ICO
p = os.path.expanduser("~/abr_demo.psd")
app = psdstudio.Studio()
app.add_doc(PSDImage.open(p), p); app.update()
dots = {}
for name, menu in app.ribbon._menus.items():
    try:
        n = menu.index("end")
    except Exception:
        continue
    for i in range(n + 1):
        try:
            if menu.type(i) != "command":
                continue
            lb = menu.entrycget(i, "label")
        except Exception:
            continue
        if ICO.kind_of(lb) == "dot":
            dots.setdefault(name, []).append(lb)
for k, v in dots.items():
    print(k, "→", v)
print("总计", sum(len(v) for v in dots.values()))
app.destroy()
