"""PhotoForge 随包资源（启动插画 + 兼容模式检测脚本）。

pip 安装后模块在 site-packages，这两个文件跟着本包一起进 site-packages，
由 psdres.res() / psdstudio._res_path() 在模块目录找不到时回退到这里。
"""
import os


def path(name):
    """返回本包目录下资源文件的绝对路径（不存在则返回 None）。"""
    p = os.path.join(os.path.dirname(os.path.abspath(__file__)), name)
    return p if os.path.exists(p) else None
