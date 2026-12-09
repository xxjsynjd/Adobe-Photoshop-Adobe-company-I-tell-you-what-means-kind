#!/python3
"""psdconfig —— PhotoForge 的配置文件（settings.json）：主题、颜色、工具参数、窗口、最近文件。

存放位置按「安装前缀优先」的顺序找：
    1. 环境变量 PHOTOFORGE_HOME 指定的目录
    2. $PREFIX/etc/PhotoForge          ← Termux 里就是 /data/data/com.termux/files/usr/etc/PhotoForge
    3. <应用所在目录>/settings          ← 普通桌面 / 便携安装

纯数据模块，不碰 Tk；读写都做原子替换，文件坏了自动备份成 .bad-时间戳 再回默认值。
"""
import copy
import json
import os
import sys
import time

APP_DIR_NAME = "PhotoForge"
FILE_NAME = "settings.json"
VERSION = 1

# 默认配置：新装 / 配置损坏 / 缺字段时都以它兜底
DEFAULTS = {
    "version": VERSION,
    "theme": {
        "current": "",              # 空 = 用 psdoptions.DEFAULT_TAB_THEME
        "custom": {},               # 自定主题：{名字: 主题配置字典}
    },
    "canvas": {
        "fg": "#000000",
        "bg": "#FFFFFF",
    },
    "ui": {
        "geometry": "",             # "1520x920+100+60"；空 = 自动居中
        "restore": True,            # 启动时是否恢复上次窗口大小/位置
        "zoom": 1.0,
    },
    "tools": {
        "opts": {},                 # 选项栏各工具参数（studio.tool_opts）
        "auto_select": True,        # 移动工具：自动选择图层
        "show_transform": True,     # 移动工具：显示变换控件
    },
    "files": {
        "last_dir": "",
        "recent": [],               # 最近打开的文件，按 recent_max 截断
        "recent_max": 10,           # 最近文件数量
        "auto_recover": True,
        "autosave_min": 5,          # 自动恢复间隔（分钟），0 = 不自动存
    },
    "general": {
        "interpolation": "双三次较平滑",
        "color_picker": "系统",
        "show_splash": False,
    },
    "interface": {
        "brightness": "浅色",
        "status_hex": True,
        "status_elapsed": True,
    },
    "workspace": {
        "remember_tool": True,
        "last_tool": "",
        "panel_style": "标准",
    },
    "notify": {
        "enabled": True,
        "timeout_ms": 3000,
    },
    "history": {
        "undo_steps": 10,           # 与 psdedit_ui.UNDO_MAX 对齐
        "undo_mb": 240,             # 与 psdedit_ui.UNDO_BYTES 对齐
    },
    "export": {
        "format": "PNG",
        "quality": 90,
    },
    "performance": {
        "cache_mb": 512,
        "gpu": False,
    },
    "scratch": {
        "dir": "",
    },
    "cursors": {
        "paint": "默认（方块）",
    },
    "transparency": {
        "checker": 8,
        "gamut_warning": False,
        "gamut_color": "#808080",
    },
    "units": {
        "ruler": "像素",
        "column": 1,
    },
    "guides": {
        "show": False,
        "grid_size": 50,
        "grid_color": "#808080",
        "snap": False,
    },
    "plugins": {
        "brush_file": "~/.psdstudio_brushes.npz",
        "auto_load": True,
    },
    "type": {
        "font": "思源黑体",
        "size": 48,
    },
    "preview": {
        "noise_gradient": False,
    },
    "gradient": {},                 # 渐变工具的最后一次设置（类型/模式/不透明度…）
}


# ---------------- 路径 ----------------

def app_dir():
    exe = sys.executable if getattr(sys, "frozen", False) else __file__
    return os.path.dirname(os.path.abspath(exe))


def _plat():
    try:
        import psdplatform
        return psdplatform
    except Exception:
        return None


def prefix_dir():
    """Termux 的安装前缀；桌面环境没有 PREFIX 就返回 None。"""
    p = os.environ.get("PREFIX")
    if p and os.path.isdir(p):
        return p
    if os.path.isdir("/data/data/com.termux/files/usr"):
        return "/data/data/com.termux/files/usr"
    return None


def home_dir():
    """配置目录：PHOTOFORGE_HOME > $PREFIX/etc/PhotoForge > <应用目录>/settings。"""
    env = os.environ.get("PHOTOFORGE_HOME")
    if env:
        return os.path.abspath(os.path.expanduser(env))
    p = prefix_dir()
    if p:
        return os.path.join(p, "etc", APP_DIR_NAME)
    mod = _plat()
    if mod is not None:
        try:
            return mod.config_dir(app_dir())
        except Exception:
            pass
    return os.path.join(app_dir(), "settings")


def path():
    return os.path.join(home_dir(), FILE_NAME)


def ensure_dir():
    d = home_dir()
    try:
        os.makedirs(d, exist_ok=True)
        return True
    except Exception:
        return False


# ---------------- 读写 ----------------

def _merge(base, over):
    """把 over 合并进 base 的副本（dict 递归，其它类型直接覆盖）。"""
    out = copy.deepcopy(base)
    if not isinstance(over, dict):
        return out
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def defaults():
    return copy.deepcopy(DEFAULTS)


_LAST = None          # 最近一次 load() 的配置；给不方便传 cfg 的模块当兜底


def load():
    """读配置；不存在就返回默认值（不写盘），文件坏了先备份再回默认。"""
    global _LAST
    cfg = _load_impl()
    _LAST = cfg
    return cfg


