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
    comp = L.render(tab.psd, tab.styles, masks=getattr(tab, "masks", None))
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



# ---------- 蒙版 ----------

import numpy as np

try:
    import psdmask as MK
except Exception:                       # 老环境没有这个模块时不要连累整个面板
    MK = None

CHOICES = [
    ("none", "无（删除现有蒙版）", "把这一层的蒙版摘掉，像素不受影响"),
    ("reveal", "图层蒙版 · 显示全部", "整块白色＝全显示，之后用黑笔往里抠"),
    ("hide", "图层蒙版 · 隐藏全部", "整块黑色＝全隐藏，之后用白笔画出来"),
    ("sel", "图层蒙版 · 从选区", "选区之内显示、之外隐藏（可勾反相）"),
    ("alpha", "图层蒙版 · 从图层透明度", "按这一层自己的 alpha 生成蒙版"),
    ("vector", "矢量蒙版 · 按当前路径", "把钢笔/自由钢笔当前那条路径栅格化成蒙版"),
    ("clip", "剪贴蒙版", "只显示在下方图层有像素的地方"),
]


def _bump(tab):
    tab._pix_gen = getattr(tab, "_pix_gen", 0) + 1


def _hist(tab, label):
    """蒙版类操作也进撤销栈（状态在下一个动作/撤销时落盘）。"""
    try:
        import psdhistory as _H
        _H.push(tab, label)
    except Exception:
        pass


def mask_of(tab, layer):
    if MK is None:
        return None
    return MK.of_layer(tab, layer) if layer is not None else None


def _sel_available(tab):
    return bool(getattr(tab, "selarr", None) is not None or getattr(tab, "sel", None))


def _path_available(tab):
    try:
        import psdtoolkit as TK
        paths = TK._paths(tab)
        idx = getattr(tab, "_path_sel", None)
        if idx is None:
            idx = TK._st(tab).get("pen_cur")
        if paths and idx is not None and 0 <= idx < len(paths):
            return len(paths[idx].get("anchors") or []) >= 3
    except Exception:
        pass
    return False


