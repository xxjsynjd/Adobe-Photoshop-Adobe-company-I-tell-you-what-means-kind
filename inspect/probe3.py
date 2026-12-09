import tkinter as tk
from tkinter import ttk
root = tk.Tk(); root.withdraw()
st = ttk.Style(root)
for th in ("clam", "alt", "classic"):
    st.theme_use(th)
    try:
        print(th, "layout:", root.tk.call("ttk::style", "layout", "TNotebook.Tab"))
        print(th, "tab options:", root.tk.call("ttk::style", "element", "options", "Notebook.tab"))
    except Exception as e:
        print(th, "ERR", e)
root.destroy()
