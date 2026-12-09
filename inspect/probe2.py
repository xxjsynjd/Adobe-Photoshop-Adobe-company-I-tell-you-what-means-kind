import tkinter as tk
from tkinter import ttk
root = tk.Tk(); root.withdraw()
for el in ("Notebook.tab", "Notebook.padding", "Notebook.label", "Notebook.client"):
    try:
        print(el, "=>", root.tk.call("ttk::style", "element", "options", el))
    except Exception as e:
        print(el, "ERR", e)
root.destroy()