class MaskDialog(tk.Toplevel):
    """蒙版选择/属性对话框：选一类蒙版、调参数、确定后直接进蒙版编辑模式。"""

    def __init__(self, tab, layer):
        super().__init__(tab)
        self.title("蒙版")
        self.tab = tab
        self.layer = layer
        self.result = None
        self.enter = True
        cur = mask_of(tab, layer)

        f = ttk.Frame(self, padding=10)
        f.pack(fill="both", expand=True)

        ttk.Label(f, text=f"图层：{getattr(layer, 'name', '—')}",
                  foreground="#333333").grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 6))

        f.columnconfigure(1, weight=1)
        ttk.Label(f, text="蒙版类型").grid(row=1, column=0, sticky="nw", pady=(2, 0))
        box = ttk.Frame(f)
        box.grid(row=1, column=1, sticky="we", padx=(8, 0))
        self.kind_var = tk.StringVar(value=(cur.kind if cur is not None and cur.kind in
                                            [MK.KIND_BITMAP, MK.KIND_VECTOR, MK.KIND_CLIP]
                                            else "none"))
        self._radios = {}
        for key, label, desc in CHOICES:
            rb = ttk.Radiobutton(box, text=label, value=key, variable=self.kind_var,
                                 command=self._sync_desc)
            rb.pack(anchor="w")
            self._radios[key] = rb
            state = "normal"
            if key == "none" and cur is None:
                rb.configure(state="disabled")
            if key == "sel" and not _sel_available(tab):
                rb.configure(state="disabled")
            if key == "vector" and not _path_available(tab):
                rb.configure(state="disabled")
            if key == "alpha":
                try:
                    if getattr(layer, "width", 0) == 0:
                        rb.configure(state="disabled")
                except Exception:
                    pass
        self.desc = ttk.Label(f, text="", foreground="#555555", wraplength=290,
                              justify="left", anchor="w")
        self.desc.grid(row=2, column=1, sticky="we", padx=(8, 0), pady=(4, 8))

        opts = ttk.LabelFrame(f, text="参数", padding=8)
        opts.grid(row=3, column=0, columnspan=2, sticky="we", pady=(4, 0))
        opts.columnconfigure(1, weight=1)

        self.v_inv = tk.BooleanVar(value=False)
        ttk.Checkbutton(opts, text="反相（黑白对调）", variable=self.v_inv).grid(row=0, column=0, columnspan=2, sticky="w")

        self.v_feather = tk.IntVar(value=int(cur.feather) if cur else 0)
        ttk.Label(opts, text="羽化 px").grid(row=1, column=0, sticky="w", pady=(4, 0))
        e1 = ttk.Spinbox(opts, from_=0, to=250, textvariable=self.v_feather, width=8)
        e1.grid(row=1, column=1, sticky="w", padx=(6, 0), pady=(4, 0))

        self.v_density = tk.IntVar(value=int(cur.density) if cur else 100)
        ttk.Label(opts, text="密度 %").grid(row=2, column=0, sticky="w", pady=(2, 0))
        ttk.Spinbox(opts, from_=0, to=100, textvariable=self.v_density, width=8).grid(
            row=2, column=1, sticky="w", padx=(6, 0), pady=(2, 0))

        self.v_link = tk.BooleanVar(value=bool(cur.linked) if cur else True)
        ttk.Checkbutton(opts, text="链接蒙版（取消链接后图层动、蒙版不动）",
                        variable=self.v_link).grid(row=3, column=0, columnspan=2, sticky="w", pady=(4, 0))

        btns = ttk.Frame(f)
        btns.grid(row=4, column=0, columnspan=2, sticky="we", pady=(10, 0))
        ttk.Button(btns, text="取消", command=self.destroy).pack(side="right", padx=3)
        ttk.Button(btns, text="确定（进入蒙版编辑）", command=lambda: self.ok(True)).pack(side="right")
        ttk.Button(btns, text="仅应用", command=lambda: self.ok(False)).pack(side="right", padx=(0, 3))
        if cur is not None:
            ttk.Button(btns, text="删除蒙版", command=self.delete).pack(side="left")

        self._sync_desc()
        polish(self)
        try:
            self.minsize(372, 0)
        except Exception:
            pass

    def _sync_desc(self):
        key = self.kind_var.get()
        for k, _lbl, desc in CHOICES:
            if k == key:
                self.desc.configure(text="说明：" + desc)
                break

    def delete(self):
        self.result = dict(choice="none", enter=False)
        self.destroy()

    def ok(self, enter):
        key = self.kind_var.get()
        if key in ("sel",) and not _sel_available(self.tab):
            messagebox.showwarning("没有选区", "先在画布上做一个选区，再用「从选区」生成蒙版。", parent=self)
            return
        if key == "vector" and not _path_available(self.tab):
            messagebox.showwarning("没有路径", "先用钢笔或自由钢笔勾一条闭合路径（至少 3 个点）。", parent=self)
            return
        self.result = dict(choice=key, invert=bool(self.v_inv.get()),
                           feather=int(self.v_feather.get()),
                           density=int(self.v_density.get()),
                           linked=bool(self.v_link.get()), enter=bool(enter))
        self.destroy()


def apply_mask_choice(tab, layer, res):
    """把对话框的选择落到 tab.masks；返回 (蒙版或 None, 说明文字)。"""
    choice = res["choice"]
    _hist(tab, "蒙版" if choice != "none" else "删除蒙版")
    if choice == "none":
        MK.drop(tab, layer)
        return None, "已删除蒙版"

    f, dk, link = res["feather"], res["density"], res["linked"]
    if choice == "clip":
        m = MK.Mask(MK.KIND_CLIP, None, True, link, dk, f, "剪贴")
        m.touch()
        MK.put(tab, layer, m)
        return m, "剪贴蒙版（只显示在下方图层像素处）"

    if choice == "reveal":
        arr = MK.filled(tab.psd, 255)
        src = "显示全部"
    elif choice == "hide":
        arr = MK.filled(tab.psd, 0)
        src = "隐藏全部"
    elif choice == "sel":
        arr = MK.from_selection(tab)
        if arr is None:
            return None, "没有可用选区"
        src = "选区"
    elif choice == "alpha":
        arr = MK.from_layer_alpha(tab.psd, layer)
        if arr is None:
            return None, "该图层没有可用于生成蒙版的像素"
        src = "图层透明度"
    elif choice == "vector":
        arr = MK.from_path(tab)
        if arr is None:
            return None, "当前路径无法栅格化"
        src = "路径"
    else:
        return None, "未知的蒙版类型"

    if res.get("invert"):
        arr = MK.invert(arr)
        src += "·反相"
    kind = MK.KIND_VECTOR if choice == "vector" else MK.KIND_BITMAP
    m = MK.Mask(kind, arr, True, link, dk, f, src)
    m.touch()
    MK.put(tab, layer, m)
    return m, m.label()


