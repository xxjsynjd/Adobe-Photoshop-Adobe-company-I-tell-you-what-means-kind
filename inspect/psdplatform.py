"""psdplatform —— 跨平台适配层：配置目录、外链打开、窗口管理能力探测。

只依赖标准库，不 import tkinter（避免无显示环境下导入即崩）。
Windows / macOS / Linux 三种目标平台共用同一套上层代码：
    · 配置目录：Termux 前缀 → 各平台标准位置 → 应用目录（便携安装兜底）
    · 外链打开：startfile / open / xdg-open
    · 窗口装饰：只有 Linux + X11（且装了 libX11）才走 _MOTIF_WM_HINTS 那套
"""
import os
import shutil
import subprocess
import sys

IS_WIN = sys.platform.startswith("win")
IS_MAC = sys.platform == "darwin"
IS_LINUX = sys.platform.startswith("linux")

APP_DIR_NAME = "PhotoForge"


# ---------------- 路径 ----------------

def termux_prefix():
    """Termux 的安装前缀；非 Termux 环境返回 None。"""
    p = os.environ.get("PREFIX")
    if p and os.path.isdir(p) and os.path.isdir("/data/data/com.termux/files/usr"):
        return p
    if os.path.isdir("/data/data/com.termux/files/usr"):
        return "/data/data/com.termux/files/usr"
    return None


def config_dir(app_dir):
    """配置目录：PHOTOFORGE_HOME > Termux 前缀 > 平台标准目录 > 应用目录。

    app_dir 是调用方给出的「应用所在目录」，最后一档兜底用它是为了便携版
    （解压即用、把设置放在程序旁边）仍然成立。
    """
    env = os.environ.get("PHOTOFORGE_HOME")
    if env:
        return os.path.abspath(os.path.expanduser(env))
    p = termux_prefix()
    if p:
        return os.path.join(p, "etc", APP_DIR_NAME)
    if IS_WIN:
        base = os.environ.get("APPDATA") or os.path.join(os.path.expanduser("~"), "AppData", "Roaming")
    elif IS_MAC:
        base = os.path.join(os.path.expanduser("~"), "Library", "Application Support")
    else:
        base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    cand = os.path.join(base, APP_DIR_NAME)
    try:
        os.makedirs(cand, exist_ok=True)
        return cand
    except OSError:
        return os.path.join(app_dir, "settings")


def app_dir():
    """应用所在目录：冻结后取可执行文件旁边，源码运行取本模块目录。"""
    exe = sys.executable if getattr(sys, "frozen", False) else __file__
    return os.path.dirname(os.path.abspath(exe))


def plugin_root():
    """滤镜/增效插件目录：Termux 沿用老路径，桌面平台放到配置目录下的 plugins。"""
    p = termux_prefix()
    if p:
        return os.path.join(p, "lib", "Adobe-Photoshop-OpenSource-Edition", "PSDem")
    return os.path.join(config_dir(app_dir()), "plugins")


def cache_dir(app_dir):
    """缓存/临时目录：Windows 用 LOCALAPPDATA，mac/Linux 用 XDG 缓存。"""
    if IS_WIN:
        base = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), "AppData", "Local")
        cand = os.path.join(base, APP_DIR_NAME)
    elif IS_MAC:
        cand = os.path.join(os.path.expanduser("~"), "Library", "Caches", APP_DIR_NAME)
    else:
        base = os.environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache")
        cand = os.path.join(base, APP_DIR_NAME)
    try:
        os.makedirs(cand, exist_ok=True)
        return cand
    except OSError:
        return app_dir


# ---------------- 外链 / 打开文件 ----------------

def python_exe():
    """外部 python 解释器，用来跑 -c 小片段。

    冻结（PyInstaller）后 sys.executable 就是应用自身，拿它跑 -c 会把 GUI 再拉一遍，
    所以必须找真正的解释器。
    """
    if not getattr(sys, "frozen", False):
        return sys.executable
    for name in ("python3", "python"):
        p = shutil.which(name)
        if p:
            return p
    for p in ("/usr/bin/python3", "/usr/local/bin/python3"):
        if os.path.exists(p):
            return p
    return None


