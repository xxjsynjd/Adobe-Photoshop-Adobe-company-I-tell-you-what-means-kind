#!/usr/bin/env python3
"""psdlayers_ui —— 图层菜单：样式、混合模式、不透明度、锁定、可见性、图层增删合并"""
import tkinter as tk
from tkinter import ttk, messagebox, colorchooser, simpledialog

from PIL import Image

import psdlayers as L

LOCK_KINDS = ("像素", "位置", "全部")


def paths(tab):
    return L.layer_paths(tab.psd)


def path_of(tab, layer):
    if layer is None:
        return None
    return paths(tab).get(id(layer))


def active_layer(tab):
    sel = tab.tree.selection()
    if not sel:
        return None
    lay = tab.nodes.get(sel[0])
    if lay is None or lay.is_group():
        return None
    if lay not in list(tab.psd) and not _in_groups(tab.psd, lay):
        return None
    return lay


def _in_groups(root, layer):
    def walk(node):
        for child in node:
            if child is layer:
                return True
            if child.is_group() and walk(child):
                return True
        return False
    return walk(root)


def locks_of(tab, layer):
    p = path_of(tab, layer)
    return tab.locks.get(p, set()) if p else set()


def style_of(tab, layer):
    p = path_of(tab, layer)
    st = tab.styles.get(p) if p else None
    if st is None and p is not None:
        st = L.new_style()
        tab.styles[p] = st
    return st


def guard(tab, layer, need="像素"):
    """编辑前检查锁定；返回 True 表示可以改。"""
    if layer is None:
        return True
    locks = locks_of(tab, layer)
    if "全部" in locks or need in locks:
        tab.studio.status(f"图层「{layer.name}」已锁定（{'/'.join(sorted(locks))}），先解锁再改")
        return False
    return True


def after_layer_change(tab, note="", reselect=None):
    tab.mark_dirty()
    tab.refresh()
    if reselect is not None:
        for iid, lay in tab.nodes.items():
            if lay is reselect:
                tab.tree.selection_set(iid)
                break
    tab.load_source(None)
    try:
        tab.after(40, lambda: tab.winfo_exists() and tab.load_source(None))
    except Exception:
        pass
    if note:
        tab.studio.status(note)


# ---------- 图层增删 ----------

def new_layer(tab):
    from psd_tools.api.layers import PixelLayer
    p = path_of(tab, active_layer(tab))
    name = simpledialog.askstring("新建图层", "图层名称：",
                                  initialvalue=f"图层 {len(list(tab.psd)) + 1}", parent=tab)
    if not name:
        return
    lay = PixelLayer.frompil(Image.new("RGBA", tab.psd.size, (0, 0, 0, 0)), tab.psd, "tmp")
    lay.name = name
    tab.psd.append(lay)
    after_layer_change(tab, f"已新建图层「{name}」", reselect=lay)


def duplicate_layer(tab):
    from psd_tools.api.layers import PixelLayer
    lay = active_layer(tab)
    if lay is None:
        tab.studio.status("请先选中一个像素图层")
        return
    import psdedit as E
    src, left, top = E.layer_pixels(lay)
    if src is None:
        tab.studio.status("该图层没有像素")
        return
    dup = PixelLayer.frompil(src.copy(), tab.psd, "tmp", top=top, left=left)
    dup.name = f"{lay.name} 副本"
    tab.psd.insert(list(tab.psd).index(lay), dup)
    after_layer_change(tab, f"已复制图层「{dup.name}」", reselect=dup)


def delete_layer(tab):
    lay = active_layer(tab)
    if lay is None:
        tab.studio.status("请先选中一个图层")
        return
    if not messagebox.askyesno("删除图层", f"删除「{lay.name}」？", parent=tab):
        return
    tab.psd.remove(lay)
    after_layer_change(tab, f"已删除图层「{lay.name}」")


def merge_down(tab):
    from psd_tools.api.layers import PixelLayer
    lay = active_layer(tab)
    if lay is None:
        tab.studio.status("请先选中一个像素图层")
        return
    idx = list(tab.psd).index(lay)
    if idx + 1 >= len(list(tab.psd)):
        tab.studio.status("下面没有可合并的图层")
        return
    below = list(tab.psd)[idx + 1]
    if below.is_group():
        tab.studio.status("下方是组，暂不支持向下合并到组")
        return
    import psdedit as E
    a, al, at = E.layer_pixels(lay)
    b, bl, bt = E.layer_pixels(below)
    if a is None:
        tab.studio.status("当前图层没有像素")
        return
    canvas = Image.new("RGBA", tab.psd.size, (0, 0, 0, 0))
    if b is not None:
        canvas.paste(b, (bl, bt))
    canvas.alpha_composite(a, (al, at))
    merged = PixelLayer.frompil(canvas, tab.psd, "tmp")
    merged.name = below.name
    tab.psd.remove(lay)
    tab.psd.remove(below)
    tab.psd.insert(min(idx + 1, len(list(tab.psd))), merged)
    tab.locks.pop(path_of(tab, lay), None)
    after_layer_change(tab, f"已向下合并为「{merged.name}」", reselect=merged)


