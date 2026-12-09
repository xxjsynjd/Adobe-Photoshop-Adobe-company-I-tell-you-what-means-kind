import os, subprocess
os.environ["DISPLAY"] = ":99"
import tkinter as tk
import psdgradient as PG
import psdgradient_ui as GDUI

root = tk.Tk()
root.geometry("120x80+0+0")
root.title("studio")
g = PG.presets()[0]
dlg = GDUI.GradientEditor(root, g)
def pump(n=6):
    for _ in range(n):
        root.update(); dlg.update()
dlg.geometry("+40+40")
pump()
subprocess.run(["import", "-window", "root", "ed1.png"])
# 换一条光谱预设
dlg.cur_pick = 7; dlg._on_pick(type("E", (), {"y": 7*26})())
pump()
subprocess.run(["import", "-window", "root", "ed2.png"])
print("state", dlg.grad.name, dlg.grad.smoothness, dlg.sel)
root.destroy()
