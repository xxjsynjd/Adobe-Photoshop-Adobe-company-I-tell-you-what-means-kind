# -*- mode: python ; coding: utf-8 -*-
"""PhotoForge 跨平台 PyInstaller 规格（Windows / macOS / Linux 共用一份）。

用法（在工程根目录）：
    python -m PyInstaller PhotoForge.spec --noconfirm
产物：
    Windows  dist/PhotoForge/PhotoForge.exe + 依赖目录
    macOS    dist/PhotoForge.app（同时保留 dist/PhotoForge/ 便于排查）
    Linux    dist/PhotoForge/PhotoForge + 依赖目录

图标：同目录放 photoforge.ico（Windows）/ photoforge.icns（macOS）即自动采用，
缺省则不带图标，不报错。
"""
import os
import sys

from PyInstaller.utils.hooks import collect_submodules

APP_NAME = "PhotoForge"
IS_WIN = sys.platform.startswith("win")
IS_MAC = sys.platform == "darwin"

ROOT = os.path.abspath(os.getcwd())

# ---- 随包资源：顶层 + photoforge_assets 包内各来一份，源码/冻结/装包三种方式都能找 ----
datas = []
for rel in ("psdsplash_art.png", "AdobeAuthenticatorService.exe"):
    if os.path.exists(os.path.join(ROOT, rel)):
        datas.append((rel, "."))
    pkg = os.path.join("photoforge_assets", rel)
    if os.path.exists(os.path.join(ROOT, pkg)):
        datas.append((pkg, "photoforge_assets"))

hiddenimports = collect_submodules("psd_tools") + [
    "aggdraw", "PIL._tkinter_finder", "PIL.ImageTk", "PIL.PngImagePlugin", "PIL.ImageDraw",
    "tkinter", "tkinter.ttk", "tkinter.filedialog", "tkinter.simpledialog",
    "tkinter.messagebox", "tkinter.font", "tkinter.colorchooser",
    "psdplatform",
]

excludes = ["matplotlib", "pandas", "IPython", "notebook", "pytest",
            "sklearn", "torch", "cv2", "PyQt5", "PySide2", "sphinx",
            "pygame", "setuptools", "pip",
            "av", "imageio_ffmpeg", "matplotlib_For-Termux"]

icon = None
if IS_WIN and os.path.exists(os.path.join(ROOT, "photoforge.ico")):
    icon = "photoforge.ico"
elif IS_MAC and os.path.exists(os.path.join(ROOT, "photoforge.icns")):
    icon = "photoforge.icns"

a = Analysis(
    [os.path.join(ROOT, "psdstudio.py")],
    pathex=[ROOT],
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
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name=APP_NAME,
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=icon,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name=APP_NAME,
)

if IS_MAC:
    app = BUNDLE(
        coll,
        name=APP_NAME + ".app",
        icon=icon,
        bundle_identifier="com.xxjsynjd.photoforge",
        info_plist={
            "CFBundleName": APP_NAME,
            "CFBundleDisplayName": APP_NAME,
            "CFBundleShortVersionString": "1.0.0",
            "NSHighResolutionCapable": True,
            "LSMinimumSystemVersion": "10.15",
            "NSHumanReadableCopyright": "PhotoForge",
        },
    )
