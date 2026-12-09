import tkinter as tk
from tkinter import ttk
root = tk.Tk(); root.withdraw()
st = ttk.Style(root)
print("theme =", st.theme_use())
print("themes =", st.theme_names())
print("layout TNotebook.Tab =", root.tk.call("ttk::style", "layout", "TNotebook.Tab"))
print("element options =", root.tk.call("ttk::style", "element", "options", "Notebook.padding"))
try:
    img = tk.PhotoImage(width=8, height=8); img.put("#185ABD", to=(0,0,8,8))
    root.tk.call("ttk::style", "element", "create", "TestLine", "image", img, "-sticky", "ew")
    print("element_create OK")
except Exception as e:
    print("element_create FAIL", e)
root.destroy()