def open_mask_dialog(tab, layer=None):
    layer = layer if layer is not None else active_layer(tab)
    if layer is None:
        tab.studio.status("请先选中一个图层（组暂不支持蒙版）")
        return
    if MK is None:
        tab.studio.status("蒙版模块没装好（psdmask.py 缺失）")
        return
    if not guard(tab, layer):
        return
    dlg = MaskDialog(tab, layer)
    polish(dlg)
    tab.wait_window(dlg)
    if not dlg.result:
        return
    m, note = apply_mask_choice(tab, layer, dlg.result)
    _bump(tab)
    after_layer_change(tab, f"「{layer.name}」蒙版：{note}")
    if m is not None and dlg.result.get("enter") and m.kind != MK.KIND_CLIP:
        enter_mask_edit(tab, layer)


def enter_mask_edit(tab, layer=None):
    """进入蒙版编辑模式：画布上被遮住的区域铺红色，画笔按前景色明度写黑/白。"""
    if MK is None:
        return
    layer = layer if layer is not None else active_layer(tab)
    if layer is None:
        tab.studio.status("请先选中带蒙版的图层")
        return
    p = MK.path_of(tab, layer)
    m = MK.by_path(tab, p) if p is not None else None
    if m is None:
        tab.studio.status("这一层还没有蒙版，先双击蒙版格子建一个")
        return
    if m.kind == MK.KIND_CLIP:
        tab.studio.status("剪贴蒙版没有可涂的灰度，直接改下方图层的形状即可")
        return
    tab.mask_edit = p
    tab.mask_edit_layer = layer
    try:                                # 进蒙版编辑时切到画笔，光标直接能涂
        import psdedit_ui as EDU
        if (getattr(tab, "tool_def", None) or {}).get("kind") != "brush":
            tb = getattr(tab.studio, "toolbox", None)
            if tb is not None and hasattr(tb, "select_by_id"):
                tb.select_by_id("brush")          # 工具箱按钮也跟着亮起来
            else:
                import psdtoolbox as TB
                for entry in getattr(TB, "TOOLS", []) or []:
                    group = entry if isinstance(entry, (list, tuple)) else [entry]
                    for tool in group:
                        if isinstance(tool, dict) and tool.get("kind") == "brush":
                            EDU.set_tool(tab, tool)
                            break
    except Exception:
        pass
    tab.refresh()
    tab.studio.status(f"蒙版编辑：正在编辑「{layer.name}」的{m.kind} · 画笔涂黑=隐藏、涂白=显示（Esc 退出）")


def exit_mask_edit(tab, note=""):
    if getattr(tab, "mask_edit", None) is None:
        return False
    tab.mask_edit = None
    tab.mask_edit_layer = None
    tab.paint_points = None
    try:
        tab.canvas.delete("stroke")
    except Exception:
        pass
    tab.refresh()
    if note:
        tab.studio.status(note)
    return True


def toggle_mask_enabled(tab, layer=None):
    layer = layer if layer is not None else active_layer(tab)
    m = mask_of(tab, layer) if layer is not None else None
    if m is None:
        tab.studio.status("这一层没有蒙版")
        return
    _hist(tab, "停用/启用蒙版")
    m.enabled = not m.enabled
    _bump(tab)
    after_layer_change(tab, f"蒙版{'已启用' if m.enabled else '已停用（Shift+点击蒙版格子同效）'}")


def invert_mask(tab, layer=None):
    layer = layer if layer is not None else active_layer(tab)
    m = mask_of(tab, layer) if layer is not None else None
    if m is None or m.arr is None:
        tab.studio.status("这一层没有可反相的蒙版像素")
        return
    _hist(tab, "反相蒙版")
    m.arr = MK.invert(m.arr)
    m.touch()
    _bump(tab)
    after_layer_change(tab, "蒙版已反相")


def remove_mask(tab, layer=None):
    layer = layer if layer is not None else active_layer(tab)
    if layer is None:
        return
    if mask_of(tab, layer) is None:
        tab.studio.status("这一层没有蒙版")
        return
    _hist(tab, "删除蒙版")
    exit_mask_edit(tab)
    MK.drop(tab, layer)
    _bump(tab)
    after_layer_change(tab, f"已删除「{layer.name}」的蒙版")