def merge_visible(tab):
    from psd_tools.api.layers import PixelLayer
    import psdedit as E
    comp = L.render(tab.psd, tab.styles)
    new = PixelLayer.frompil(comp, tab.psd, "tmp")
    new.name = "合并可见"
    for lay in list(tab.psd):
        tab.psd.remove(lay)
    tab.styles.clear()
    tab.psd.append(new)
    after_layer_change(tab, "已合并可见图层", reselect=new)


def rename_layer(tab):
    lay = active_layer(tab)
    if lay is None:
        return
    name = simpledialog.askstring("图层名称", "新名称：", initialvalue=lay.name, parent=tab)
    if not name:
        return
    lay.name = name
    after_layer_change(tab, f"已改名「{name}」")


# ---------- 可见性 ----------

def toggle_visible(tab):
    lay = active_layer(tab)
    if lay is None:
        return
    lay.visible = not lay.is_visible()
    after_layer_change(tab, f"「{lay.name}」{'显示' if lay.is_visible() else '隐藏'}")


def set_all_visible(tab, visible):
    count = 0

    def walk(node):
        nonlocal count
        for child in node:
            child.visible = visible
            count += 1
            if child.is_group():
                walk(child)
    walk(tab.psd)
    after_layer_change(tab, f"已{'显示' if visible else '隐藏'} {count} 个图层")


# ---------- 混合模式 / 不透明度 ----------

def set_blend(tab, name, lay=None):
    lay = lay if lay is not None else active_layer(tab)
    if lay is None:
        tab.studio.status("请先选中一个图层")
        return
    try:
        from psd_tools.constants import BlendMode
        enum_name = L._PSD_ENUM.get(name, "NORMAL")
        lay.blend_mode = getattr(BlendMode, enum_name)
    except Exception as e:
        messagebox.showerror("设置混合模式失败", f"{type(e).__name__}: {e}")
        return
    after_layer_change(tab, f"「{lay.name}」混合模式 → {name}")


def set_opacity(tab, pct, lay=None):
    lay = lay if lay is not None else active_layer(tab)
    if lay is None:
        tab.studio.status("请先选中一个图层")
        return
    lay.opacity = int(round(pct / 100 * 255))
    after_layer_change(tab, f"「{lay.name}」不透明度 → {pct}%")


def open_opacity(tab):
    lay = active_layer(tab)
    if lay is None:
        tab.studio.status("请先选中一个图层")
        return
    cur = int(round(getattr(lay, "opacity", 255) / 255 * 100))
    val = simpledialog.askinteger("不透明度", "0–100：", initialvalue=cur, minvalue=0, maxvalue=100, parent=tab)
    if val is None:
        return
    lay.opacity = int(round(val / 100 * 255))
    after_layer_change(tab, f"「{lay.name}」不透明度 → {val}%")


# ---------- 锁定 ----------

def toggle_lock(tab, kind, lay=None):
    lay = lay if lay is not None else active_layer(tab)
    if lay is None:
        tab.studio.status("请先选中一个图层")
        return
    p = path_of(tab, lay)
    cur = tab.locks.setdefault(p, set())
    if kind == "全部":
        if "全部" in cur:
            cur.clear()
        else:
            cur.clear()
            cur.add("全部")
    elif kind in cur:
        cur.discard(kind)
    else:
        cur.add(kind)
    after_layer_change(tab, f"「{lay.name}」锁定状态：{'/'.join(sorted(cur)) if cur else '无'}")


def set_visibility_kind(tab):
    toggle_visible(tab)


# ---------- 对话框 ----------

