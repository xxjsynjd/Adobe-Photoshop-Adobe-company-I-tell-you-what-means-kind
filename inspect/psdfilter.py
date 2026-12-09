#!/usr/bin/env python3
"""psdfilter —— 滤镜统一加载器（PSDem / Photoshop Design Document Effects Manager）

滤镜不是写死在这个文件里的，而是「散落」在各个 .py 里：
    $PREFIX/lib/Adobe-Photoshop-OpenSource-Edition/PSDem/site-packages/filter_*.py

每个滤镜模块只需暴露四样东西：

    NAME      = "高斯模糊"            # 菜单里显示的名字
    CATEGORY  = "模糊"                # 归到哪个子菜单
    VERSION   = "1.0"
    PARAMS    = [ {...}, ... ]        # 可选，参数表（自动生成对话框）
    def apply(image, p):              # image 是 RGBA 的 PIL.Image
        return 新图                    # 返回 None 表示不做修改

参数项格式：
    {"key": "半径", "label": "半径（像素）", "type": "float",
     "default": 2.0, "min": 0.1, "max": 200.0}
    type: float / int / bool / choice（choice 需带 "choices": [...]）

本模块负责：扫目录 → 动态 import → 建「滤镜」菜单 → 通用参数对话框 → 落到图层。
加滤镜只要往那个目录丢一个 .py，重启工作台就出现在「滤镜」菜单里，不用改任何代码。
"""
import importlib.util
import os
import sys
import traceback

import tkinter as tk
from tkinter import ttk, messagebox

import psdedit as E
import psdedit_ui as EDU

try:
    import psdplatform as _PLAT
    PSDEM_ROOT = _PLAT.plugin_root()
except Exception:
    PREFIX = os.environ.get("PREFIX", "/data/data/com.termux/files/usr")
    PSDEM_ROOT = os.path.join(PREFIX, "lib", "Adobe-Photoshop-OpenSource-Edition", "PSDem")
FILTER_DIR = os.path.join(PSDEM_ROOT, "site-packages")

CATEGORY_ORDER = ["最近", "模糊", "扭曲", "杂色", "像素化", "渲染", "锐化", "风格化", "其它"]


def ensure_dir():
    os.makedirs(FILTER_DIR, exist_ok=True)
    return FILTER_DIR


# ---------------------------------------------------------------- 扫描与加载

_cache = {"stamp": None, "items": []}


def _dir_stamp():
    if not os.path.isdir(FILTER_DIR):
        return ()
    out = []
    for name in sorted(os.listdir(FILTER_DIR)):
        if not name.endswith(".py") or name.startswith("_"):
            continue
        p = os.path.join(FILTER_DIR, name)
        try:
            st = os.stat(p)
            out.append((name, int(st.st_mtime), st.st_size))
        except OSError:
            pass
    return tuple(out)


def _load_one(path):
    name = "psdem_" + os.path.basename(path)[:-3]
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    fname = str(getattr(mod, "NAME", "")).strip()
    fn = getattr(mod, "apply", None)
    if not fname:
        raise ValueError("缺少 NAME")
    if not callable(fn):
        raise ValueError("缺少 apply(image, params)")
    params = list(getattr(mod, "PARAMS", []) or [])
    order = int(getattr(mod, "ORDER", 999))
    return {
        "name": fname,
        "category": str(getattr(mod, "CATEGORY", "其它")).strip() or "其它",
        "version": str(getattr(mod, "VERSION", "1.0")),
        "author": str(getattr(mod, "AUTHOR", "PSDem")),
        "desc": str(getattr(mod, "DESCRIPTION", "")),
        "path": path,
        "file": os.path.basename(path),
        "apply": _wrap_apply(fn),
        "params": params,
        "module": mod,
        "order": order,
    }


