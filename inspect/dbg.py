import numpy as np
from PIL import Image
from psd_tools import PSDImage
import psdedit as E

psd = PSDImage.new("RGB", (400, 300))
lay = E.add_pixel_layer(psd, Image.new("RGB", (400, 300), (200, 60, 60)), 0, 0, "红层")
im, left, top = E.layer_pixels(lay)
arr = np.array(im)
print("arr shape", arr.shape, "alpha@100,100", arr[100,100,3])
mask = np.zeros((300,400), bool); mask[40:160, 50:200] = True
sub = mask  # 同尺寸
arr[...,3] = np.where(sub, 0, arr[...,3])
print("arr after clear alpha@100,100", arr[100,100,3])
new = E.replace_layer(psd, lay, Image.fromarray(arr, "RGBA"), left, top)
im2 = E.layer_pixels(new)[0]
print("readback alpha@100,100", np.array(im2)[100,100], "psd layers", [l.name for l in psd])
comp = np.array(psd.composite().convert("RGBA"))
print("composite", comp[100,100])