def polish(dlg):
    try:
        host = dlg.master
        prev = getattr(host, "_layer_dlg", None)
        if prev is not None and prev is not dlg:
            try:
                prev.destroy()
            except Exception:
                pass
        host._layer_dlg = dlg
        dlg.bind("<Escape>", lambda e: dlg.destroy())
        dlg.update_idletasks()
        dw = max(dlg.winfo_reqwidth(), 220)
        dh = max(dlg.winfo_reqheight(), 90)
        # 无边框窗口只给 "+x+y" 时 X11 常常不认（会落到 0,0），连尺寸一起给才生效
        dlg.geometry("%dx%d+%d+%d" % (
            dw, dh,
            max(dlg.master.winfo_rootx() + 90, 0),
            max(dlg.master.winfo_rooty() + 70, 0)))
        dlg.focus_force()
        try:                        # 普通窗口交给 WM 排层：transient 就能稳稳浮在主窗上
            dlg.transient(dlg.master)
            dlg.lift()
            dlg.focus_force()
        except Exception:
            pass
    except Exception:
        pass


def _color_row(parent, label, color, row, on_pick):
    ttk.Label(parent, text=label).grid(row=row, column=0, sticky="w", pady=2)
    sw = tk.Canvas(parent, width=22, height=16, bg="#%02X%02X%02X" % tuple(color[:3]),
                   highlightthickness=1, highlightbackground="#888")
    sw.grid(row=row, column=1, sticky="w")
    sw.bind("<Button-1>", lambda e: on_pick(sw))
    return sw


class LayerStyleDialog(tk.Toplevel):
    """8 个效果页签，勾选启用 + 调参数，确定后写回 tab.styles。"""

    def __init__(self, tab):
        super().__init__(tab)
        self.title("图层样式")
        self.tab = tab
        self.layer = active_layer(tab)
        base = style_of(tab, self.layer) if self.layer is not None else L.new_style()
        self.result = None
        self.vars = {}
        self.colors = {}
        self.fields = {}

        nb = ttk.Notebook(self)
        nb.pack(fill="both", expand=True, padx=8, pady=6)
        try:
            nb.enable_traversal()   # Ctrl+Tab / Ctrl+Shift+Tab 切页签
        except Exception:
            pass
        self.nb = nb
        for key in L.STYLE_KEYS:
            self._page(nb, key, base.get(key, {}))

        btns = ttk.Frame(self)
        btns.pack(fill="x", padx=8, pady=(0, 8))
        ttk.Button(btns, text="取消", command=self.destroy).pack(side="right", padx=3)
        ttk.Button(btns, text="确定", command=self.ok).pack(side="right")
        ttk.Button(btns, text="清空全部", command=self.clear_all).pack(side="left")
        self.geometry("460x330")
        polish(self)

    def _page(self, nb, key, cfg):
        page = ttk.Frame(nb, padding=10)
        nb.add(page, text=key)
        v = tk.BooleanVar(value=bool(cfg.get("on")))
        self.vars[key] = v
        ttk.Checkbutton(page, text=f"启用{key}", variable=v).grid(row=0, column=0, columnspan=2, sticky="w")

        rows = 1
        fields = {}
        # 颜色
        for ck, label in (("color", "颜色"), ("c1", "起始色"), ("c2", "结束色"),
                          ("color1", "高光色"), ("color2", "暗部色")):
            if ck in cfg:
                val = tk.StringVar(value="#%02X%02X%02X" % tuple(cfg[ck][:3]))
                self.colors[(key, ck)] = val
                _color_row(page, label, cfg[ck], rows, lambda sw, k=key, c=ck: self._pick(k, c, sw))
                rows += 1
        # 数值
        for fk, label, lo, hi in (("size", "大小 px", 0, 200), ("distance", "距离 px", 0, 200),
                                  ("spread", "扩展 px", 0, 100), ("angle", "角度 °", -180, 360)):
            if fk in cfg:
                ent = ttk.Entry(page, width=8)
                ent.insert(0, str(cfg[fk]))
                ttk.Label(page, text=label).grid(row=rows, column=0, sticky="w", pady=2)
                ent.grid(row=rows, column=1, sticky="w")
                fields[fk] = ent
                rows += 1
        if "opacity" in cfg:
            pct = int(round(float(cfg["opacity"]) * 100))
            ent = ttk.Entry(page, width=8)
            ent.insert(0, str(pct))
            ttk.Label(page, text="不透明度 %").grid(row=rows, column=0, sticky="w", pady=2)
            ent.grid(row=rows, column=1, sticky="w")
            fields["opacity"] = ent
            rows += 1
        if "position" in cfg:
            cb = ttk.Combobox(page, values=["内部", "居中", "外部"], state="readonly", width=8)
            cb.set(cfg.get("position", "外部"))
            ttk.Label(page, text="位置").grid(row=rows, column=0, sticky="w", pady=2)
            cb.grid(row=rows, column=1, sticky="w")
            fields["position"] = cb
            rows += 1
        self.fields[key] = fields

    def _pick(self, key, ck, sw):
        rgb, val = colorchooser.askcolor(color=self.colors[(key, ck)].get(), parent=self)
        if not val:
            return
        self.colors[(key, ck)].set(val.upper())
        sw.configure(bg=val.upper())

    def clear_all(self):
        for v in self.vars.values():
            v.set(False)

    def ok(self):
        out = L.new_style()
        for key, cfg in out.items():
            cfg["on"] = bool(self.vars[key].get())
            for fk, ent in self.fields[key].items():
                try:
                    if fk == "opacity":
                        cfg[fk] = max(min(float(ent.get()) / 100.0, 1.0), 0.0)
                    elif fk == "position":
                        cfg[fk] = ent.get()
                    else:
                        cfg[fk] = float(ent.get())
                except ValueError:
                    messagebox.showerror("数值无效", f"{key} 的 {fk} 要填数字", parent=self)
                    return
            for ck in ("color", "c1", "c2", "color1", "color2"):
                if (key, ck) in self.colors:
                    h = self.colors[(key, ck)].get().lstrip("#")
                    cfg[ck] = (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), 255)
        self.result = out
        self.destroy()