def scan(force=False):
    """返回滤镜列表；目录变了就自动重扫。"""
    stamp = _dir_stamp()
    if not force and _cache["stamp"] == stamp:
        return _cache["items"]
    items, errors = [], []
    for name, _mt, _sz in stamp:
        try:
            items.append(_load_one(os.path.join(FILTER_DIR, name)))
        except Exception as e:
            errors.append((name, "%s: %s" % (type(e).__name__, e)))
    for it in items:
        it["error"] = None
    _cache["stamp"], _cache["items"] = stamp, items
    _cache["errors"] = errors
    return items


def scan_errors():
    scan()
    return _cache.get("errors", [])


def _wrap_apply(fn):
    """统一协议：进 RGBA、出 RGBA；滤镜内部只关心像素。"""
    def g(image, params):
        im = image if image.mode == "RGBA" else image.convert("RGBA")
        out = fn(im, params)
        if out is None:
            return None
        return out if out.mode == "RGBA" else out.convert("RGBA")
    return g


def grouped():
    items = scan()
    buckets = {}
    for it in items:
        buckets.setdefault(it["category"], []).append(it)
    for c in buckets:                        # 按模块里的 ORDER 排，不再按文件名
        buckets[c].sort(key=lambda it: (it["order"], it["name"]))
    order = [c for c in CATEGORY_ORDER if c in buckets]
    order += [c for c in sorted(buckets) if c not in order]
    return [(c, buckets[c]) for c in order]


def by_name(name):
    for it in scan():
        if it["name"] == name:
            return it
    return None


# ---------------------------------------------------------------- 参数对话框

def defaults_of(info):
    out = {}
    for p in info["params"]:
        out[p["key"]] = p.get("default")
    return out


class ParamDialog(tk.Toplevel):
    """按 PARAMS 表自动生成一个参数对话框。"""

    def __init__(self, studio, info, on_run):
        super().__init__(studio)
        self.title(info["name"])
        self.studio = studio
        self.info = info
        self.on_run = on_run
        self.resizable(False, False)
        self.vars = {}
        self.result = None

        f = ttk.Frame(self, padding=12)
        f.pack(fill="both", expand=True)
        ttk.Label(f, text=info["name"], font=("", 11, "bold")).grid(row=0, column=0, columnspan=2, sticky="w")
        if info.get("desc"):
            ttk.Label(f, text=info["desc"], foreground="#666", wraplength=380).grid(
                row=1, column=0, columnspan=2, sticky="w", pady=(0, 8))

        row = 2
        for p in info["params"]:
            key = p["key"]
            ttk.Label(f, text=p.get("label", key)).grid(row=row, column=0, sticky="w", pady=3)
            typ = p.get("type", "float")
            if typ == "bool":
                v = tk.BooleanVar(value=bool(p.get("default", False)))
                ttk.Checkbutton(f, variable=v).grid(row=row, column=1, sticky="w")
            elif typ == "choice":
                v = tk.StringVar(value=str(p.get("default", "")))
                ttk.Combobox(f, textvariable=v, values=list(p.get("choices", [])),
                             state="readonly", width=18).grid(row=row, column=1, sticky="w")
            elif typ == "int":
                v = tk.IntVar(value=int(p.get("default", 0)))
                ttk.Spinbox(f, from_=int(p.get("min", 0)), to=int(p.get("max", 9999)),
                            textvariable=v, width=10).grid(row=row, column=1, sticky="w")
            else:
                v = tk.DoubleVar(value=float(p.get("default", 0.0)))
                ttk.Spinbox(f, from_=float(p.get("min", 0.0)), to=float(p.get("max", 9999.0)),
                            increment=0.5, textvariable=v, width=10).grid(row=row, column=1, sticky="w")
            self.vars[key] = v
            row += 1

        btns = ttk.Frame(f)
        btns.grid(row=row, column=0, columnspan=2, sticky="e", pady=(10, 0))
        ttk.Button(btns, text="确定", command=self._ok).pack(side="left", padx=4)
        ttk.Button(btns, text="取消", command=self.destroy).pack(side="left", padx=4)
        self.bind("<Return>", lambda e: self._ok())
        self.bind("<Escape>", lambda e: self.destroy())
        self.transient(studio)
        self.grab_set()
        EDU.polish(self)

    def _ok(self):
        try:
            out = {}
            for p in self.info["params"]:
                v = self.vars[p["key"]].get()
                out[p["key"]] = bool(v) if p.get("type") == "bool" else v
            self.result = out
        except Exception as e:
            messagebox.showerror("参数有误", str(e), parent=self)
            return
        self.destroy()
        if self.on_run:
            self.on_run(self.result)


