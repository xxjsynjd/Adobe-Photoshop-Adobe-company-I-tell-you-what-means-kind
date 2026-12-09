import os, tkinter as tk
os.environ.setdefault("DISPLAY", ":99")
import psdgradient as PG, psdgradient_ui as GDUI
root = tk.Tk(); root.geometry("300x200+0+0")
g = PG.presets()[7]
d = GDUI.GradientEditor(root, g)
d.sel = ("a", 1)
d._sync_all()
d.update_idletasks(); root.update()
os.system("import -window root ~/PSD-Tools/inspect/at1.png")
print("sel", d.sel, "alpha", d.grad.alphas[1], "var", d.var_alp.get(), "state", str(d.sp_alp.cget("state")))
d._set_alpha_of_sel(35)
print("after", d.grad.alphas[1], d.var_alp.get())
d.destroy(); root.destroy()