def mask_context_menu(tab, layer, event):
    m = mask_of(tab, layer)
    menu = tk.Menu(tab, tearoff=0)
    menu.add_command(label="蒙版选择对话框…", command=lambda: open_mask_dialog(tab, layer))
    if m is not None:
        menu.add_command(label="进入蒙版编辑", command=lambda: enter_mask_edit(tab, layer))
        menu.add_command(label="退出蒙版编辑", command=lambda: exit_mask_edit(tab, "已退出蒙版编辑"))
        menu.add_command(label="停用/启用蒙版", command=lambda: toggle_mask_enabled(tab, layer))
        menu.add_command(label="反相蒙版", command=lambda: invert_mask(tab, layer))
        menu.add_separator()
        menu.add_command(label="删除蒙版", command=lambda: remove_mask(tab, layer))
    try:
        menu.tk_popup(event.x_root, event.y_root)
    finally:
        menu.grab_release()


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

    maskm = tk.Menu(m, tearoff=0)
    maskm.add_command(label="蒙版选择对话框…", command=lambda: with_tab(studio, lambda t: open_mask_dialog(t)))
    maskm.add_command(label="进入蒙版编辑", command=lambda: with_tab(studio, lambda t: enter_mask_edit(t)))
    maskm.add_command(label="退出蒙版编辑", command=lambda: with_tab(studio, lambda t: exit_mask_edit(t, "已退出蒙版编辑")))
    maskm.add_separator()
    maskm.add_command(label="停用/启用蒙版", command=lambda: with_tab(studio, lambda t: toggle_mask_enabled(t)))
    maskm.add_command(label="反相蒙版", command=lambda: with_tab(studio, lambda t: invert_mask(t)))
    maskm.add_command(label="删除蒙版", command=lambda: with_tab(studio, lambda t: remove_mask(t)))
    m.add_cascade(label="蒙版", menu=maskm)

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
        "<Control-Alt-m>": lambda: with_tab(studio, lambda t: open_mask_dialog(t)),
    }
    for k, fn in binds.items():
        try:
            studio.bind_all(k, lambda e, f=fn: (f(), "break")[1])
        except Exception:
            pass


# ---------- 图层面板底部图标按钮 ----------
import psdfilladj as FA


def _next_name(tab, prefix):
    n = 1
    exist = set()
    def walk(node):
        for ch in node:
            exist.add(ch.name)
            if ch.is_group():
                walk(ch)
    walk(tab.psd)
    while f"{prefix} {n}" in exist:
        n += 1
    return f"{prefix} {n}"


def _insert_near(tab, new, layer=None, into_group=False):
    """插到当前图层上面；当前选中的是组就放进组里最上层（PS 的默认行为）。"""
    psd = tab.psd
    cur = layer if layer is not None else selected_layer(tab)
    if cur is not None and cur.is_group() and into_group:
        cur.insert(0, new)
        return
    # psd-tools 的层序：列表下标越大越靠上（append 就是加到最顶），
    # 所以「插到某层上面」= 插在它的 index + 1。
    parent = getattr(cur, "parent", None) if cur is not None else None
    if parent is not None and parent.is_group():
        parent.insert(list(parent).index(cur) + 1, new)
    elif cur is not None:
        psd.insert(list(psd).index(cur) + 1, new)
    else:
        psd.append(new)


def selected_layer(tab):
    """当前选中项（组也算），没有就 None。"""
    try:
        sel = tab.tree.selection()
    except Exception:
        sel = ()
    if not sel:
        return None
    lay = tab.nodes.get(sel[0])
    if lay is None:
        return None
    return lay


def new_layer_quick(tab):
    """新建图层：不弹框，直接「图层 N」，插到当前图层上面。"""
    from psd_tools.api.layers import PixelLayer
    from PIL import Image as _Im
    lay = PixelLayer.frompil(_Im.new("RGBA", tab.psd.size, (0, 0, 0, 0)), tab.psd, "tmp")
    lay.name = _next_name(tab, "图层")
    _insert_near(tab, lay)
    after_layer_change(tab, f"已新建图层「{lay.name}」", reselect=lay)