# ---------------------------------------------------------------- 执行

def run(studio, tab, info, params=None, ask=True):
    if info is None:
        studio.status("滤镜不存在（文件可能已被移动）")
        return
    lay = EDU.active_layer(tab)
    if lay is None:
        studio.status("先选中一个图层")
        return
    if lay.is_group():
        studio.status("群组层不能直接跑滤镜，先进组选一个像素层")
        return
    im, left, top = E.layer_pixels(lay)
    if im is None:
        studio.status("这个图层没有像素（可能是文字/形状层）")
        return

    params = dict(defaults_of(info) if params is None else params)

    def _go(p):
        studio.last_filter = {"name": info["name"], "params": p}
        try:
            out = info["apply"](im.copy(), dict(p))
        except Exception as e:
            messagebox.showerror("滤镜出错", "%s\n\n%s" % (e, traceback.format_exc(limit=3)), parent=studio)
            return
        if out is None:
            studio.status("%s 没有做任何修改" % info["name"])
            return
        if out.size != im.size:
            out = out.resize(im.size, 1)
        if out.mode != "RGBA":
            out = out.convert("RGBA")
        EDU.push_undo(tab)
        try:
            new = E.replace_layer(tab.psd, lay, out, left, top)
        except Exception as e:
            messagebox.showerror("写回失败", str(e), parent=studio)
            return
        EDU.after_edit(tab, new, note="%s 已应用" % info["name"])

    if ask and info["params"]:
        ParamDialog(studio, info, _go)
    else:
        _go(params)


def run_last_filter(studio, tab):
    last = getattr(studio, "last_filter", None)
    if not last:
        studio.status("还没有用过滤镜")
        return
    info = by_name(last["name"])
    run(studio, tab, info, params=last["params"], ask=False)


# ---------------------------------------------------------------- 菜单

def build_filter_menu(studio, bar):
    men = tk.Menu(bar, tearoff=0)
    men.add_command(label="上次滤镜", accelerator="Ctrl+F",
                    command=lambda: with_tab(studio, lambda t: run_last_filter(studio, t)))
    men.add_command(label="转换为智能滤镜", state="disabled")
    men.add_separator()
    men.add_command(label="滤镜库…", command=lambda: FilterLibrary(studio))
    men.add_separator()

    groups = grouped()
    if not groups:
        men.add_command(label="（还没装滤镜，用 PSDem 安装）", state="disabled")
    for cat, items in groups:
        sub = tk.Menu(men, tearoff=0)
        for it in items:
            sub.add_command(label=it["name"],
                            command=lambda t=it: with_tab(studio, lambda tab: run(studio, tab, t)))
        men.add_cascade(label=cat, menu=sub)

    men.add_separator()
    men.add_command(label="滤镜安装器（PSDem）…", command=lambda: PSDemInfo(studio))
    men.add_separator()
    errs = scan_errors()
    men.add_command(label="重新扫描滤镜目录", command=lambda: rescan(studio))
    if errs:
        men.add_command(label="滤镜加载失败 %d 个…" % len(errs), command=lambda: show_errors(studio, errs))
    men._group_titles = ["上次滤镜", "滤镜库"]
    bar.add_cascade(label="滤镜", menu=men)
    return men


def with_tab(studio, fn):
    tab = studio.current()
    if tab is None:
        studio.status("先打开一个文档")
        return
    fn(tab)


def rescan(studio):
    scan(force=True)
    studio.status("滤镜目录重扫完成：%d 个滤镜" % len(scan()))


def show_errors(studio, errs):
    txt = "\n".join("%s → %s" % (n, e) for n, e in errs)
    messagebox.showerror("这些滤镜没能加载", txt, parent=studio)