def open_path(path, target=None):
    """用系统默认程序打开文件或目录；返回是否成功。"""
    try:
        if IS_WIN:
            os.startfile(path)                                     # noqa: S606
            return True
        if IS_MAC:
            args = ["open"] + (["-a", target] if target else []) + [path]
            subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return True
        opener = "termux-open" if termux_prefix() and shutil.which("termux-open") else "xdg-open"
        if shutil.which(opener):
            subprocess.Popen([opener, path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return True
    except Exception:
        pass
    return False


# ---------------- 窗口管理能力 ----------------

def x11_session():
    """是否 Linux + X11 会话（Wayland 下 xprop/XChangeProperty 那套不可靠）。"""
    if not IS_LINUX:
        return False
    if os.environ.get("WAYLAND_DISPLAY"):
        return False
    return bool(os.environ.get("DISPLAY"))


def has_x11_libs():
    """能否走 _MOTIF_WM_HINTS 那套。

    注意：**绝不能在 Tk 进程里 ctypes 加载 libX11**——Tk 自己持有一份 Xlib，
    同进程再 load 一份会让 xcb 的请求序号错乱，直接 abort
    （[xcb] Unknown sequence number while appending request）。
    所以这里只探测外部工具，真正的 XChangeProperty 交给子进程做。
    """
    if not x11_session():
        return False
    return bool(shutil.which("xwininfo") or shutil.which("xprop"))


def which(name):
    """找可执行文件：PATH 里找不到再补 $PREFIX/bin（Termux 的子进程有时环境缺 PATH）。"""
    exe = shutil.which(name)
    if exe:
        return exe
    pre = termux_prefix()
    if pre:
        cand = os.path.join(pre, "bin", name)
        if os.path.isfile(cand) and os.access(cand, os.X_OK):
            return cand
    return None


def has_x_tools():
    """xprop / xwininfo 是否在 PATH 里（读工作区、找窗口用）。"""
    if not x11_session():
        return False
    return bool(shutil.which("xprop") or shutil.which("xwininfo"))


# ---------------- 字体 ----------------

UI_CANDIDATES = [
    ("Microsoft YaHei UI", "Microsoft YaHei"),      # Windows
    ("PingFang SC", "Hiragino Sans GB"),            # macOS
    ("Noto Sans CJK SC", "Source Han Sans SC", "WenQuanYi Micro Hei", "Droid Sans Fallback"),
    ("Segoe UI", "Helvetica Neue", "DejaVu Sans"),
]

_ui_family = ""


def ui_family(root=None):
    """挑一个本机真的装了的界面字体；探测一次就记住。"""
    global _ui_family
    if _ui_family:
        return _ui_family
    fams = set()
    if root is not None:
        try:
            import tkinter.font as tkfont
            fams = {f for f in tkfont.families(root)}
        except Exception:
            fams = set()
    for group in UI_CANDIDATES:
        for name in group:
            if not fams or name in fams:
                _ui_family = name
                return _ui_family
    _ui_family = "TkDefaultFont"
    return _ui_family


def summary():
    """给启动日志/关于窗口用的一句话平台描述。"""
    plat = "Windows" if IS_WIN else ("macOS" if IS_MAC else "Linux")
    if termux_prefix():
        return "%s · Termux" % plat
    if x11_session():
        return "%s · X11" % plat
    return plat


# ---------------- Termux / Android：作业控制与后台冻结 ----------------

def _termux_cmd(name):
    """在 Termux 里找 termux-* 小工具；找不到返回 None。"""
    if not termux_prefix():
        return None
    exe = shutil.which(name)
    if exe:
        return exe
    cand = os.path.join(termux_prefix(), "bin", name)
    return cand if os.path.isfile(cand) else None


def guard_termux_signals(app=None):
    """安卓上 Ctrl+Z 停住 GUI，再 bg 回来常被 cgroup freezer 冻死。

    · 忽略 SIGTSTP / SIGTTIN / SIGTTOU：Ctrl+Z 不再把进程挂起，也不会有
      「后台进程往 tty 写 → SIGTTOU」这套半停机状态；
    · 收到 SIGCONT 时把窗口补一次重排重绘，万一被别的手段停过也能自己醒过来。
    只在 Termux/安卓生效，其它平台照旧交给 shell 的作业控制。
    """
    if os.environ.get("PHOTOFORGE_JOBGUARD") == "1":      # 手动开关，便于排查
        return _install_job_guards(app)
    if not (termux_prefix() or sys.platform.startswith("linux") and _is_android()):
        return False
    return _install_job_guards(app)


def is_android():
    """当前是不是跑在安卓（Termux）上：桌面平台返回 False。"""
    try:
        return "android" in (os.uname().release or "").lower() or os.path.isdir("/system/app")
    except Exception:
        return False


_is_android = is_android      # 老名字保留，内部老代码还在用


def _install_job_guards(app=None):
    import signal
    ok = False
    for name in ("SIGTSTP", "SIGTTIN", "SIGTTOU", "SIGHUP"):
        sig = getattr(signal, name, None)
        if sig is None:
            continue
        try:
            signal.signal(sig, signal.SIG_IGN)
            ok = True
        except Exception:
            pass

    def _on_cont(_signum, _frame):
        # 信号处理里别直接碰 Tk，挪到事件循环里做
        if app is None:
            return
        def _wake():
            try:
                app.update_idletasks()
                app.deiconify()
                app.event_generate("<Expose>", when="tail")
            except Exception:
                pass
        try:
            app.after(0, _wake)
        except Exception:
            pass

    try:
        signal.signal(signal.SIGCONT, _on_cont)
    except Exception:
        pass
    return ok


def wake_lock(on=True):
    """跑 GUI 期间握住 Termux 的 wake lock，避免退到后台被系统冻住。"""
    if not termux_prefix():
        return False
    cmd = _termux_cmd("termux-wake-lock" if on else "termux-wake-unlock")
    if not cmd:
        return False
    try:
        subprocess.Popen([cmd], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True)
        if on:
            import atexit
            atexit.register(lambda: wake_lock(False))
        return True
    except Exception:
        return False