def new_group(tab):
    """创建图层组：空组插到当前图层上面；当前是组就进组。"""
    from psd_tools.api.layers import Group
    grp = Group.new(name=_next_name(tab, "组"))
    _insert_near(tab, grp, into_group=True)
    after_layer_change(tab, f"已创建图层组「{grp.name}」", reselect=grp)


# ---------- 背景图层（锁定） ----------

try:
    import psddialogs as _PD
except Exception:           # pragma: no cover
    _PD = None

_BG_NAMES = ("背景", "Background", "背景图层")


def is_background(tab, lay=None):
    """最底层、名字是「背景」的那一层，等价于 PS 的锁定背景。"""
    if lay is None:
        lay = selected_layer(tab)
    if lay is None or lay.is_group():
        return False
    try:
        layers = list(tab.psd)
    except Exception:
        return False
    if lay not in layers or layers.index(lay) != 0:
        return False
    return (lay.name or "").strip() in _BG_NAMES


def _hex_rgb(c, default=(255, 255, 255)):
    try:
        c = (c or "").lstrip("#")
        return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))
    except Exception:
        return default


class NewFromBgDialog(_PD._Dlg if _PD else object):
    """双击锁定背景弹出：PS 的「新建图层」，把背景换成可编辑的普通图层。"""

    def __init__(self, master, size, fg_hex):
        self._size = size
        self._fg = fg_hex or "#FFFFFF"
        super().__init__(master, "新建图层", 620, 380)

    def _build(self):
        P = _PD
        body = tk.Frame(self.box, bg=P.BG)
        body.pack(fill="both", expand=True, padx=16, pady=(14, 4))
        body.grid_columnconfigure(1, weight=1)
        tk.Label(body, text="背景图层已锁定，不能直接删除或编辑。\n"
                            "在这里新建一个图层顶替它，原来那块背景会被移除。",
                 bg=P.BG, fg=P.DIM, font=P.F_UI, justify="left", anchor="w")\
            .grid(row=0, column=0, columnspan=2, sticky="we", pady=(0, 12))
        tk.Label(body, text="名称", bg=P.BG, fg=P.FG, font=P.F_UI)\
            .grid(row=1, column=0, sticky="w", pady=4)
        self.name_var = tk.StringVar(value="图层 0")
        ent = tk.Entry(body, textvariable=self.name_var, bg=P.BG2, fg=P.FG,
                       insertbackground=P.FG, relief="flat", font=P.F_UI, bd=0,
                       highlightthickness=1, highlightbackground="#55595c",
                       highlightcolor=P.ACC)
        ent.grid(row=1, column=1, sticky="we", padx=(10, 0), pady=4, ipady=5)
        ent.bind("<Return>", lambda e: self._ok())
        tk.Label(body, text="颜色", bg=P.BG, fg=P.FG, font=P.F_UI)\
            .grid(row=2, column=0, sticky="w", pady=4)
        cf = tk.Frame(body, bg=P.BG)
        cf.grid(row=2, column=1, sticky="we", padx=(10, 0))
        self.fill_var = tk.StringVar(value="无填充")
        for t in ("无填充", "白色", "前景色"):
            tk.Radiobutton(cf, text=t, variable=self.fill_var, value=t, bg=P.BG,
                           fg=P.FG, selectcolor=P.BG2, activebackground=P.BG,
                           activeforeground=P.FG, font=P.F_UI, bd=0,
                           highlightthickness=0).pack(side="left", padx=(0, 8))
        tk.Label(body, text="不透明度", bg=P.BG, fg=P.FG, font=P.F_UI)\
            .grid(row=3, column=0, sticky="w", pady=4)
        self.op_var = tk.IntVar(value=100)
        tk.Scale(body, from_=0, to=100, orient="horizontal", variable=self.op_var,
                 bg=P.BG, fg=P.FG, troughcolor=P.BG2, highlightthickness=0,
                 bd=0, font=P.F_UI, showvalue=True)\
            .grid(row=3, column=1, sticky="we", padx=(10, 0))
        foot = tk.Frame(self.box, bg=P.BG)
        foot.pack(fill="x", padx=16, pady=12)
        P._btn(foot, "取消", self._cancel, 7).pack(side="right", padx=4)
        P._btn(foot, "创建", self._ok, 7, acc=True).pack(side="right", padx=4)
        ent.focus_force()
        self._ent = ent

    def _ok(self):
        name = (self.name_var.get() or "").strip() or "图层 0"
        self.result = {"name": name, "fill": self.fill_var.get(),
                       "opacity": int(self.op_var.get())}
        self._close()