class FilterLibrary(tk.Toplevel):
    """滤镜库：左边分类，右边列表，双击直接跑。"""

    def __init__(self, studio):
        super().__init__(studio)
        self.title("滤镜库")
        self.studio = studio
        self.geometry("520x380")
        EDU.polish(self)
        self.transient(studio)

        left = ttk.Frame(self, padding=6)
        left.pack(side="left", fill="y")
        ttk.Label(left, text="分类").pack(anchor="w")
        self.lb_cat = tk.Listbox(left, width=12, height=16, exportselection=False)
        self.lb_cat.pack(fill="y", expand=True)
        self.lb_cat.bind("<<ListboxSelect>>", lambda e: self._fill())

        right = ttk.Frame(self, padding=6)
        right.pack(side="left", fill="both", expand=True)
        ttk.Label(right, text="滤镜（双击应用）").pack(anchor="w")
        self.lb_item = tk.Listbox(right, height=16)
        self.lb_item.pack(fill="both", expand=True)
        self.lb_item.bind("<Double-Button-1>", lambda e: self._run())
        ttk.Button(right, text="应用", command=self._run).pack(anchor="e", pady=6)

        self.groups = grouped()
        for cat, _items in self.groups:
            self.lb_cat.insert("end", "%s (%d)" % (cat, len(_items)))
        if self.groups:
            self.lb_cat.selection_set(0)
            self._fill()

    def _fill(self):
        sel = self.lb_cat.curselection()
        if not sel:
            return
        items = self.groups[sel[0]][1]
        self.lb_item.delete(0, "end")
        for it in items:
            self.lb_item.insert("end", it["name"])
        self._items = items

    def _run(self):
        sel = self.lb_item.curselection()
        if not sel:
            return
        info = self._items[sel[0]]
        tab = self.studio.current()
        if tab is None:
            self.studio.status("先打开一个文档")
            return
        self.destroy()
        run(self.studio, tab, info)


class PSDemInfo(tk.Toplevel):
    def __init__(self, studio):
        super().__init__(studio)
        self.title("滤镜安装器 · PSDem")
        self.geometry("620x420")
        EDU.polish(self)
        f = ttk.Frame(self, padding=10)
        f.pack(fill="both", expand=True)
        ttk.Label(f, text="PSDem —— Photoshop Design Document Effects Manager",
                  font=("", 11, "bold")).pack(anchor="w")
        ttk.Label(f, text="滤镜目录：", foreground="#666").pack(anchor="w", pady=(6, 0))
        e = ttk.Entry(f, width=72)
        e.insert(0, FILTER_DIR)
        e.configure(state="readonly")
        e.pack(anchor="w")
        ttk.Label(f, text="已加载：%d 个（失败 %d 个）" % (len(scan()), len(scan_errors())),
                  foreground="#666").pack(anchor="w", pady=(6, 0))

        lb = tk.Listbox(f, height=12)
        lb.pack(fill="both", expand=True, pady=8)
        for it in scan():
            lb.insert("end", "%-22s %-8s %s" % (it["name"], it["category"], it["file"]))
        for n, err in scan_errors():
            lb.insert("end", "!! %-20s %s" % (n, err))

        tips = ("装滤镜（在 Termux 里）：\n"
                "  python3 psdem.py install 你的滤镜.py\n"
                "  python3 psdem.py list\n"
                "  python3 psdem.py remove 滤镜名\n"
                "装完回这里点「重新扫描」，或重启工作台。")
        ttk.Label(f, text=tips, justify="left", foreground="#444").pack(anchor="w")
        def _rescan():
            rescan(studio)
            lb.delete(0, "end")
            for i in scan():
                lb.insert("end", "%-22s %-8s %s" % (i["name"], i["category"], i["file"]))
            for n, err in scan_errors():
                lb.insert("end", "!! %-20s %s" % (n, err))

        ttk.Button(f, text="重新扫描", command=_rescan).pack(anchor="e", pady=(6, 0))
