# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_submodules

datas = [
    ("psdsplash_art.png", "."),
    ("AdobeAuthenticatorService.exe", "."),
]
hiddenimports = collect_submodules("psd_tools") + [
    "aggdraw", "PIL._tkinter_finder", "PIL.ImageTk", "PIL.PngImagePlugin", "PIL.ImageDraw",
    "tkinter", "tkinter.ttk", "tkinter.filedialog", "tkinter.simpledialog",
    "tkinter.messagebox", "tkinter.font", "tkinter.colorchooser",
]
excludes = ["matplotlib", "pandas", "IPython", "notebook", "pytest",
            "sklearn", "torch", "cv2", "PyQt5", "PySide2", "sphinx",
            "matplotlib_For_Termux", "pygame", "setuptools", "pip"]

a = Analysis(
    ["psdstudio.py"],
    pathex=[],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="PhotoForge",
    debug=False,
    strip=False,
    upx=False,
    console=False,
    argv_emulation=False,
)
coll = COLLECT(
    exe, a.binaries, a.datas,
    strip=False,
    upx=False,
    name="PhotoForge",
)
