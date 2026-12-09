"""资源定位：源码运行时用模块目录，PyInstaller 冻结后走 sys._MEIPASS。"""
import os
import sys


def base_dir():
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        return meipass
    return os.path.dirname(os.path.abspath(__file__))


def _pkg_res(name):
    """pip 安装后的回退：资源跟着 photoforge_assets 包一起进了 site-packages。"""
    try:
        import photoforge_assets
        p = os.path.join(os.path.dirname(os.path.abspath(photoforge_assets.__file__)), name)
        if os.path.exists(p):
            return p
    except Exception:
        pass
    return None


def res(name):
    p = os.path.join(base_dir(), name)
    if os.path.exists(p):
        return p
    return _pkg_res(name) or p