def open_style(tab):
    lay = active_layer(tab)
    if lay is None:
        tab.studio.status("请先选中一个像素图层再设置样式")
        return
    dlg = LayerStyleDialog(tab)
    tab.wait_window(dlg)
    if not dlg.result:
        return
    p = path_of(tab, lay)
    tab.styles[p] = dlg.result
    active = [k for k, v in dlg.result.items() if v.get("on")]
    after_layer_change(tab, f"「{lay.name}」样式：{'、'.join(active) if active else '已全部关闭'}")


class LayerPropsDialog(tk.Toplevel):
    def __init__(self, tab):
        super().__init__(tab)
        self.title("图层属性")
        self.tab = tab
        self.layer = active_layer(tab)
        self.result = None
        f = ttk.Frame(self, padding=12)
        f.pack(fill="both", expand=True)

        ttk.Label(f, text="名称").grid(row=0, column=0, sticky="w", pady=3)
        self.e_name = ttk.Entry(f, width=22)
        self.e_name.insert(0, self.layer.name if self.layer else "")
        self.e_name.grid(row=0, column=1, pady=3)

        ttk.Label(f, text="不透明度 %").grid(row=1, column=0, sticky="w", pady=3)
        self.e_op = ttk.Entry(f, width=8)
        self.e_op.insert(0, str(int(round(getattr(self.layer, "opacity", 255) / 255 * 100)) if self.layer else 100))
        self.e_op.grid(row=1, column=1, sticky="w", pady=3)

        ttk.Label(f, text="混合模式").grid(row=2, column=0, sticky="w", pady=3)
        self.cb = ttk.Combobox(f, values=L.BLEND_NAMES, state="readonly", width=18)
        cur = str(getattr(self.layer, "blend_mode", "NORMAL")).split(".")[-1]
        self.cb.set({v: k for k, v in L._PSD_ENUM.items()}.get(cur, "正常"))
        self.cb.grid(row=2, column=1, pady=3)

        ttk.Label(f, text="锁定").grid(row=3, column=0, sticky="w", pady=3)
        locks = locks_of(tab, self.layer) if self.layer else set()
        self.lv = {k: tk.BooleanVar(value=(k in locks or ("全部" in locks and k != "全部"))) for k in LOCK_KINDS}
        box = ttk.Frame(f)
        box.grid(row=3, column=1, sticky="w")
        for k, v in self.lv.items():
            ttk.Checkbutton(box, text=k, variable=v).pack(side="left", padx=2)

        self.v_vis = tk.BooleanVar(value=self.layer.is_visible() if self.layer else True)
        ttk.Checkbutton(f, text="可见", variable=self.v_vis).grid(row=4, column=1, sticky="w", pady=2)

        btns = ttk.Frame(f)
        btns.grid(row=5, column=0, columnspan=2, pady=(12, 0), sticky="e")
        ttk.Button(btns, text="取消", command=self.destroy).pack(side="right", padx=4)
        ttk.Button(btns, text="确定", command=self.ok).pack(side="right")
        polish(self)

    def ok(self):
        if self.layer is None:
            self.destroy()
            return
        try:
            op = int(self.e_op.get())
        except ValueError:
            messagebox.showerror("数值无效", "不透明度要填 0–100", parent=self)
            return
        self.result = {"name": self.e_name.get().strip() or self.layer.name,
                       "opacity": max(min(op, 100), 0), "blend": self.cb.get(),
                       "locks": {k for k, v in self.lv.items() if v.get()},
                       "visible": bool(self.v_vis.get())}
        self.destroy()