def _load_impl():
    p = path()
    if not os.path.exists(p):
        return defaults()
    try:
        with open(p, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            raise ValueError("顶层不是对象")
    except Exception:
        try:
            os.replace(p, p + ".bad-%d" % int(time.time()))
        except Exception:
            pass
        return defaults()
    data = _merge(DEFAULTS, data)
    data["version"] = VERSION
    return data


def save(cfg):
    """原子写：先写 .tmp 再 replace，写一半断电也不会把好文件写坏。"""
    if not ensure_dir():
        return False
    p = path()
    tmp = p + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=1)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, p)
        try:
            os.chmod(p, 0o644)
        except Exception:
            pass
        return True
    except Exception:
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
        except Exception:
            pass
        return False


# ---------------- 取值 / 赋值（点号路径） ----------------

def active():
    """返回最近一次 load() 的配置对象（没有就现读一份）。"""
    global _LAST
    if _LAST is None:
        return load()
    return _LAST


def get(cfg, key, default=None):
    if cfg is None:                 # 调用方没拿得到配置对象时，用最近一次 load 的
        cfg = _LAST
        if cfg is None:
            cfg = load()
    cur = cfg
    for part in key.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return default
        cur = cur[part]
    return cur


def set(cfg, key, value):
    parts = key.split(".")
    cur = cfg
    for part in parts[:-1]:
        if not isinstance(cur.get(part), dict):
            cur[part] = {}
        cur = cur[part]
    cur[parts[-1]] = value
    return cfg


# ---------------- 主题 ----------------

def theme_name(cfg):
    return get(cfg, "theme.current", "") or ""


def register_custom_themes(cfg):
    """把自定主题注册进 psdoptions.TAB_THEMES（必须在菜单装配之前调用）。"""
    try:
        import psdoptions as OPT
    except Exception:
        return 0
    custom = get(cfg, "theme.custom", {}) or {}
    n = 0
    for name, conf in custom.items():
        if isinstance(conf, dict) and name:
            base = dict(OPT.TAB_THEMES.get(OPT.DEFAULT_TAB_THEME, {}))
            base.update(conf)
            base.setdefault("hint", "自定主题（存于 settings.json）")
            OPT.TAB_THEMES[name] = base
            n += 1
    return n


def sync_theme(studio, name):
    """psdoptions.apply_tab_theme 里回调：记住当前主题并落盘（初始化完成前只记不写）。"""
    cfg = getattr(studio, "cfg", None)
    if cfg is None:
        return
    set(cfg, "theme.current", name or "")
    if getattr(studio, "_cfg_ready", False):
        save(cfg)


# ---------------- 从运行中的程序抓取 / 回填 ----------------

def capture(studio, cfg=None):
    """把当前状态收进配置字典（不写盘）。"""
    cfg = copy.deepcopy(cfg) if cfg is not None else load()
    try:
        set(cfg, "theme.current", getattr(studio, "tab_theme", "") or "")
    except Exception:
        pass
    try:
        set(cfg, "canvas.fg", getattr(studio, "fg_hex", "#000000"))
        set(cfg, "canvas.bg", getattr(studio, "bg_hex", "#FFFFFF"))
    except Exception:
        pass
    try:
        set(cfg, "tools.opts", copy.deepcopy(getattr(studio, "tool_opts", {}) or {}))
    except Exception:
        pass
    try:
        geo = studio.geometry()
        if geo and get(cfg, "ui.restore", True):
            set(cfg, "ui.geometry", geo)
        cur = studio.current()
        if cur is not None and getattr(cur, "path", None):
            d = os.path.dirname(os.path.abspath(cur.path))
            set(cfg, "files.last_dir", d)
            recent = list(get(cfg, "files.recent", []) or [])
            ap = os.path.abspath(cur.path)
            recent = [r for r in recent if r != ap]
            recent.insert(0, ap)
            set(cfg, "files.recent", recent[:int(get(cfg, "files.recent_max", 10) or 10)])
    except Exception:
        pass
    return cfg


def apply(studio, cfg):
    """把配置回填到程序：自定主题注册、主题、前景/背景色、工具参数、窗口几何。"""
    register_custom_themes(cfg)
    name = theme_name(cfg) or None
    try:
        import psdoptions as OPT
        OPT.apply_tab_theme(studio, name or OPT.DEFAULT_TAB_THEME, note=False)
    except Exception:
        pass
    try:
        fg = get(cfg, "canvas.fg", "#000000")
        bg = get(cfg, "canvas.bg", "#FFFFFF")
        if isinstance(fg, str) and fg.startswith("#"):
            studio.fg_hex = fg
        if isinstance(bg, str) and bg.startswith("#"):
            studio.bg_hex = bg
        if hasattr(studio, "options"):
            studio.options.sync()
    except Exception:
        pass
    try:
        tools = get(cfg, "tools.opts", None)
        if tools is None:
            tools = get(cfg, "tools", {}) or {}
        if isinstance(tools, dict):
            studio.tool_opts.update(copy.deepcopy(tools))
    except Exception:
        pass
    return True


def save_now(studio, note=False):
    cfg = capture(studio)
    ok = save(cfg)
    if cfg is not None:
        studio.cfg = cfg
    if note:
        try:
            studio.status("设置已保存 → %s" % path() if ok else "设置保存失败：%s" % path())
        except Exception:
            pass
    return ok
