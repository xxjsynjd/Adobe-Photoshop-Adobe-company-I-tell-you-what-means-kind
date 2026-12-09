# -*- coding: utf-8 -*-
import os, ctypes, subprocess, time
from psd_tools import PSDImage
import psdstudio
p = os.path.expanduser("~/abr_demo.psd")
app = psdstudio.Studio()
app.add_doc(PSDImage.open(p), p)
app.update(); app.deiconify(); app.geometry("2010x1080+36+36"); app.update(); time.sleep(0.8)

def x11_focus(win_id):
    x11 = ctypes.CDLL("libX11.so.6")
    x11.XOpenDisplay.restype = ctypes.c_void_p
    dpy = x11.XOpenDisplay(None)
    if not dpy:
        return "no display"
    x11.XSetInputFocus.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_int, ctypes.c_ulong]
    x11.XSetInputFocus(dpy, ctypes.c_ulong(win_id), 1, 0)   # RevertToPointerRoot, CurrentTime
    x11.XFlush.argtypes = [ctypes.c_void_p]
    x11.XFlush(dpy)
    return "ok"

def sh(*a):
    return subprocess.run(list(a), capture_output=True, text=True).stdout.strip()

got = []
app.bind_all("<Control-KeyPress-k>", lambda e: (got.append(1), print("GOT", flush=True)))
print("before:", sh("xdotool", "getwindowfocus", "getwindowname"))
print("x11_focus:", x11_focus(int(app.frame(), 16)))
time.sleep(0.2)
print("after:", sh("xdotool", "getwindowfocus"), sh("xdotool", "getwindowfocus", "getwindowname"))
subprocess.run(["xdotool", "key", "ctrl+k"])
time.sleep(0.4); app.update()
print("键盘送达 =", bool(got))
app.destroy(); print("KB3-OK")