def open_props(tab):
    lay = active_layer(tab)
    if lay is None:
        tab.studio.status("请先选中一个图层")
        return
    dlg = LayerPropsDialog(tab)
    tab.wait_window(dlg)
    if not dlg.result:
        return
    r = dlg.result
    lay.name = r["name"]
    lay.opacity = int(round(r["opacity"] / 100 * 255))
    try:
        from psd_tools.constants import BlendMode
        lay.blend_mode = getattr(BlendMode, L._PSD_ENUM.get(r["blend"], "NORMAL"))
    except Exception:
        pass
    lay.visible = r["visible"]
    p = path_of(tab, lay)
    tab.locks[p] = set(r["locks"])
    after_layer_change(tab, f"已更新「{lay.name}」属性")


# ---------- 菜单 ----------

def build_layer_menu(studio, bar):
    m = tk.Menu(bar, tearoff=0)
    m.add_command(label="新建图层…", command=lambda: with_tab(studio, new_layer))
    m.add_command(label="复制图层", command=lambda: with_tab(studio, duplicate_layer))
    m.add_command(label="重命名图层…", command=lambda: with_tab(studio, rename_layer))
    m.add_command(label="删除图层", command=lambda: with_tab(studio, delete_layer))
    m.add_separator()
    m.add_command(label="向下合并", command=lambda: with_tab(studio, merge_down))
    m.add_command(label="合并可见图层", command=lambda: with_tab(studio, merge_visible))
    m.add_separator()

    stylem = tk.Menu(m, tearoff=0)
    stylem.add_command(label="图层样式…", command=lambda: with_tab(studio, open_style))
    stylem.add_command(label="清除图层样式", command=lambda: with_tab(studio, clear_styles))
    m.add_cascade(label="图层样式", menu=stylem)

    blendm = tk.Menu(m, tearoff=0)
    for name in L.BLEND_NAMES:
        blendm.add_command(label=name, command=lambda n=name: with_tab(studio, lambda t: set_blend(t, n)))
    m.add_cascade(label="混合模式", menu=blendm)

    opm = tk.Menu(m, tearoff=0)
    for pct in (100, 75, 50, 25, 10):
        opm.add_command(label=f"{pct}%", command=lambda v=pct: with_tab(studio, lambda t: set_opacity(t, v)))
    opm.add_separator()
    opm.add_command(label="自定义…", command=lambda: with_tab(studio, open_opacity))
    m.add_cascade(label="不透明度", menu=opm)

    lockm = tk.Menu(m, tearoff=0)
    for kind in LOCK_KINDS:
        lockm.add_command(label=f"锁定{kind}", command=lambda k=kind: with_tab(studio, lambda t: toggle_lock(t, k)))
    m.add_cascade(label="锁定", menu=lockm)

    vis = tk.Menu(m, tearoff=0)
    vis.add_command(label="显示/隐藏当前图层", command=lambda: with_tab(studio, toggle_visible))
    vis.add_command(label="显示全部图层", command=lambda: with_tab(studio, lambda t: set_all_visible(t, True)))
    vis.add_command(label="隐藏全部图层", command=lambda: with_tab(studio, lambda t: set_all_visible(t, False)))
    m.add_cascade(label="图层可见性", menu=vis)

    m.add_separator()
    m.add_command(label="图层属性…", command=lambda: with_tab(studio, open_props))
    m._group_titles = ["图层", "合并", "样式与属性", "属性"]
    bar.add_cascade(label="图层", menu=m)
    return m


def clear_styles(tab):
    lay = active_layer(tab)
    p = path_of(tab, lay)
    if p is None:
        return
    tab.styles.pop(p, None)
    after_layer_change(tab, f"已清除「{lay.name}」的图层样式")


def with_tab(studio, fn):
    tab = studio.current()
    if tab is None:
        studio.status("没有打开的文档")
        return
    return fn(tab)


def bind_keys(studio):
    binds = {
        "<Control-Shift-n>": lambda: with_tab(studio, new_layer),
        "<Control-j>": lambda: with_tab(studio, duplicate_layer),
        "<Control-l>": lambda: with_tab(studio, open_style),
    }
    for k, fn in binds.items():
        try:
            studio.bind_all(k, lambda e, f=fn: (f(), "break")[1])
        except Exception:
            pass