def background_to_layer(tab, lay=None):
    """锁定背景 → 新建一个普通图层顶替，原背景块删除。"""
    from psd_tools.api.layers import PixelLayer

    bg = lay if (lay is not None and is_background(tab, lay)) else None
    if bg is None:
        for l in list(tab.psd):
            if is_background(tab, l):
                bg = l
                break
    if bg is None:
        tab.studio.status("没有锁定背景，直接删就行")
        return
    fg_hex = getattr(tab.studio, "fg_hex", "#FFFFFF")
    d = NewFromBgDialog(tab, tab.psd.size, fg_hex)
    r = d.wait()
    if not r:
        return
    size = tab.psd.size
    fill = r["fill"]
    if fill == "白色":
        img = Image.new("RGBA", size, (255, 255, 255, 255))
    elif fill == "前景色":
        img = Image.new("RGBA", size, _hex_rgb(fg_hex) + (255,))
    else:
        img = Image.new("RGBA", size, (0, 0, 0, 0))
    op = max(0, min(100, int(r.get("opacity", 100))))
    if op < 100:
        img.putalpha(img.getchannel("A").point(lambda a: int(a * op / 100.0)))
    new = PixelLayer.frompil(img, tab.psd, "tmp")
    new.name = r["name"]
    try:
        idx = list(tab.psd).index(bg)
    except ValueError:
        idx = 0
    tab.psd.remove(bg)
    tab.psd.insert(idx, new)          # 原位置（最底层），不改变其它层顺序
    after_layer_change(tab, f"背景已替换为可编辑图层「{new.name}」", reselect=new)


def delete_selected(tab):
    """删除按钮：像素层直接删，组连子层一起删；锁定背景走「新建图层顶替」。"""
    lay = selected_layer(tab)
    if lay is None:
        tab.studio.status("请先选中一个图层或组")
        return
    if is_background(tab, lay):
        tab.studio.status("「背景」是锁定图层，不能直接删；双击它或再点一次删除，用新图层顶替")
        return background_to_layer(tab, lay)
    what = "图层组" if lay.is_group() else "图层"
    if not messagebox.askyesno("删除" + what, f"删除{what}「{lay.name}」？", parent=tab):
        return
    parent = getattr(lay, "parent", None)
    if parent is not None and parent.is_group():
        parent.remove(lay)
    else:
        tab.psd.remove(lay)
    after_layer_change(tab, f"已删除{what}「{lay.name}」")


# ---------- 填充 / 调整图层 ----------

def _ask_params(tab, title, rows, initial=None):
    """通用参数对话框：一行一个滑块 + 数字输入，返回 dict 或 None。"""
    win = tk.Toplevel(tab)
    win.title(title)
    win.transient(tab.winfo_toplevel())
    win.resizable(False, False)
    body = ttk.Frame(win, padding=10)
    body.pack(fill="both", expand=True)
    val = {}

    for i, (label, key, lo, hi, dflt, step, unit) in enumerate(rows):
        d = (initial or {}).get(key, dflt)
        var = tk.DoubleVar(value=d)
        val[key] = var
        ttk.Label(body, text=label).grid(row=i, column=0, sticky="w", pady=3)
        sc = ttk.Scale(body, from_=lo, to=hi, variable=var, length=190)
        sc.grid(row=i, column=1, sticky="we", padx=6, pady=3)
        ent = tk.Entry(body, width=7, justify="right")
        ent.grid(row=i, column=2, sticky="e", pady=3)
        ent.insert(0, ("%g" % float(d)))

        def sync_from_scale(e=None, var=var, ent=ent):
            ent.delete(0, "end")
            ent.insert(0, "%g" % round(float(var.get()), 2))

        def sync_to_scale(e=None, var=var, ent=ent):
            try:
                var.set(float(ent.get()))
            except Exception:
                pass

        sc.configure(command=sync_from_scale)
        ent.bind("<Return>", sync_to_scale)
        ent.bind("<FocusOut>", sync_to_scale)
        if unit:
            ttk.Label(body, text=unit).grid(row=i, column=3, sticky="w")

    out = {}

    def ok(_=None):
        for k, v in val.items():
            out[k] = float(v.get())
        win.destroy()

    def cancel(_=None):
        win.destroy()

    btns = ttk.Frame(body)
    btns.grid(row=len(rows), column=0, columnspan=4, sticky="e", pady=(10, 0))
    ttk.Button(btns, text="确定", command=ok).pack(side="right", padx=(6, 0))
    ttk.Button(btns, text="取消", command=cancel).pack(side="right")
    win.grab_set()
    win.wait_window()
    return out or None


