import numpy as np, os
from PIL import Image
from psd_tools import PSDImage
import psdedit as E
psd = PSDImage.new("RGB", (400, 300))
lay = E.add_pixel_layer(psd, Image.new("RGB", (400, 300), (200,60,60)), 0,0,"红层")
im,l,t = E.layer_pixels(lay); a=np.array(im); a[40:160,50:200,3]=0
E.replace_layer(psd, lay, Image.fromarray(a,"RGBA"), l, t)
p = os.path.expanduser("~/PSD-Tools/inspect/save_t.psd")
psd.save(p)
psd2 = PSDImage.open(p)
l2 = list(psd2)[0]
print("reload alpha@100,100", np.array(E.layer_pixels(l2)[0])[100,100])