def new_fill(tab, kind):
    """新建填充图层：纯色 / 渐变 / 图案。"""
    params = {}
    try:
        if kind == "纯色填充":
            c = colorchooser.askcolor(title="纯色填充 - 颜色", parent=tab,
                                      color=getattr(tab.studio, "fg_color", "#808080") or "#808080")
            if not c or not c[0]:
                return
            params["color"] = tuple(int(v) for v in c[0])
        elif kind == "渐变填充":
            c1 = colorchooser.askcolor(title="渐变 - 起始颜色", parent=tab, color="#ffffff")
            if not c1 or not c1[0]:
                return
            c2 = colorchooser.askcolor(title="渐变 - 结束颜色", parent=tab, color="#000000")
            if not c2 or not c2[0]:
                return
            p = _ask_params(tab, "渐变填充", [("角度", "angle", 0, 360, 90, 1, "°")])
            if p is None:
                return
            params = dict(c1=tuple(int(v) for v in c1[0]),
                          c2=tuple(int(v) for v in c2[0]), angle=p.get("angle", 90))
        else:
            p = _ask_pattern(tab)
            if p is None:
                return
            params = {"pattern": p}
    except Exception as e:
        tab.studio.status(f"创建填充图层失败：{e}")
        return
    lay = FA.fill_layer(tab, kind, params)
    _insert_near(tab, lay)
    after_layer_change(tab, f"已新建「{lay.name}」", reselect=lay)


def _ask_pattern(tab):
    win = tk.Toplevel(tab)
    win.title("图案填充")
    win.transient(tab.winfo_toplevel())
    body = ttk.Frame(win, padding=10)
    body.pack()
    var = tk.StringVar(value=FA.PATTERN_NAMES[0])
    for n in FA.PATTERN_NAMES:
        ttk.Radiobutton(body, text=n, value=n, variable=var).pack(anchor="w")
    out = {}

    def ok():
        out["v"] = var.get()
        win.destroy()
    ttk.Button(body, text="确定", command=ok).pack(anchor="e", pady=(8, 0))
    win.grab_set()
    win.wait_window()
    return out.get("v")


def new_adjust(tab, kind):
    """新建调整图层：弹参数框 → 透明承载层 + 参数，合成时生效。"""
    rows = FA.ADJ_SPECS.get(kind, [])
    params = {}
    if rows:
        p = _ask_params(tab, kind, rows)
        if p is None:
            return
        params = p
    lay, spec = FA.adjustment_layer(tab, kind, params)
    _insert_near(tab, lay)
    after_layer_change(tab, f"已新建调整图层「{kind}」", reselect=lay)


def edit_adjust(tab, layer):
    """双击调整图层：改参数。"""
    spec = FA.spec_of(layer)
    if spec is None:
        return
    rows = FA.ADJ_SPECS.get(spec.get("kind"), [])
    if not rows:
        tab.studio.status(f"「{layer.name}」没有可调参数")
        return
    p = _ask_params(tab, spec.get("kind"), rows, initial=spec.get("params"))
    if p is None:
        return
    spec["params"].update(p)
    after_layer_change(tab, f"已更新「{layer.name}」")


def open_fill_adjust(tab, anchor=None):
    """按钮弹的飞出菜单：填充三类 + 调整若干。"""
    m = tk.Menu(tab, tearoff=0)
    fill = tk.Menu(m, tearoff=0)
    for n in FA.FILL_NAMES:
        fill.add_command(label=n, command=lambda n=n: new_fill(tab, n))
    m.add_cascade(label="填充", menu=fill)
    adj = tk.Menu(m, tearoff=0)
    for n in FA.ADJ_NAMES:
        adj.add_command(label=n, command=lambda n=n: new_adjust(tab, n))
    m.add_cascade(label="调整", menu=adj)
    try:
        if anchor is not None:
            x = anchor.winfo_rootx()
            y = anchor.winfo_rooty() + anchor.winfo_height()
            m.tk_popup(x, y)
        else:
            m.tk_popup(tab.winfo_pointerx(), tab.winfo_pointery())
    finally:
        m.grab_release()
