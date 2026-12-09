#!/usr/bin/env python3
"""选项栏 / 面板显隐 / 排列 —— 让「工具」与「窗口」菜单里原本占位的东西真能干活。

对外接口：
    OptionsBar(studio)            顶部选项栏（随当前工具变形，PS 2022 的选项条）
    toggle_panel(studio, name, on)窗口面板显隐（工具 / 图层 / 选项 / 历史记录…）
    workspace(studio, name)       工作区切换（基本 / 绘画 / 摄影 / 3D）
    arrange(studio, mode)         排列浮动窗口（层叠 / 水平 / 垂直 / 浮动）
    PresetsManager(studio)        预设管理器（画笔 / 图案 / 自定形状 / 样式 / 渐变）
"""
import os
import time
import tkinter as tk
from tkinter import ttk, messagebox, simpledialog

import psdedit_ui as EDU
import psdicons as ICO
import psdgradient as GRAD
import psdgradient_ui as GDUI
from PIL import ImageTk

# 画笔类工具共用的五个参数：中文名 / 内部键 / 最小 / 最大 / 是否百分比
BRUSH_PARAMS = [
    ("大小", "size", 1, 500, False),
    ("硬度", "hardness", 0, 100, True),
    ("不透明度", "opacity", 0, 100, True),
    ("流量", "flow", 0, 100, True),
    ("间距", "spacing", 1, 500, False),      # 间距本身就是百分比，不是 0~1 的小数
]

BRUSH_TOOLS = ("画笔工具", "橡皮擦工具", "仿制图章工具", "图案图章工具",
               "历史记录画笔工具", "颜色替换工具", "混合画笔工具")

# ---------------------------------------------------------------- 新接入工具的选项
# ("spin", 标签, 键, 默认, 最小, 最大) / ("combo", 标签, 键, 默认, 候选)
# / ("check", 标签, 键, 默认) / ("btn", 标签, 动作, 附加参数)
_PEN_BTNS = [("btn", "路径→选区", "pen", "sel"), ("btn", "填充路径", "pen", "fill"),
             ("btn", "描边路径", "pen", "stroke"), ("btn", "删除路径", "pen", "del")]
_SHAPE_SPECS = [("combo", "填充", "填充", "前景色", ["前景色", "背景色", "无"]),
                ("combo", "描边", "描边", "无", ["无", "前景色", "背景色"]),
                ("spin", "描边宽度", "描边宽度", 3, 1, 80),
                ("spin", "半径", "半径", 16, 0, 200),
                ("spin", "边数", "边数", 6, 3, 20)]

TOOLKIT_SPECS = {
    "魔棒工具": [("spin", "容差", "容差", 32, 0, 255), ("check", "连续", "连续", True),
                 ("check", "取样所有图层", "取样所有图层", False)],
    "快速选择工具": [("spin", "容差", "容差", 32, 0, 255)],
    "对象选择工具": [("spin", "容差", "容差", 30, 0, 255),
                     ("check", "取样所有图层", "取样所有图层", False)],
    "切片工具": [("btn", "存储切片…", "slices", None), ("btn", "清空切片", "clear_slices", None)],
    "切片选择工具": [("btn", "清空切片", "clear_slices", None), ("btn", "存储切片…", "slices", None)],
    "图框工具": [("combo", "内容", "内容", "适应", ["适应", "填满"])],
    "3D 材质吸管工具": [("combo", "取样大小", "取样", "取样点",
                         ["取样点", "3×3 平均", "5×5 平均"])],
    "颜色取样器工具": [("btn", "清除取样点", "clear_samples", None)],
    "标尺工具": [("btn", "清除标尺", "clear_rulers", None)],
    "注释工具": [("btn", "清除注释", "clear_notes", None)],
    "计数工具": [("combo", "标记颜色", "标记颜色", "#FF3B30",
                  ["#FF3B30", "#34C759", "#0A84FF", "#FFD60A"]),
                 ("btn", "清除计数", "clear_counts", None)],
    "污点修复画笔工具": [("combo", "类型", "类型", "内容识别", ["内容识别", "近似匹配"])],
    "修复画笔工具": [("combo", "源", "源", "取样", ["取样", "图案"])],
    "修补工具": [("combo", "源", "源", "源", ["源", "图案"])],
    "内容感知移动工具": [("combo", "结构", "结构", "宽松", ["宽松", "严格", "非常严格"])],
    "红眼工具": [("spin", "瞳孔大小", "瞳孔大小", 50, 10, 100),
                 ("spin", "变暗量", "变暗量", 50, 0, 100)],
    "历史记录画笔工具": [("combo", "状态", "状态", "上一状态", ["上一状态"])],
    "历史记录艺术画笔工具": [("combo", "风格", "风格", "紧绷",
                              ["紧绷", "松散", "轻快", "浓密"]),
                             ("combo", "区域", "区域", "标准", ["标准", "大", "小"])],
    "魔术橡皮擦工具": [("spin", "容差", "容差", 32, 0, 255), ("check", "连续", "连续", True),
                       ("spin", "不透明度", "不透明度", 100, 0, 100)],
    "背景橡皮擦工具": [("spin", "容差", "容差", 30, 0, 255),
                       ("check", "保护前景色", "保护前景色", False),
                       ("combo", "取样", "取样", "连续", ["连续", "一次", "背景色板"])],
    "油漆桶工具": [("combo", "填充", "填充", "前景色", ["前景色", "背景色", "图案"]),
                   ("spin", "容差", "容差", 32, 0, 255), ("check", "连续", "连续", True),
                   ("check", "取样所有图层", "取样所有图层", False),
                   ("spin", "不透明度", "不透明度", 100, 0, 100),
                   ("combo", "模式", "模式", "正常",
                    ["正常", "正片叠底", "滤色", "叠加", "柔光", "差值"])],
    "3D 材质拖放工具": [("spin", "不透明度", "不透明度", 100, 0, 100)],
    "模糊工具": [("spin", "大小", "大小", 40, 1, 400), ("spin", "强度", "强度", 50, 0, 100),
                 ("spin", "半径", "半径", 6, 1, 40)],
    "锐化工具": [("spin", "大小", "大小", 40, 1, 400), ("spin", "强度", "强度", 60, 0, 100),
                 ("spin", "半径", "半径", 2, 1, 20)],
    "涂抹工具": [("spin", "大小", "大小", 40, 1, 400), ("spin", "强度", "强度", 50, 0, 100)],
    "减淡工具": [("spin", "大小", "大小", 40, 1, 400), ("spin", "强度", "强度", 50, 0, 100),
                 ("combo", "模式", "模式", "中间调", ["阴影", "中间调", "高光"])],
    "加深工具": [("spin", "大小", "大小", 40, 1, 400), ("spin", "强度", "强度", 50, 0, 100),
                 ("combo", "模式", "模式", "中间调", ["阴影", "中间调", "高光"])],
    "海绵工具": [("spin", "大小", "大小", 40, 1, 400), ("spin", "强度", "强度", 50, 0, 100),
                 ("combo", "模式", "模式", "饱和", ["饱和", "去饱和"])],
    "钢笔工具": _PEN_BTNS + [("spin", "描边宽度", "描边宽度", 3, 1, 60)],
    "自由钢笔工具": _PEN_BTNS,
    "弯度钢笔工具": _PEN_BTNS,
    "添加锚点工具": _PEN_BTNS,
    "删除锚点工具": _PEN_BTNS,
    "转换点工具": _PEN_BTNS,
    "路径选择工具": [("btn", "路径→选区", "pen", "sel"), ("btn", "删除路径", "pen", "del")],
    "直接选择工具": [("btn", "路径→选区", "pen", "sel"), ("btn", "删除路径", "pen", "del")],
    "矩形工具": _SHAPE_SPECS, "圆角矩形工具": _SHAPE_SPECS, "椭圆工具": _SHAPE_SPECS,
    "多边形工具": _SHAPE_SPECS, "直线工具": _SHAPE_SPECS, "自定形状工具": _SHAPE_SPECS,
    "3D 旋转工具": [("spin", "灵敏度", "灵敏度", 100, 10, 300),
                    ("spin", "透视距离", "透视距离", 1200, 200, 4000)],
    "3D 环绕工具": [("spin", "灵敏度", "灵敏度", 100, 10, 300),
                    ("spin", "透视距离", "透视距离", 1200, 200, 4000)],
    "3D 滚动工具": [("spin", "灵敏度", "灵敏度", 100, 10, 300),
                    ("spin", "透视距离", "透视距离", 1200, 200, 4000)],
    "3D 平移工具": [("spin", "灵敏度", "灵敏度", 100, 10, 300)],
}

SELECT_TOOLS = ("矩形选框工具", "椭圆选框工具", "单行选框工具", "单列选框工具")
LASSO_TOOLS = ("套索工具", "多边形套索工具", "磁性套索工具")


def _is_brush(cn):
    return cn in BRUSH_TOOLS or "画笔" in cn or "橡皮" in cn or "图章" in cn


class OptionsBar(ttk.Frame):
    """PS 2022 的选项条：放在菜单栏下面、画布上面，随工具切换重建。"""

    def __init__(self, studio):
        super().__init__(studio, padding=(6, 3))
        self.studio = studio
        self._vars = []          # 保住 Tk 变量，否则被回收后输入框会变空
        self._mode_widgets = []  # (工具名, [(模式, Canvas)]) —— 四个选区模式小图标
        self.body = ttk.Frame(self)
        self.body.pack(fill="x")
        self.title = ttk.Label(self.body, text="", font=("", 10, "bold"))
        self.title.pack(side="left", padx=(2, 10))
        self.holder = ttk.Frame(self.body)
        self.holder.pack(side="left", fill="x", expand=True)
        self.sync()

    # ---------------- 重建 ----------------
    def sync(self):
        for w in self.holder.winfo_children():
            w.destroy()
        self._vars = []
        self._mode_widgets = []
        tb = getattr(self.studio, "toolbox", None)
        if tb is None:
            return
        tool = tb.current_tool()
        cn = tool["cn"]
        self.title.configure(text=cn.replace("工具", ""))

        if _is_brush(cn):
            self._brush_row(cn)
        elif cn in SELECT_TOOLS:
            self._select_row(cn)
        elif cn in LASSO_TOOLS:
            self._feather_row(cn)
        elif cn == "吸管工具":
            self._combo_row(cn, "取样大小", ["取样点", "3×3 平均", "5×5 平均", "101×101 平均"], "取样")
        elif cn == "移动工具":
            self._check_row(cn, "自动选择", "自动选择图层", True)
            self._check_row(cn, "显示变换控件", "显示变换控件", False)
        elif cn == "渐变工具":
            self._gradient_row(cn)
        elif cn == "裁剪工具":
            self._combo_row(cn, "裁剪比例", ["无限制", "1:1", "3:2", "2:3", "4:3", "16:9", "自定"], "比例")
        elif cn in ("抓手工具", "缩放工具"):
            self._check_row(cn, "滚动所有窗口", "缩放时滚动所有窗口", False)
            self._combo_row(cn, "缩放级别", ["实际像素", "适合屏幕", "填充屏幕", "33.3%", "50%", "100%", "200%"], "缩放")
        else:
            if cn not in TOOLKIT_SPECS:
                ttk.Label(self.holder, text="该工具暂无参数", foreground="#777").pack(side="left")

        if cn in TOOLKIT_SPECS:
            self._spec_row(cn)

    # ---------------- 各类控件 ----------------
    def _opts(self, cn):
        return self.studio.tool_opts.setdefault(cn, {})

    def _brush_row(self, cn):
        b = self.studio.current_brush()
        for label, key, lo, hi, pct in BRUSH_PARAMS:
            v = b.get(key, 1.0)
            num = int(round(float(v) * 100)) if pct else int(round(float(v)))
            ttk.Label(self.holder, text=label).pack(side="left", padx=(0, 2))
            var = tk.IntVar(value=max(lo, min(hi, num)))
            self._vars.append(var)
            sp = ttk.Spinbox(self.holder, from_=lo, to=hi, textvariable=var, width=5,
                             command=lambda k=key, p=pct, v=var, l=label, a=lo, b=hi:
                             self._set_brush(k, p, v, l, a, b))
            sp.pack(side="left", padx=(0, 8))
            sp.bind("<Return>", lambda e, k=key, p=pct, v=var, l=label, a=lo, b=hi:
                    self._set_brush(k, p, v, l, a, b))
            sp.bind("<FocusOut>", lambda e, k=key, p=pct, v=var, l=label, a=lo, b=hi:
                    self._set_brush(k, p, v, l, a, b))
        ttk.Separator(self.holder, orient="vertical").pack(side="left", fill="y", padx=6)
        ttk.Button(self.holder, text="画笔预设…", width=10,
                   command=lambda: EDU.BrushDialog(self.studio)).pack(side="left", padx=2)
        ttk.Button(self.holder, text="复位", width=5,
                   command=self._reset_brush).pack(side="left", padx=2)

    def _set_brush(self, key, pct, var=None, label="", lo=0, hi=100):
        """把选项条上的数字写回画笔（真实影响笔迹，超范围自动夹住）。"""
        try:
            w = var if var is not None else self.focus_get()
            num = int(round(float(w.get())))
        except Exception:
            return
        num = max(int(lo), min(int(hi), num))
        try:
            w.set(num)                      # 回填夹住后的值，输入框不会留脏数字
        except Exception:
            pass
        val = num / 100.0 if pct else float(num)
        self.studio.brush_ov[key] = val
        self.studio.refresh_brush_label()
        self.studio.status(f"画笔{label or key} = {('%.0f%%' % (val * 100)) if pct else ('%.0fpx' % val)}")

    def _reset_brush(self):
        self.studio.brush_ov.clear()
        self.studio.refresh_brush_label()
        self.sync()
        self.studio.status("画笔参数已复位到预设值")

    def _select_row(self, cn):
        o = self._opts(cn)
        self._mode_icons(cn)
        ttk.Label(self.holder, text="羽化").pack(side="left", padx=(0, 2))
        fe = tk.IntVar(value=int(o.get("羽化", 0)))
        self._vars.append(fe)
        sp = ttk.Spinbox(self.holder, from_=0, to=250, textvariable=fe, width=5,
                         command=lambda: self._set(cn, "羽化", fe.get()))
        sp.pack(side="left", padx=(0, 10))
        sp.bind("<FocusOut>", lambda e: self._set(cn, "羽化", fe.get()))
        ttk.Label(self.holder, text="样式").pack(side="left", padx=(0, 2))
        st = tk.StringVar(value=o.get("样式", "正常"))
        self._vars.append(st)
        cb = ttk.Combobox(self.holder, textvariable=st, values=["正常", "固定比例", "固定大小"],
                          state="readonly", width=9)
        cb.pack(side="left", padx=(0, 10))
        cb.bind("<<ComboboxSelected>>", lambda e: self._set(cn, "样式", st.get()))
        self._check_row(cn, "消除锯齿", "消除锯齿", True)

    def _feather_row(self, cn):
        o = self._opts(cn)
        self._mode_icons(cn)
        ttk.Label(self.holder, text="羽化").pack(side="left", padx=(0, 2))
        fe = tk.IntVar(value=int(o.get("羽化", 0)))
        self._vars.append(fe)
        sp = ttk.Spinbox(self.holder, from_=0, to=250, textvariable=fe, width=5,
                         command=lambda: self._set(cn, "羽化", fe.get()))
        sp.pack(side="left", padx=(0, 10))
        self._check_row(cn, "消除锯齿", "消除锯齿", True)

    def _gradient_row(self, cn):
        """渐变工具：色块（点开渐变编辑器）+ 类型 + 模式 + 不透明度。"""
        o = self._opts(cn)
        grad = getattr(self.studio, "grad", None) or GRAD.presets()[0]
        img = ImageTk.PhotoImage(grad.strip(64, 18, checker=True))
        self._grad_img = img                     # 保住引用，不然色块会变空白
        btn = tk.Button(self.holder, image=img, relief="flat", bd=0,
                        bg="#FFFFFF", activebackground="#EDEBE9",
                        cursor="hand2", command=self._edit_gradient)
        btn.pack(side="left", padx=(0, 3))
        tk.Label(self.holder, text="渐变", fg="#605E5C").pack(side="left", padx=(0, 10))
        self._combo_row(cn, "类型", list(GRAD.TYPES), "类型")
        self._combo_row(cn, "模式",
                        ["正常", "溶解", "正片叠底", "滤色", "叠加", "柔光", "强光",
                         "颜色减淡", "颜色加深", "差值", "排除", "色相", "饱和度", "颜色", "明度"],
                        "模式")
        ttk.Label(self.holder, text="不透明度").pack(side="left", padx=(0, 2))
        op = tk.IntVar(value=int(o.get("不透明度", 100)))
        self._vars.append(op)
        sp = ttk.Spinbox(self.holder, from_=0, to=100, textvariable=op, width=5,
                         command=lambda: self._set(cn, "不透明度", op.get()))
        sp.pack(side="left", padx=(0, 8))
        sp.bind("<Return>", lambda e: self._set(cn, "不透明度", op.get()))
        sp.bind("<FocusOut>", lambda e: self._set(cn, "不透明度", op.get()))
        self._check_row(cn, "反向", "反向", False)
        self._check_row(cn, "仿色", "仿色", False)
        self._check_row(cn, "透明度", "透明度", True)
        ttk.Button(self.holder, text="渐变编辑器…", width=12,
                   command=self._edit_gradient).pack(side="left", padx=2)

    def _edit_gradient(self):
        cur = getattr(self.studio, "grad", None) or GRAD.presets()[0]
        res = GDUI.edit_gradient(self.studio, cur)
        if res is None:
            return
        self.studio.grad = res
        self.sync()
        self.studio.status(f"渐变：{res.name}")

    def _combo_row(self, cn, label, values, key):
        o = self._opts(cn)
        ttk.Label(self.holder, text=label).pack(side="left", padx=(0, 2))
        var = tk.StringVar(value=o.get(key, values[0]))
        self._vars.append(var)
        cb = ttk.Combobox(self.holder, textvariable=var, values=values, state="readonly", width=12)
        cb.pack(side="left", padx=(0, 10))
        cb.bind("<<ComboboxSelected>>", lambda e: self._set(cn, key, var.get()))

    def _check_row(self, cn, label, key, default):
        o = self._opts(cn)
        var = tk.BooleanVar(value=bool(o.get(key, default)))
        self._vars.append(var)
        ttk.Checkbutton(self.holder, text=label, variable=var,
                        command=lambda: self._set(cn, key, var.get())).pack(side="left", padx=(0, 10))

    def _spec_row(self, cn):
        """按 TOOLKIT_SPECS 建参数行：数字 / 下拉 / 勾选 / 按钮。"""
        try:
            import psdtoolkit as TK
        except Exception:
            TK = None
        o = self._opts(cn)
        if cn in ("魔棒工具", "快速选择工具", "对象选择工具"):
            self._mode_icons(cn)
        for spec in TOOLKIT_SPECS.get(cn, []):
            kind = spec[0]
            if kind == "spin":
                _, label, key, dflt, lo, hi = spec
                ttk.Label(self.holder, text=label).pack(side="left", padx=(0, 2))
                var = tk.IntVar(value=int(o.get(key, dflt) or dflt))
                self._vars.append(var)
                sp = ttk.Spinbox(self.holder, from_=lo, to=hi, textvariable=var, width=5,
                                 command=lambda c=cn, k=key, v=var, a=lo, b=hi:
                                 self._set(c, k, max(a, min(b, int(v.get())))))
                sp.pack(side="left", padx=(0, 8))
                sp.bind("<Return>", lambda e, c=cn, k=key, v=var, a=lo, b=hi:
                        self._set(c, k, max(a, min(b, int(v.get())))))
                sp.bind("<FocusOut>", lambda e, c=cn, k=key, v=var, a=lo, b=hi:
                        self._set(c, k, max(a, min(b, int(v.get())))))
            elif kind == "combo":
                _, label, key, dflt, values = spec
                ttk.Label(self.holder, text=label).pack(side="left", padx=(0, 2))
                var = tk.StringVar(value=str(o.get(key, dflt)))
                self._vars.append(var)
                cb = ttk.Combobox(self.holder, textvariable=var, values=values,
                                  state="readonly", width=9)
                cb.pack(side="left", padx=(0, 8))
                cb.bind("<<ComboboxSelected>>", lambda e, c=cn, k=key, v=var:
                        self._set(c, k, v.get()))
            elif kind == "check":
                _, label, key, dflt = spec
                var = tk.BooleanVar(value=bool(o.get(key, dflt)))
                self._vars.append(var)
                ttk.Checkbutton(self.holder, text=label, variable=var,
                                command=lambda c=cn, k=key, v=var: self._set(c, k, v.get())
                                ).pack(side="left", padx=(0, 8))
            elif kind == "btn":
                _, label, action, arg = spec
                ttk.Button(self.holder, text=label, width=10,
                           command=lambda a=action, g=arg: self._act(a, g)).pack(side="left", padx=2)

    def _act(self, action, arg=None):
        tab = self.studio.current()
        if tab is None:
            self.studio.status("没有打开的文档")
            return
        try:
            import psdtoolkit as TK
        except Exception:
            self.studio.status("内核模块没加载上")
            return
        if action == "pen":
            TK._pen_method(tab, arg)
        elif action == "slices":
            TK.export_slices(tab)
        elif action == "clear_slices":
            tab.slices = []
            TK.draw_annots(tab)
            self.studio.status("切片已清空")
        else:
            fn = getattr(TK, action, None)
            if fn is None:
                self.studio.status(f"没有这个动作：{action}")
                return
            fn(tab)

    def _set(self, cn, key, value):
        self._opts(cn)[key] = value
        self.studio.status(f"{cn}：{key} = {value}")
        if key == "显示变换控件":
            try:
                self.studio.set_transform_widget(bool(value), cn)
            except Exception:
                import traceback
                traceback.print_exc()

    # ---------------- 选区运算模式（新/加/减/交） ----------------
    SEL_MODES = ("新选区", "添加到选区", "从选区减去", "与选区交叉")
    HINTS = {"新选区": "新选区：替换原有选区",
             "添加到选区": "添加到选区：并进原有选区",
             "从选区减去": "从选区减去：从原有选区里挖掉",
             "与选区交叉": "与选区交叉：只保留重叠部分"}

    def _mode_icons(self, cn):
        cur = self._opts(cn).get("选区模式", "新选区")
        box = ttk.Frame(self.holder)
        box.pack(side="left", padx=(0, 10))
        icons = []
        for mode in self.SEL_MODES:
            cv = tk.Canvas(box, width=20, height=20, highlightthickness=0,
                           bg="#ececec", cursor="hand2")
            cv.pack(side="left", padx=1)
            cv.bind("<Button-1>", lambda e, m=mode: self._set_mode(cn, m))
            cv.bind("<Enter>", lambda e, m=mode: self.studio.status(self.HINTS[m]))
            icons.append((mode, cv))
        self._mode_widgets.append((cn, icons))
        self._paint_modes(cn)
        ttk.Separator(self.holder, orient="vertical").pack(side="left", fill="y", padx=6)

    def _set_mode(self, cn, mode):
        self._opts(cn)["选区模式"] = mode
        self._paint_modes(cn)
        self.studio.status(self.HINTS.get(mode, mode))

    def _paint_modes(self, cn):
        cur = self._opts(cn).get("选区模式", "新选区")
        for name, icons in self._mode_widgets:
            if name != cn:
                continue
            for mode, cv in icons:
                active = (mode == cur)
                cv.configure(bg="#cfe3f7" if active else "#ececec")
                cv.delete("all")
                ln = "#1a1a1a"
                if mode == "新选区":
                    cv.create_rectangle(3, 4, 16, 17, outline=ln, dash=(2, 2))
                elif mode == "添加到选区":
                    cv.create_rectangle(2, 6, 11, 17, outline=ln)
                    cv.create_rectangle(6, 2, 15, 13, outline=ln)
                elif mode == "从选区减去":
                    cv.create_rectangle(2, 3, 17, 18, outline=ln)
                    cv.create_rectangle(6, 7, 13, 14, fill="#ececec", outline="#777", dash=(2, 2))
                else:
                    cv.create_rectangle(2, 6, 11, 17, outline=ln)
                    cv.create_rectangle(6, 2, 15, 13, outline=ln)
                    cv.create_polygon(6, 6, 11, 6, 11, 13, 6, 13, fill="#9ec5ea", outline="")


# ---------------------------------------------------------------- 面板显隐

PANELS_REAL = ("工具", "选项", "图层")
PANELS_STUB = ("工具选项", "历史记录", "画笔", "画笔预设", "颜色", "色板",
               "信息", "导航器", "属性", "字符", "段落")


def toggle_panel(studio, name, on):
    # 先按真实注册的面板块处理（工具 / 图层 / 信息 / 路径 / 画笔预设…）
    docks = getattr(studio, "docks", None)
    if name not in ("选项", "工具选项") and docks is not None:
        for p in docks.panels.values():
            if name in (getattr(p, "full_title", None), p.key):
                p.hidden = not on
                docks.relayout()
                docks.save_layout()
                studio.status("面板「%s」%s" % (name, "显示" if on else "隐藏"))
                return
    if name == "工具":
        try:
            p = studio.docks.panels["tools"]
            p.hidden = not on
            studio.docks.relayout()
        except Exception:
            pass
    elif name == "选项":
        if on:
            studio.options.pack(side="top", fill="x", before=studio.work)
        else:
            studio.options.pack_forget()
    elif name == "图层":
        try:
            p = studio.docks.panels["layers"]
            p.hidden = not on
            studio.docks.relayout()
        except Exception:
            pass
    elif name == "工具选项":
        toggle_panel(studio, "选项", on)
        return
    else:
        studio.status(f"面板「{name}」还没做（占位）")
        return
    studio.status(f"面板「{name}」{'显示' if on else '隐藏'}")


def workspace(studio, name):
    """工作区：基本=全开；绘画=关选项栏；摄影=关工具；3D=只留画布。"""
    if name == "基本":
        for n in PANELS_REAL:
            toggle_panel(studio, n, True)
    elif name == "绘画":
        toggle_panel(studio, "工具", True)
        toggle_panel(studio, "图层", True)
        toggle_panel(studio, "选项", False)
    elif name == "摄影":
        toggle_panel(studio, "图层", True)
        toggle_panel(studio, "工具", False)
        toggle_panel(studio, "选项", False)
    elif name == "3D":
        for n in PANELS_REAL:
            toggle_panel(studio, n, False)
    studio.status(f"工作区已切到「{name}」")


# ---------------------------------------------------------------- 排列

def _float_wins(studio):
    return [w for w in studio.winfo_children()
            if isinstance(w, tk.Toplevel) and w.winfo_exists() and w.winfo_viewable()
            and w is not getattr(studio, "options_focus", None)]


def arrange(studio, mode):
    wins = _float_wins(studio)
    if not wins:
        studio.status("没有浮动窗口（对话框都关掉后就只剩主窗口）")
        return
    sw, sh = studio.winfo_screenwidth(), studio.winfo_screenheight()
    if mode == "层叠":
        for i, w in enumerate(wins):
            w.geometry(f"+{60 + i * 28}+{50 + i * 28}")
    elif mode == "水平平铺":
        h = max(120, (sh - 120) // max(1, len(wins)))
        for i, w in enumerate(wins):
            w.geometry(f"{sw}+{h}+0+{i * h}")
    elif mode == "垂直平铺":
        wdt = max(160, sw // max(1, len(wins)))
        for i, w in enumerate(wins):
            w.geometry(f"{wdt}+{sh}+{i * wdt}+0")
    elif mode == "浮动":
        for i, w in enumerate(wins):
            w.geometry(f"+{40 + i * 200}+{40}")
    studio.status(f"已{mode} {len(wins)} 个浮动窗口")


# ---------------------------------------------------------------- 预设管理器

class PresetsManager(tk.Toplevel):
    KINDS = {
        "画笔": ("brushes", "名称", "size"),
        "图案": ("patterns", "名称", "size"),
        "自定形状": ("shapes", "名称", "size"),
        "样式": ("styles", "名称", "size"),
        "渐变": ("gradients", "名称", "size"),
    }

    def __init__(self, studio):
        super().__init__(studio)
        self.title("预设管理器")
        self.studio = studio
        self.geometry("560x380")
        EDU.polish(self)
        f = ttk.Frame(self, padding=10)
        f.pack(fill="both", expand=True)

        top = ttk.Frame(f)
        top.pack(fill="x")
        ttk.Label(top, text="预设类型").pack(side="left")
        self.kind = ttk.Combobox(top, values=list(self.KINDS), state="readonly", width=12)
        self.kind.set("画笔")
        self.kind.pack(side="left", padx=6)
        self.kind.bind("<<ComboboxSelected>>", lambda e: self._reload())
        self.cnt = ttk.Label(top, text="", foreground="#555")
        self.cnt.pack(side="right")

        mid = ttk.Frame(f)
        mid.pack(fill="both", expand=True, pady=8)
        self.lst = tk.Listbox(mid, activestyle="none", exportselection=False)
        sb = ttk.Scrollbar(mid, orient="vertical", command=self.lst.yview)
        self.lst.configure(yscrollcommand=sb.set)
        self.lst.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")

        btns = ttk.Frame(f)
        btns.pack(fill="x")
        ttk.Button(btns, text="载入…", command=self._load).pack(side="left", padx=2)
        ttk.Button(btns, text="重命名", command=self._rename).pack(side="left", padx=2)
        ttk.Button(btns, text="删除", command=self._delete).pack(side="left", padx=2)
        ttk.Button(btns, text="关闭", command=self.destroy).pack(side="right", padx=2)
        self._reload()

    def _items(self):
        attr = self.KINDS[self.kind.get()][0]
        return getattr(self.studio, attr, [])

    def _reload(self):
        self.lst.delete(0, "end")
        items = self._items()
        key = self.KINDS[self.kind.get()][1]
        for i, it in enumerate(items):
            name = it.get(key) or it.get("name") or f"#{i + 1}"
            size = it.get("size")
            extra = f"　{int(float(size))}px" if size not in (None, "") else ""
            self.lst.insert("end", f"{i + 1}. {name}{extra}")
        self.cnt.configure(text=f"共 {len(items)} 个")

    def _sel(self):
        s = self.lst.curselection()
        return s[0] if s else None

    def _load(self):
        kind = self.kind.get()
        if kind == "画笔":
            EDU.BrushDialog(self.studio)
        elif kind == "图案":
            EDU.PatternDialog(self.studio, stamp=False)
        else:
            messagebox.showinfo("预设管理器", f"「{kind}」的载入还没接（当前只支持画笔与图案）", parent=self)
            return
        self.after(700, self._reload)

    def _rename(self):
        i = self._sel()
        if i is None:
            return
        items = self._items()
        old = items[i].get("name", "")
        new = simpledialog.askstring("重命名", "新名称：", initialvalue=old, parent=self)
        if new:
            items[i]["name"] = new
            self._reload()

    def _delete(self):
        i = self._sel()
        if i is None:
            return
        items = self._items()
        if self.kind.get() == "画笔" and len(items) <= 1:
            messagebox.showwarning("预设管理器", "至少要留一支画笔", parent=self)
            return
        del items[i]
        if self.kind.get() == "画笔":
            self.studio.brush_index = min(self.studio.brush_index, max(0, len(items) - 1))
            try:
                import abrread as AR
                AR.save_presets(self.studio.brushes,
                                os.path.expanduser("~/.psdstudio_brushes.npz"))
            except Exception:
                pass
            self.studio.refresh_brush_label()
        self._reload()


# ---------------- 选项卡主题（窗口 ▸ 选项卡主题） ----------------
# 只改 ttk.Notebook 的观感，不动功能；切换即时生效，状态栏回显。
TAB_THEMES = {
    "Windows File Explorer": {
        # ttk Notebook 用（图层样式等对话框里的小标签页沿用）
        "note_bg": "#F3F3F3", "tab_bg": "#E4E4E4", "tab_fg": "#1B1B1B",
        "sel_bg": "#FFFFFF", "sel_fg": "#000000",
        "font": ("Segoe UI", 9, "normal"),
        "padding": (14, 5, 14, 5), "sel_padding": (14, 6, 14, 4),
        "border": 1, "tabmargins": (2, 3, 2, 0),
        # 自绘标签条用（DocTabs）：方角、浅灰未选中、白底选中、底部分隔线，无指示线
        "font_family": "Segoe UI", "font_size": 9, "sel_bold": False,
        "header_h": 30, "start_x": 2, "gap": 2, "padx": 12,
        "bar_bg": "#F3F3F3", "hover_bg": "#E5F3FF",
        "accent": None, "indicator_h": 0, "divider": "#CFCFCF",
        "file_tab": {"bg": "#F3F3F3", "fg": "#1B1B1B", "bold": False,
                     "divider": "#C9C9C9"}, "file_tab_w": 62,
        # —— 功能区（Ribbon）皮肤：照 Win10 文件资源管理器，不是 Office 那套 ——
        # 选项卡条浅灰、选中项是一块浅灰底；「文件」是深蓝实心块 + 白字；
        # 命令区纯白、组之间细竖线、每组底部居中一行灰色小字组名。
        "rib_frame": "#F0F0F0", "rib_strip": "#F0F0F0", "rib_bar": "#FFFFFF",
        "rib_tab_fg": "#3F3F3F", "rib_tab_hover": "#E4F0FA",
        "rib_sel_bg": "#FFFFFF", "rib_sel_fg": "#000000", "rib_small_icons": True,
        "rib_hline": "#D6D6D6", "rib_indicator": None,
        "rib_hover": "#DDEBF7", "rib_ink": "#1F1F1F",
        "rib_sep": "#D6D6D6", "rib_file": {"bg": "#0E5FA8", "fg": "#FFFFFF"},
        "rib_file_w": 58, "rib_group_label": True, "rib_group_ink": "#6D6D6D",
        "hint": "资源管理器风格：深蓝「文件」块 + 白底命令区 + 组名在组底",
    },
    "Microsoft Office Operation Panel": {
        "note_bg": "#FBFBFB", "tab_bg": "#EFEFEF", "tab_fg": "#605E5C",
        "sel_bg": "#FFFFFF", "sel_fg": "#1F1F1F",
        "font": ("Segoe UI", 10, "bold"),
        "padding": (18, 8, 18, 8), "sel_padding": (18, 9, 18, 7),
        "border": 0, "tabmargins": (6, 6, 6, 0),
        # 照 Word 2021 / PowerPoint 2021 的 ribbon：白底、纯文字、无边框，
        # 未选中深灰、选中深黑半粗，底部一条 3px 主题色指示线
        "font_family": "Segoe UI", "font_size": 10, "sel_bold": True,
        "header_h": 34, "start_x": 6, "gap": 5, "padx": 15,
        "bar_bg": "#FFFFFF", "hover_bg": "#F3F2F1",
        "accent": "#2B579A", "indicator_h": 3, "divider": None, "max_w": 260,
        # Word 的「文件」是主题色实心块 + 白字，点了铺满整窗（Backstage）
        "file_tab": {"bg": "#2B579A", "fg": "#FFFFFF", "bold": True},
        "file_tab_w": 74,
        # Office 那套：白底命令区、组之间只用留白 + 细线，不写组名（贴参考图里的编辑页）
        "rib_frame": "#FFFFFF", "rib_strip": "#FFFFFF", "rib_bar": "#FFFFFF",
        "rib_tab_fg": "#605E5C", "rib_tab_hover": "#F3F2F1",
        "rib_sel_bg": "#FFFFFF", "rib_sel_fg": "#1F1F1F",
        "rib_hline": "#EDEBE9", "rib_indicator": "#2B579A",
        "rib_hover": "#E1DFDD", "rib_ink": "#1F1F1F",
        "rib_sep": "#E1DFDD", "rib_file": {"bg": "#2B579A", "fg": "#FFFFFF"},
        "rib_file_w": 74, "rib_group_label": False, "rib_group_ink": "#8A8886", "rib_small_icons": False,
        "hint": "Office 功能区风格：白底纯文字标签 + 选中项底部主题色指示线",
    },
}
DEFAULT_TAB_THEME = "Windows File Explorer"


def tab_theme_of(studio):
    return getattr(studio, "tab_theme", DEFAULT_TAB_THEME)


def apply_tab_theme(studio, name=None, note=True):
    """切换选项卡外观主题（Windows File Explorer / Microsoft Office Operation Panel）。"""
    name = name or tab_theme_of(studio)
    cfg = TAB_THEMES.get(name) or TAB_THEMES[DEFAULT_TAB_THEME]
    studio.tab_theme = name if name in TAB_THEMES else DEFAULT_TAB_THEME
    try:
        st = ttk.Style(studio)
        st.configure("TNotebook",
                     background=cfg["note_bg"], borderwidth=0,
                     tabmargins=cfg["tabmargins"])
        st.configure("TNotebook.Tab",
                     background=cfg["tab_bg"], foreground=cfg["tab_fg"],
                     font=cfg["font"], padding=cfg["padding"],
                     borderwidth=cfg["border"], relief="flat")
        st.map("TNotebook.Tab",
               background=[("selected", cfg["sel_bg"])],
               foreground=[("selected", cfg["sel_fg"])],
               padding=[("selected", cfg["sel_padding"])],
               expand=[("selected", (0, 0, 0, 0))])
    except Exception as e:
        if note:
            try:
                studio.status(f"主题应用失败：{type(e).__name__} {e}")
            except Exception:
                pass
        return
    try:
        nb = getattr(studio, "nb", None)
        if nb is not None:
            if isinstance(nb, DocTabs):
                nb.set_theme(cfg)
            nb.update_idletasks()
            nb.pack_configure(pady=0)
    except Exception:
        pass
    try:                       # 功能区皮肤跟着一起换（这是两个主题真正的差别所在）
        rb = getattr(studio, "ribbon", None)
        if rb is not None:
            rb.set_theme(cfg)
    except Exception:
        pass
    try:                       # “窗口 ▸ 选项卡主题”的单选勾要跟着换
        v = getattr(studio, "_tab_theme_var", None)
        if v is not None:
            v.set(studio.tab_theme)
    except Exception:
        pass
    try:                       # 主题换完再把「界面亮度」叠加回去，避免只变一半、看起来反色
        fn = getattr(studio, "_apply_brightness", None)
        if callable(fn):
            fn()
    except Exception:
        pass
    try:                       # 记住选择：写进 settings.json
        import psdconfig as _CFG
        _CFG.sync_theme(studio, studio.tab_theme)
    except Exception:
        pass
    if note:
        try:
            studio.status(f"选项卡主题：{name} —— {cfg['hint']}")
        except Exception:
            pass


def _menu_release_grab(menu):
    """菜单真正收起（Unmap）之后才释放 grab。"""
    try:
        if menu.grab_current() is not None:
            menu.grab_release()
    except Exception:
        pass


def pop_menu_at(menu, x, y, delay=40):
    """延后一拍弹出，并把菜单往下让开鼠标。

    X11 上 tk_popup 弹出的瞬间，指针若正好落在第一项里，抬手的残余事件会被菜单
    当成“选中”而直接 invoke —— 表现就是“我只点开了菜单，它自己把第一项点了”。
    这里延迟 40ms 再弹，并下移 6px，保证指针一开始不在任何项上。

    注意：**不要在 tk_popup 之后立刻 grab_release**。Tk 的菜单靠 grab 才能把
    “点窗口空白处”识别成 unpost；提前释放 grab，菜单就会挂在屏幕上点哪都不消失，
    底下被它遮住的区域也等不到 Expose —— 看着就是一片白块。改为 <Unmap> 时释放。"""
    def _post():
        try:
            menu.tk_popup(int(x), int(y) + 6)
        except Exception:
            pass
    try:
        if not getattr(menu, "_psd_unmap_hook", False):
            menu._psd_unmap_hook = True
            menu.bind("<Unmap>", lambda e: _menu_release_grab(menu), add="+")
    except Exception:
        pass
    try:
        menu.after(delay, _post)
    except Exception:
        _post()


def _invoke_by_label(menu, idx, label):
    """按文字复查一次再执行：菜单被动态改过（最近打开、上下文菜单）时下标会错位，
    照旧 index 直接 invoke 就会“点这个执行了那个”。"""
    try:
        if menu.entrycget(idx, "label") == label:
            menu.invoke(idx)
            return
    except Exception:
        pass
    try:
        end = menu.index("end")
    except Exception:
        return
    for i in range(end + 1):
        try:
            if menu.type(i) != "separator" and menu.entrycget(i, "label") == label:
                menu.invoke(i)
                return
        except Exception:
            continue


def build_tab_theme_menu(studio, parent):
    """窗口 ▸ 选项卡主题：两个单选，第一个默认。"""
    men = tk.Menu(parent, tearoff=0)
    var = tk.StringVar(value=tab_theme_of(studio))
    studio._tab_theme_var = var            # 保活，避免 Tk 变量被回收
    for name in TAB_THEMES:
        men.add_radiobutton(label=name, variable=var, value=name,
                            command=lambda n=name: apply_tab_theme(studio, n))
    return men, var


# ---------------- 自绘文档标签条（DocTabs） ----------------
# ttk 的 TNotebook.Tab 画不出 Office 那条「选中项底部主题色指示线」，
# 所以文档区改用一个自绘标签条：Canvas 画标签，页面本体照旧是 DocumentTab。
# 对外保持 ttk.Notebook 的最小接口：add / select / tab / forget / tabs / bind。
from tkinter import font as _tkfont


class DocTabs(ttk.Frame):
    def __init__(self, master, theme=None):
        super().__init__(master)
        self._pages = []
        self._texts = {}
        self._cur = None
        self._hover = None
        self._hit = {}
        self._changed_cb = []
        self._fonts = {}
        self._cfg = TAB_THEMES.get(theme or DEFAULT_TAB_THEME,
                                   TAB_THEMES[DEFAULT_TAB_THEME])
        self.header = tk.Canvas(self, height=self._cfg["header_h"], bd=0,
                                highlightthickness=0, bg=self._cfg["bar_bg"])
        self.header.pack(side="top", fill="x")
        self.header.bind("<Button-1>", self._on_click)
        self.header.bind("<Motion>", self._on_motion)
        self.header.bind("<Leave>", self._on_leave)
        self.header.bind("<Configure>", lambda e: self._redraw())

    # -- 主题
    def set_theme(self, cfg):
        self._cfg = cfg
        self._fonts = {}
        self.header.configure(height=cfg["header_h"], bg=cfg["bar_bg"])
        self._redraw()

    def _fit(self, text, font, maxw):
        """标签文字超宽就中间截断成「abr_demo.psd」那样的省略号。"""
        if font.measure(text) <= maxw:
            return text
        while text and font.measure(text + "…") > maxw:
            text = text[:-1]
        return (text + "…") if text else "…"

    def _font(self, bold):
        if bold not in self._fonts:
            self._fonts[bold] = _tkfont.Font(
                family=self._cfg.get("font_family", "Segoe UI"),
                size=self._cfg.get("font_size", 9),
                weight="bold" if bold else "normal")
        return self._fonts[bold]

    # -- Notebook 兼容接口
    def add(self, widget, text=""):
        self._pages.append(widget)
        self._texts[widget] = text or str(widget)
        if self._cur is None:
            self._set_current(widget, notify=True)
        else:
            self._redraw()
        return widget

    def tab(self, widget, text=None):
        if widget in self._texts and text is not None:
            self._texts[widget] = text
            self._redraw()

    def forget(self, widget):
        if widget in self._pages:
            self._pages.remove(widget)
            self._texts.pop(widget, None)
            widget.pack_forget()
            if self._cur is widget:
                self._cur = self._pages[0] if self._pages else None
                if self._cur is not None:
                    self._cur.pack(fill="both", expand=True)
                self._notify()
            self._redraw()

    def tabs(self):
        return tuple(str(p) for p in self._pages)

    def index(self, widget):
        for i, p in enumerate(self._pages):
            if p is widget or str(p) == str(widget):
                return i
        return -1

    def select(self, widget=None):
        if widget is None:
            return str(self._cur) if self._cur is not None else ""
        w = widget
        if isinstance(w, str):
            try:
                w = self.nametowidget(w)
            except Exception:
                return str(self._cur) if self._cur is not None else ""
        if w in self._pages and w is not self._cur:
            self._set_current(w, notify=True)
        return str(self._cur) if self._cur is not None else ""

    def _set_current(self, widget, notify=True):
        for p in self._pages:
            if p is widget:
                p.pack(fill="both", expand=True)
            else:
                p.pack_forget()
        self._cur = widget
        if notify:
            self._notify()
        self._redraw()

    def bind(self, seq=None, func=None, add=None):
        if seq == "<<NotebookTabChanged>>":
            if func:
                self._changed_cb.append(func)
            return ""
        return super().bind(seq, func, add)

    def _notify(self):
        for cb in list(self._changed_cb):
            try:
                cb(None)
            except Exception:
                pass

    # -- 交互
    def _on_click(self, e):
        fh = getattr(self, "_file_hit", None)
        if fh and fh[0] <= e.x <= fh[1]:
            try:
                self.master.toggle_backstage()
            except Exception:
                pass
            return
        hit = None
        for p, (x0, x1) in self._hit.items():
            if x0 <= e.x <= x1:
                hit = p
                break
        if hit is not None and hit is not self._cur:
            self._set_current(hit)

    def _on_motion(self, e):
        h = None
        for p, (x0, x1) in self._hit.items():
            if x0 <= e.x <= x1:
                h = p
                break
        if h is not self._hover:
            self._hover = h
            self.config(cursor="hand2" if h is not None else "")
            self._redraw()

    def _on_leave(self, e):
        if self._hover is not None:
            self._hover = None
            self.config(cursor="")
            self._redraw()

    # -- 绘制
    def _redraw(self):
        c = self.header
        cfg = self._cfg
        c.delete("all")
        H = cfg["header_h"]
        c.configure(bg=cfg["bar_bg"], height=H)
        W = max(c.winfo_width(), 1)
        div = cfg.get("divider")
        if div:                                   # 资源管理器：整条底部分隔线
            c.create_line(0, H - 1, W, H - 1, fill=div)
        self._hit = {}
        self._file_hit = None
        acc_h = cfg.get("indicator_h", 0)
        x = cfg.get("start_x", 4)
        ft = cfg.get("file_tab")
        if ft:                                    # 最左侧「文件」块
            f = self._font(bool(ft.get("bold")))
            fw = max(f.measure("文件") + cfg.get("padx", 14) * 2,
                     cfg.get("file_tab_w", 0))
            c.create_rectangle(0, 0, fw, H, fill=ft["bg"], outline="")
            c.create_text(fw / 2, (H - acc_h) // 2, text="文件", font=f,
                          fill=ft["fg"])
            if ft.get("divider"):
                c.create_line(fw, 0, fw, H, fill=ft["divider"])
            self._file_hit = (0, fw)
            x = fw + cfg.get("gap", 0)
        for p in self._pages:
            text = self._texts.get(p, "文档")
            sel = p is self._cur
            f = self._font(bool(cfg.get("sel_bold")) and sel)
            text = self._fit(text, f, cfg.get("max_w", 260))
            w = f.measure(text) + cfg.get("padx", 14) * 2
            if sel:                               # 选中项白底，盖住分隔线
                c.create_rectangle(x, 0, x + w, H, fill=cfg["sel_bg"],
                                   outline="")
            elif p is self._hover:
                c.create_rectangle(x, 0, x + w, H - 1,
                                   fill=cfg.get("hover_bg", cfg["tab_bg"]),
                                   outline="")
            ty = (H - acc_h) // 2
            c.create_text(x + w / 2, ty, text=text, font=f,
                          fill=cfg["sel_fg"] if sel else cfg["tab_fg"])
            if sel and acc_h:                     # Office：选中项底部指示线
                c.create_rectangle(x, H - acc_h, x + w, H,
                                   fill=cfg.get("accent") or "#2B579A",
                                   outline="")
            self._hit[p] = (x, x + w)
            x += w + cfg.get("gap", 0)


# ---------------- 文件 Backstage（Word 式整窗「文件」页） ----------------
# 原版 Word / PowerPoint 点「文件」不是弹菜单，而是在当前窗口内换成一张整页：
# 左侧竖排命令（新建/打开/保存/另存为/打印/关闭…），右侧是选中项的详情，
# 右上角一个 ← 返回。这里照此实现，动作仍走 studio 已有的方法。
class Backstage(tk.Frame):
    LEFT_W = 224
    ACCENT = "#2B579A"
    IDLE_BG = "#F3F3F3"
    HOVER_BG = "#EAEAEA"
    SEL_BG = "#FFFFFF"

    ITEMS = ("新建", "打开", "关闭当前选项卡", "关闭全部", "保存", "全部保存",
             "另存为", "导入", "导出", "打印")

    def __init__(self, studio):
        super().__init__(studio, bg="#FFFFFF")
        self.studio = studio
        self.item = None
        self._rows = {}
        self._dark = False
        self._build()
        self.bind("<Escape>", lambda e: self.close())

    def set_dark(self, dark):
        """文件面板（Backstage）跟着界面亮度换肤：左侧列表、右侧页头与详情页一起翻。"""
        self._dark = bool(dark)
        if dark:
            self.IDLE_BG, self.HOVER_BG, self.SEL_BG = "#2B2B2B", "#3A3A3A", "#1F1F1F"
            self.ACCENT = "#4CC2FF"
        else:
            self.IDLE_BG = type(self).IDLE_BG
            self.HOVER_BG = type(self).HOVER_BG
            self.SEL_BG = type(self).SEL_BG
            self.ACCENT = type(self).ACCENT
        try:
            self.configure(bg="#252526" if dark else "#FFFFFF")
            self.left.configure(bg=self.IDLE_BG)
            self.right.configure(bg="#252526" if dark else "#FFFFFF")
            for key, (row, bar, lb) in self._rows.items():
                self._paint(row, bar, lb, False)
            self.title_lb.configure(fg="#E8E8E8" if dark else "#1F1F1F")
            self.body.configure(bg="#252526" if dark else "#FFFFFF")
        except Exception:
            pass
        try:
            self.studio._flip_surfaces(dark)
        except Exception:
            pass
        if self.item:                 # 详情页按新皮肤重建
            self._select(self.item)

    # -- 布局
    def _build(self):
        left = tk.Frame(self, bg=self.IDLE_BG, width=self.LEFT_W)
        left.pack(side="left", fill="y", anchor="nw")
        left.pack_propagate(False)
        self.left = left
        tk.Label(left, text="文件", bg=self.IDLE_BG, fg=self.ACCENT, anchor="w",
                 font=("Segoe UI", 22, "bold")).pack(fill="x", padx=16, pady=(16, 10))
        for key in self.ITEMS:
            row = tk.Frame(left, bg=self.IDLE_BG)
            row.pack(fill="x")
            bar = tk.Frame(row, width=5, bg=self.IDLE_BG)
            bar.pack(side="left", fill="y")
            lb = tk.Label(row, text=key, bg=self.IDLE_BG, fg="#323130", anchor="w",
                          font=("Segoe UI", 12), padx=14, pady=11, cursor="hand2")
            lb.pack(side="left", fill="x", expand=True)
            for w in (row, bar, lb):
                w.bind("<Button-1>", lambda e, k=key: self._select(k))
            lb.bind("<Enter>", lambda e, k=key: self._hover(k, True))
            lb.bind("<Leave>", lambda e, k=key: self._hover(k, False))
            self._rows[key] = (row, bar, lb)
        # 左下角「退出」
        qrow = tk.Frame(left, bg=self.IDLE_BG)
        qrow.pack(side="bottom", fill="x", pady=(0, 6))
        qbar = tk.Frame(qrow, width=5, bg=self.IDLE_BG)
        qbar.pack(side="left", fill="y")
        qlb = tk.Label(qrow, text="退出", bg=self.IDLE_BG, fg="#323130", anchor="w",
                       font=("Segoe UI", 12), padx=14, pady=11, cursor="hand2")
        qlb.pack(side="left", fill="x", expand=True)
        for w in (qrow, qbar, qlb):
            w.bind("<Button-1>", lambda e: self.studio.quit_app())
        qlb.bind("<Enter>", lambda e: self._paint(qrow, qbar, qlb, True))
        qlb.bind("<Leave>", lambda e: self._paint(qrow, qbar, qlb, False))

        # 右侧：返回 + 标题 + 详情
        right = tk.Frame(self, bg="#FFFFFF")
        right.pack(side="left", fill="both", expand=True)
        self.right = right
        top = tk.Frame(right, bg="#FFFFFF")
        top.pack(fill="x")
        back = tk.Label(top, text="←  返回", bg="#FFFFFF", fg=self.ACCENT,
                        font=("Segoe UI", 12), cursor="hand2", padx=12, pady=8)
        back.pack(side="right", padx=(0, 16), pady=(12, 0))
        back.bind("<Button-1>", lambda e: self.close())
        self.title_lb = tk.Label(top, text="", bg="#FFFFFF", fg="#1F1F1F", anchor="w",
                                 font=("Segoe UI", 26, "bold"))
        self.title_lb.pack(side="left", padx=24, pady=(12, 0))
        tk.Frame(right, bg="#E1DFDD", height=1).pack(fill="x", padx=24, pady=(6, 0))
        self.body = tk.Frame(right, bg="#FFFFFF")
        self.body.pack(fill="both", expand=True, padx=24, pady=(8, 16))

    def _paint(self, row, bar, lb, hot):
        sel = lb.cget("text") == self.item
        bg = self.SEL_BG if sel else (self.HOVER_BG if hot else self.IDLE_BG)
        row.configure(bg=bg)
        lb.configure(bg=bg)
        bar.configure(bg=self.ACCENT if sel else bg)

    def _hover(self, key, hot):
        row, bar, lb = self._rows[key]
        self._paint(row, bar, lb, hot)

    # -- 开关
    def open(self, item="新建"):
        try:
            self.place(x=0, y=0, relwidth=1, relheight=1)
            self.lift()
        except Exception:
            return
        try:                                  # 原版里 Backstage 上方那条选项卡整条收掉
            self.studio.config(menu="")
            self.studio.set_ribbon(False)
        except Exception:
            pass
        self._select(item)
        self.focus_set()

    def close(self):
        try:
            self.place_forget()
        except Exception:
            pass
        try:                                   # 原版 Word 返回后功能区还在，菜单栏不回来
            self.studio.config(menu="")
            self.studio.set_ribbon(True)
        except Exception:
            pass
        for tab in getattr(self.studio, "docs", []):
            try:
                tab.focus_set()
            except Exception:
                break

    def toggle(self):
        if self.winfo_ismapped():
            self.close()
        else:
            self.open(self.item or "新建")

    # -- 选中项与右侧详情
    def _select(self, key):
        self.item = key
        for k, (row, bar, lb) in self._rows.items():
            self._paint(row, bar, lb, False)
        self.title_lb.configure(text=key)
        for w in self.body.winfo_children():
            w.destroy()
        builder = {
            "新建": self._p_new, "打开": self._p_open,
            "关闭当前选项卡": self._p_close_current, "关闭全部": self._p_close_all,
            "保存": self._p_save, "全部保存": self._p_save_all,
            "另存为": self._p_save_as, "导入": self._p_import,
            "导出": self._p_export, "打印": self._p_print,
        }.get(key)
        if builder:
            try:
                builder()
            except Exception as e:
                tk.Label(self.body, text=f"{type(e).__name__}: {e}", bg="#FFFFFF",
                         fg="#A4262C", font=("Segoe UI", 11), anchor="w").pack(anchor="w")
        if getattr(self, "_dark", False):        # 新建出来的详情控件也要翻深
            try:
                self.studio._flip_surfaces(True)
                self.body.configure(bg="#252526")     # 详情区跟右侧底板同色，别留一块浅卡
                for w in self.body.winfo_children():  # 说明文字别衬成浅色小卡
                    try:
                        if w.winfo_class() == "Label":
                            w.configure(bg="#252526", fg="#E8E8E8")
                    except Exception:
                        pass
            except Exception:
                pass

    def _desc(self, text):
        tk.Label(self.body, text=text, bg="#FFFFFF", fg="#605E5C", justify="left",
                 wraplength=900, anchor="w", font=("Segoe UI", 12)).pack(anchor="w", pady=(4, 14))

    def _button(self, text, fn):
        b = tk.Button(self.body, text=text, command=fn, bg=self.ACCENT, fg="#FFFFFF",
                      activebackground="#1F4E8C", activeforeground="#FFFFFF",
                      relief="flat", padx=22, pady=9, cursor="hand2",
                      font=("Segoe UI", 12))
        b.pack(anchor="w", pady=(4, 0))
        return b

    # -- 各面板
    def _p_new(self):
        self._desc("在当前窗口内新建一个空白文档：可选画布尺寸、颜色模式与背景。\n"
                   "尺寸上限按 PS 的习惯给到 30000px，模式沿用 8bit RGB / 灰度。")
        self._button("新建文档…", lambda: (self.close(), self.studio.new_document()))

    def _p_open(self):
        self._desc("打开已有的 .psd / .psb。已经开着的同一路径会直接切到那个选项卡，不会重复加载。")
        docs = [t for t in getattr(self.studio, "docs", []) if getattr(t, "path", None)]
        if docs:
            tk.Label(self.body, text="当前已打开", bg="#FFFFFF", fg="#1F1F1F", anchor="w",
                     font=("Segoe UI", 11, "bold")).pack(anchor="w", pady=(4, 4))
            for t in docs:
                lb = tk.Label(self.body, text="· " + os.path.basename(t.path), bg="#FFFFFF",
                              fg=self.ACCENT, anchor="w", cursor="hand2",
                              font=("Segoe UI", 11))
                lb.pack(anchor="w")
                lb.bind("<Button-1>", lambda e, tt=t: (self.close(), self.studio.nb.select(tt)))
        self._button("浏览文件…", lambda: (self.close(), self.studio.open_document()))

    def _p_close_current(self):
        self._desc("关闭当前选项卡。有未保存的改动时会先问要不要保存。")
        self._button("关闭当前选项卡",
                     lambda: (self.studio.close_current(), self.close()))

    def _p_close_all(self):
        self._desc("依次关闭所有选项卡；任何一个有未保存改动都会先问。")
        self._button("关闭全部", lambda: (self.studio.close_all(), self.close()))

    def _p_save(self):
        self._desc("保存当前文档回原 .psd。没有路径的会转「另存为」。")
        self._button("保存", lambda: (self.studio.save_current(), self.close()))

    def _p_save_all(self):
        self._desc("把所有有改动或没路径的文档挨个保存一遍。")
        self._button("全部保存", lambda: (self.studio.save_all(), self.close()))

    def _p_save_as(self):
        self._desc("另存为一个新文件，原文件保持不动。")
        self._button("另存为…",
                     lambda: (self.studio.save_current(as_new=True), self.close()))

    def _p_import(self):
        self._desc("把外部图片导入当前文档，作为新图层落在画布上。")
        self._button("导入…", lambda: (self.studio.import_current(), self.close()))

    def _p_export(self):
        self._desc("把当前合成图导出为 PNG / JPEG。")
        self._button("导出…", lambda: (self.studio.export_current(), self.close()))

    def _p_print(self):
        self._desc("先把合成图渲染成 PDF，再交给系统打印通道（lp / termux-open）。")
        self._button("打印…", lambda: (self.studio.print_current(), self.close()))


# ---------------- Word 式功能区（RibbonBar） ----------------
# 上一条是选项卡（编辑 / 图像 / 图层 / 选择 / 视图 / 滤镜 / 工具 / 窗口），
# 下一条是该选项卡的命令区：按原菜单的分隔线分组成若干竖列，组间一条细分隔线，
# 菜单栏不再常显 —— 「文件」不在这儿，它是文档标签条最左边那块（点开进 Backstage）。
class RibbonBar(tk.Frame):
    BG = "#F3F2F1"
    BAR_BG = "#FFFFFF"
    ACCENT = "#2B579A"
    SEP = "#E1DFDD"
    ROW_H = 3          # 每列最多叠几个按钮（再多的往右开新列）
    SKIP = ("文件",)

    def __init__(self, studio, menubar):
        super().__init__(studio, bg=self.BG)
        self.studio = studio
        self._menus = {}
        self._names = []
        self.cur = None
        self._hit = {}
        self._hover = None
        self.ctx = None                 # 上下文选项卡（选中对象才出现，如「图形工具 ▸ 文本/格式」）
        self.ctx_cur = None
        self._ctx_spec = {}
        self._ctx_hit = {}
        # 皮肤默认值（apply_tab_theme 会覆盖）：先按 Office 那套初始化，避免闪
        self.HOVER_BG = "#E1DFDD"
        self.TAB_FG = "#605E5C"
        self.SEL_BG = "#FFFFFF"
        self.SEL_FG = "#1F1F1F"
        self.HLINE = "#EDEBE9"
        self.INDICATOR = "#2B579A"
        self.FILE_TAB = {"bg": "#2B579A", "fg": "#FFFFFF"}
        self.FILE_W = 74
        self.GROUP_LABEL = False
        self.SMALL_ICONS = False
        self.GROUP_INK = "#8A8886"
        # 选项卡条溢出：窗口窄到放不下全部选项卡时，右侧出两个箭头，整条往左右滚
        self.SCROLL_W = 20                 # 每个箭头按钮的宽度
        self._scroll = 0                   # 横向滚动偏移（逻辑坐标）
        self._max_scroll = 0
        self._view = (0, 0)                # 可视滚动区 [左界, 右界]
        self._scroll_hit = {}              # {"<": (x0,x1), ">": (x0,x1)}
        self._scroll_dis = {"<": True, ">": True}
        self._follow = None                # 重画时要把谁滚进视野（切页/上下文出现）
        self.strip = tk.Canvas(self, height=32, bg=self.BAR_BG, highlightthickness=0)
        self.strip.pack(fill="x")
        # 命令区放在 Canvas 里：宽度不够时整块横向滚，右侧出 ‹ › 两个箭头（Office 同款）
        self.panel_holder = tk.Canvas(self, bg=self.BG, bd=0, highlightthickness=0, height=92)
        self.panel_holder.pack(fill="x")
        self.panel = tk.Frame(self.panel_holder, bg=self.BG)
        self.panel.pack_propagate(False)   # 高度自己定：不同页行数不同，让 panel 高度别跟着塌
        self._panel_win = self.panel_holder.create_window(0, 0, anchor="nw",
                                                          window=self.panel, height=92)
        self._max_w = 0                    # 所有页里最宽的那个
        self._cmd_btns = {}
        self.panel_holder.bind("<Configure>", lambda e: self._sync_cmd_scroll())
        self.panel_holder.bind("<Button-4>", lambda e: self._cmd_wheel(-2))
        self.panel_holder.bind("<Button-5>", lambda e: self._cmd_wheel(2))
        self.panel_holder.bind("<MouseWheel>",
                               lambda e: self._cmd_wheel(-2 if e.delta > 0 else 2))
        self._max_h = 0                    # 所有页里最高的那个高度，切页时保持不变
        self._page_cache = {}          # 每页命令区只建一次，切页只切显隐（消除切换闪屏）
        self._ctx_cache = {}
        self._cur_page = None
        tk.Frame(self, bg=self.SEP, height=1).pack(fill="x")
        self.strip.bind("<Button-1>", self._on_click)
        self.strip.bind("<Motion>", self._on_motion)
        self.strip.bind("<Leave>", lambda e: self._set_hover(None))
        self.strip.bind("<Configure>", lambda e: self._draw())
        self.strip.bind("<Button-4>", lambda e: self._wheel(-1))      # 滚轮横向滚
        self.strip.bind("<Button-5>", lambda e: self._wheel(1))
        self.strip.bind("<MouseWheel>", lambda e: self._wheel(-1 if e.delta > 0 else 1))
        self._collect(menubar)
        if self._names:
            self.show(self._names[0])

    def set_theme(self, cfg):
        """按「窗口 ▸ 选项卡主题」的配置换整块功能区皮肤（资源管理器 / Office 两套）。"""
        if not cfg:
            return
        try:
            self.BG = cfg.get("rib_frame", self.BG)
            self.BAR_BG = cfg.get("rib_strip", self.BAR_BG)
            self.ACCENT = cfg.get("rib_sel_fg", self.ACCENT)
            self.SEP = cfg.get("rib_sep", self.SEP)
            self.HOVER_BG = cfg.get("rib_hover", self.HOVER_BG)
            self.TAB_FG = cfg.get("rib_tab_fg", self.TAB_FG)
            self.SEL_BG = cfg.get("rib_sel_bg", self.SEL_BG)
            self.SEL_FG = cfg.get("rib_sel_fg", self.SEL_FG)
            self.HLINE = cfg.get("rib_hline", self.HLINE)
            self.INDICATOR = cfg.get("rib_indicator")
            self.FILE_TAB = cfg.get("rib_file", self.FILE_TAB)
            self.FILE_W = cfg.get("rib_file_w", self.FILE_W)
            self.SMALL_ICONS = cfg.get("rib_small_icons", False)
            self.GROUP_LABEL = cfg.get("rib_group_label", self.GROUP_LABEL)
            self.GROUP_INK = cfg.get("rib_group_ink", self.GROUP_INK)
            self.configure(bg=self.BG)
            self.strip.configure(bg=self.BAR_BG)
            self.panel.configure(bg=self.BG)
            self.panel_holder.configure(bg=self.BG)
            # 换皮肤：按钮底色/图标都要重画，缓存作废，重建当前页
            for p in list(self._page_cache.values()) + list(self._ctx_cache.values()):
                try:
                    p.destroy()
                except Exception:
                    pass
            self._page_cache = {}
            self._ctx_cache = {}
            self._cur_page = None
            self._max_h = 0
            self.panel.configure(height=1)
            self._draw()
            if self.ctx_cur:
                self.show_ctx(self.ctx_cur)
            elif self.cur:
                self.show(self.cur)
            self.update_idletasks()
        except Exception:                 # 换皮肤失败会整块功能区变白，别静默吞掉
            import traceback
            traceback.print_exc()

    # -- 读菜单
    def _collect(self, menubar):
        try:
            n = menubar.index("end")
        except Exception:
            return
        for i in range(n + 1):
            try:
                if menubar.type(i) != "cascade":
                    continue
                label = menubar.entrycget(i, "label")
                sub = menubar.entrycget(i, "menu")
            except Exception:
                continue
            if label in self.SKIP:
                continue
            self._names.append(label)
            try:
                self._menus[label] = menubar.nametowidget(sub)
            except Exception:
                self._menus[label] = sub

    # -- 选项卡条
    def _tab_cells(self):
        """按逻辑坐标排一遍（不滚动）：文件块之外依次是普通选项卡、上下文选项卡。
        cell = [kind, name, x0, x1, sel, font]；kind ∈ tab / ctx / sep / head。"""
        cells = []
        x = self.FILE_W + 6 if self.FILE_TAB else 0
        for name in self._names:
            sel = name == self.cur and not self.ctx_cur
            f = _tkfont.Font(family="Segoe UI", size=10,
                             weight="bold" if sel else "normal")
            w = f.measure(name) + 26
            cells.append(["tab", name, x, x + w, sel, f])
            x += w
        if self.ctx:                                   # 上下文选项卡：竖线 + 灰标题 + 子标签
            sep = x + 10
            cells.append(["sep", "", sep, sep, False, None])
            f0 = _tkfont.Font(family="Segoe UI", size=9)
            head = self.ctx["title"]
            hx = sep + 8
            cells.append(["head", "", hx, hx + f0.measure(head), False, f0])
            x = hx + f0.measure(head) + 12          # 留出标题后那个小三角的宽度
            for name in self.ctx["tabs"]:
                sel = name == self.ctx_cur
                f = _tkfont.Font(family="Segoe UI", size=10,
                                 weight="bold" if sel else "normal")
                w = f.measure(name) + 22
                cells.append(["ctx", name, x, x + w, sel, f])
                x += w
        return cells, x

    def _draw(self):
        c = self.strip
        c.configure(bg=self.BAR_BG)
        c.delete("all")
        self._hit = {}
        self._ctx_hit = {}
        self._scroll_hit = {}
        c.create_rectangle(0, 31, 4000, 32, fill=self.HLINE, outline="")   # 底部细线

        cells, total = self._tab_cells()
        W = c.winfo_width()
        if W <= 1:                                     # 首帧宽度还没量出来
            W = max(self.winfo_width(), 480)
        file_end = self.FILE_W if self.FILE_TAB else 0
        view_x0 = file_end + 6 if file_end else 0      # 「文件」块固定不滚，滚动区从它右边开始
        sw = self.SCROLL_W
        # 放不下 → 右侧留出两个箭头的位置（Office 就是挤掉最后那截选项卡）
        # 窄到连「文件块 + 两个箭头 + 一点正文」都排不下时，箭头也别画了，直接切掉
        need = total > W - 4 and W - sw * 2 - view_x0 >= 60
        view_x1 = W - (sw * 2 if need else 0)
        self._view = (view_x0, view_x1)
        self._max_scroll = max(0, int(total - view_x1)) if need else 0
        if self._follow:                               # 选中项 / 新出现的上下文选项卡自动滚进视野
            kind, key = self._follow
            for ck, name, x0, x1, _sel, _f in cells:
                if ck == kind and name == key:
                    if x1 > view_x1 + self._scroll:
                        self._scroll = x1 - view_x1
                    elif x0 < view_x0 + self._scroll:
                        self._scroll = x0 - view_x0
                    break
            self._follow = None
        if need:
            self._scroll = max(0, min(self._scroll, self._max_scroll))
        else:
            self._scroll = 0
        off = self._scroll

        for ck, name, x0, x1, sel, f in cells:
            a, b = x0 - off, x1 - off
            if ck == "sep":
                if view_x0 - 1 <= a <= view_x1 + 1:
                    c.create_line(a, 8, a, 26, fill=self.HLINE)
                continue
            if b <= view_x0 or a >= view_x1:            # 整块滚出视野：不画
                continue
            a0, b0 = a, b
            a, b = max(a, view_x0), min(b, view_x1)     # 压在视口边上的那半块：底色只涂到边
            if sel:
                c.create_rectangle(a, 0, b, 32, fill=self.SEL_BG, outline="")
            elif name == self._hover:
                c.create_rectangle(a, 0, b, 32, fill=self.HOVER_BG, outline="")
            if ck == "head":
                c.create_text(a0, 16, text=self.ctx["title"] if self.ctx else "",
                              anchor="w", font=f, fill=self.TAB_FG)
                tx = min(b0, view_x1 - 8) + 3      # 标题后的下拉小三角：直接画，不依赖字体有没有 ▸
                c.create_polygon(tx, 13.5, tx + 5, 13.5, tx + 2.5, 18.5,
                                 fill=self.TAB_FG, outline="")
                continue
            # 文字按真实中心画：被边切掉的那半块由右侧箭头底色/左「文件」块盖住，
            # 跟 Office 一样是「字被切一半」，不是「整个字挤进来」
            c.create_text((a0 + b0) / 2, 16, text=name, font=f,
                          fill=self.SEL_FG if sel else self.TAB_FG)
            if sel and self.INDICATOR:                 # Office 主题：底部主题色指示线
                pad = 8 if ck == "ctx" else 10
                if b - a > pad * 2 + 4:
                    c.create_rectangle(a + pad, 29, b - pad, 32,
                                       fill=self.INDICATOR, outline="")
            if ck == "tab":
                self._hit[name] = (a, b)
            else:
                self._ctx_hit[name] = (a, b)

        if need:                                       # 右侧滚动箭头（画在最上层，盖住被挤掉的选项卡）
            bx0 = W - sw * 2
            c.create_rectangle(bx0, 0, W, 32, fill=self.BAR_BG, outline="")
            c.create_line(bx0, 6, bx0, 26, fill=self.HLINE)
            self._scroll_dis = {"<": self._scroll <= 0,
                                ">": self._scroll >= self._max_scroll}
            for i, key in enumerate(("<", ">")):
                x0 = bx0 + i * sw
                x1 = x0 + sw
                self._scroll_hit[key] = (x0, x1)
                dis = self._scroll_dis[key]
                if self._hover == key and not dis:
                    c.create_rectangle(x0 + 1, 4, x1 - 1, 28, fill=self.HOVER_BG, outline="")
                cx = (x0 + x1) / 2
                ink = "#C8C6C4" if dis else self.TAB_FG
                if key == "<":
                    pts = (cx + 3.5, 11, cx - 3.5, 16, cx + 3.5, 21)
                else:
                    pts = (cx - 3.5, 11, cx + 3.5, 16, cx - 3.5, 21)
                c.create_line(*pts, fill=ink, width=2)

        if self.FILE_TAB:                              # 「文件」最后画：盖住从左边滚进来的那半块
            ft = self.FILE_TAB
            c.create_rectangle(0, 0, self.FILE_W, 32, fill=ft["bg"], outline="")
            ff = _tkfont.Font(family="Segoe UI", size=10,
                              weight="bold" if ft.get("bold") else "normal")
            c.create_text(self.FILE_W / 2, 16, text="文件", font=ff, fill=ft["fg"])
            self._hit["\x00file"] = (0, self.FILE_W)

    def _on_click(self, e):
        for key, (x0, x1) in self._scroll_hit.items():   # 箭头优先：它们压在选项卡上面
            if x0 <= e.x <= x1 and not self._scroll_dis[key]:
                self._scroll_by(key)
                return
        fh = self._hit.get("\x00file")
        if fh and fh[0] <= e.x <= fh[1]:               # 点「文件」→ 整窗文件页
            try:
                self.studio.toggle_backstage()
            except Exception:
                pass
            return
        for name, (x0, x1) in self._ctx_hit.items():
            if x0 <= e.x <= x1:
                self.show_ctx(name)
                return
        for name, (x0, x1) in self._hit.items():
            if name == "\x00file":
                continue
            if x0 <= e.x <= x1:
                self.show(name)
                return

    def _step(self, key):
        """一格滚多少：按「一整块选项卡」为单位跳，跟 Office 一样不会停在半个字上。"""
        edge = self._view[1] + self._scroll if key == ">" else self._view[0] + self._scroll
        cells, _total = self._tab_cells()
        for ck, _name, x0, x1, _sel, _f in cells:
            if ck not in ("tab", "ctx"):
                continue
            if key == ">" and x1 > edge:
                return max(24, x1 - x0)
            if key == "<" and x0 < edge:
                return max(24, x1 - x0)
        return 60

    def _scroll_by(self, key, n=1):
        if self._max_scroll <= 0:
            return
        d = -1 if key == "<" else 1
        self._scroll += d * self._step(key) * n
        self._scroll = max(0, min(self._scroll, self._max_scroll))
        self._follow = None
        self._draw()

    def _wheel(self, d):
        """滚轮：一格滚 1/6 视宽，Shift 没用，横向就够。"""
        if self._max_scroll <= 0:
            return
        self._scroll += d * max(36, (self._view[1] - self._view[0]) // 6)
        self._scroll = max(0, min(self._scroll, self._max_scroll))
        self._follow = None
        self._draw()
        return "break"

    def _on_motion(self, e):
        h = None
        for key, (x0, x1) in self._scroll_hit.items():
            if x0 <= e.x <= x1:
                h = key
                break
        if h is None:
            for name, (x0, x1) in self._ctx_hit.items():
                if x0 <= e.x <= x1:
                    h = name
                    break
        if h is None:
            for name, (x0, x1) in self._hit.items():
                if x0 <= e.x <= x1:
                    h = name
                    break
        self._set_hover(h)

    def _set_hover(self, h):
        if h != self._hover:
            self._hover = h
            cur = "" if (h in ("<", ">") and self._scroll_dis.get(h)) else ("hand2" if h else "")
            self.configure(cursor=cur)
            self._draw()

    # -- 命令区
    def show(self, name):
        """切选项卡：每页只构建一次，之后只切显隐。
        老写法是「销毁 panel 全部子控件再重建」，切换瞬间功能区高度塌成 0 又撑开，
        整窗跟着 relayout，画布也重画一遍 —— 看到的就是闪一下。"""
        menu = self._menus.get(name)
        if menu is None:
            return
        self.cur = name
        self.ctx_cur = None            # 切普通选项卡：上下文组留着，但取消选中
        self._follow = ("tab", name)   # 选项卡条放不下时，把这一页滚进视野
        self._draw()
        page = self._page_cache.get(name)
        if page is None:
            page = self._build_page(name, menu)
            self._page_cache[name] = page
            self._fit_panel(page)
        else:
            self._sync_page(page, menu)      # 只同步 disabled/enabled，不动布局
        # 用 place 叠放 + lift：先露出新的再撤掉旧的，切页过程中 panel 高度始终不塌，
        # 主窗也就不会跟着 relayout（那才是「切一下闪一下」的真凶）。
        page.place(x=0, y=0)
        page.lift()
        prev = self._cur_page
        if prev is not None and prev is not page:
            prev.place_forget()
        for p in self._ctx_cache.values():
            try:
                p.place_forget()
            except Exception:
                pass
        self._cur_page = page

    def _fit_panel(self, page):
        """panel 高度取所有页的最大值，宽度取所有页的最大值；切页不再改高度。"""
        self.update_idletasks()
        try:
            h = page.winfo_reqheight()
            w = page.winfo_reqwidth()
        except Exception:
            return
        if h > self._max_h:
            self._max_h = h
        if w > self._max_w:
            self._max_w = w
        self.panel.configure(width=max(self._max_w, 1), height=max(self._max_h, 1))
        self.panel_holder.configure(height=max(self._max_h, 1))
        self.panel_holder.itemconfigure(self._panel_win, height=max(self._max_h, 1),
                                        width=max(self._max_w, 1))
        self.panel_holder.configure(scrollregion=(0, 0, max(self._max_w, 1),
                                                  max(self._max_h, 1)))
        self._sync_cmd_scroll()

    # -- 命令区横向滚动（右侧 ‹ ›）
    def _sync_cmd_scroll(self):
        try:
            cw = self.panel_holder.winfo_width()
        except Exception:
            return
        if cw <= 1:
            cw = max(self.winfo_width(), 480)
        need = self._max_w > cw + 2
        if not need:
            if getattr(self, "_cmd_rail", None) is not None:
                self._cmd_rail.place_forget()
            self.panel_holder.xview_moveto(0)
            return
        if not self._cmd_btns:
            rail = tk.Frame(self.panel_holder, bg="#F7F6F4",
                            highlightbackground="#D6D2CE", highlightthickness=0)
            self._cmd_rail = rail
            tk.Frame(rail, bg="#D6D2CE", width=1).pack(side="left", fill="y")
            box = tk.Frame(rail, bg="#F7F6F4"); box.pack(side="left", fill="both", expand=True)
            for key, tx in (("<", "‹"), (">", "›")):
                b = tk.Button(box, text=tx, bd=0, relief="flat",
                              bg="#F7F6F4", fg="#3C3A38",
                              activebackground="#E4E1DD", activeforeground="#1A1A1A",
                              disabledforeground="#C8C6C4", font=("", 13, "bold"),
                              padx=0, pady=0, takefocus=0,
                              command=lambda k=key: self._cmd_scroll(k))
                b.pack(side="left", fill="both", expand=True)
                self._cmd_btns[key] = b
        h = max(self._max_h, 20)
        self._cmd_rail.place(x=max(cw - 44, 0), y=0, width=44, height=h)
        self._cmd_rail.lift()
        self._cmd_state()

    def _cmd_state(self):
        try:
            x0, x1 = self.panel_holder.xview()
        except Exception:
            return
        if "<" in self._cmd_btns:
            self._cmd_btns["<"].configure(state="normal" if x0 > 0.001 else "disabled")
        if ">" in self._cmd_btns:
            self._cmd_btns[">"].configure(state="normal" if x1 < 0.999 else "disabled")

    def _cmd_scroll(self, key, n=1):
        w = max(self._max_w, 1)
        frac = min(0.5, max(0.08, 260.0 / w)) * n
        x0, _x1 = self.panel_holder.xview()
        self.panel_holder.xview_moveto(max(0.0, min(1.0, x0 + (-frac if key == "<" else frac))))
        self._cmd_state()

    def _cmd_wheel(self, n):
        self._cmd_scroll("<" if n < 0 else ">", abs(n))
        return "break"

    def _build_page(self, name, menu):
        """构建某一页的命令区（只做一次），顺手记下每个按钮对应的菜单项号。"""
        page = tk.Frame(self.panel, bg=self.BG)
        row = tk.Frame(page, bg=self.BG)
        row.pack(fill="x", padx=8, pady=(5, 4), anchor="w")
        titles = list(getattr(menu, "_group_titles", []) or [])
        btns = {}                      # label -> (按钮, 菜单项号)
        for gi, grp in enumerate(self._groups(menu)):
            if not grp:
                continue
            if gi:
                tk.Frame(row, bg=self.SEP, width=1).pack(side="left", fill="y", padx=6)
            # 每组：上面按钮，下面一行居中灰色组名（资源管理器主题最标志的那排小字）
            g = tk.Frame(row, bg=self.BG)
            g.pack(side="left", fill="y")
            gb = tk.Frame(g, bg=self.BG)
            gb.pack(side="top")
            rest = grp
            if len(grp) > 1 and not self.SMALL_ICONS:   # Word 那种大图标主按钮；资源管理器没有
                big = self._btn(gb, menu, grp[0], big=True)
                if big is not None:
                    big.pack(side="left", fill="y", padx=(2, 6))
                    btns[big.cget("text")] = (big, grp[0])
                rest = grp[1:]
            if self.SMALL_ICONS and rest:
                # 资源管理器：小图标在上、文字在下，竖着叠 3 个一列
                for ci in range(0, len(rest), self.ROW_H):
                    col = tk.Frame(gb, bg=self.BG)
                    col.pack(side="left", anchor="n")
                    for idx in rest[ci:ci + self.ROW_H]:
                        b = self._btn(col, menu, idx, small_top=True)
                        if b is not None:
                            b.pack(fill="x", pady=0)
                            btns[b.cget("text")] = (b, idx)
                rest = []
            for ci in range(0, len(rest), self.ROW_H):
                col = tk.Frame(gb, bg=self.BG)
                col.pack(side="left", anchor="n")
                for idx in rest[ci:ci + self.ROW_H]:
                    b = self._btn(col, menu, idx)
                    if b is not None:
                        b.pack(fill="x", pady=1)
                        btns[b.cget("text")] = (b, idx)
            if self.GROUP_LABEL and gi < len(titles) and titles[gi]:
                tk.Label(g, text=titles[gi], bg=self.BG, fg=self.GROUP_INK,
                         font=("Segoe UI", 9)).pack(side="top", pady=(2, 0))
        page._psd_btns = btns
        return page

    def _sync_page(self, page, menu):
        """页面是缓存的，按钮的可用状态可能已经变了（比如没选中图层），这里补一下。"""
        for label, (btn, idx) in getattr(page, "_psd_btns", {}).items():
            try:
                st = menu.entrycget(idx, "state") or "normal"
            except Exception:
                continue
            try:
                if str(btn.cget("state")) != st:
                    btn.configure(state=st, cursor=("hand2" if st != "disabled" else ""))
            except Exception:
                pass

    # -- 上下文选项卡
    def show_context(self, title, tabs):
        """tabs = [(子标签名, 命令组列表)]，命令组 = [[(label, 图标语义, 回调), ...], ...]"""
        names = [n for n, _ in tabs]
        if self.ctx and self.ctx["title"] == title and self.ctx["tabs"] == names:
            self._ctx_spec = dict(tabs)          # 同一组再进一次：不重建，避免闪屏
            return
        self.ctx = {"title": title, "tabs": names}
        self._ctx_spec = dict(tabs)
        if self.ctx_cur not in self._ctx_spec:
            self.ctx_cur = self.ctx["tabs"][0]
        self._draw()
        self.show_ctx(self.ctx_cur)

    def hide_context(self):
        if not self.ctx:
            return
        self.ctx = None
        self.ctx_cur = None
        self._ctx_spec = {}
        self._draw()
        if self.cur:
            self.show(self.cur)

    def show_ctx(self, name):
        if not self.ctx or name not in self._ctx_spec:
            return
        self.ctx_cur = name
        self._follow = ("ctx", name)   # 上下文选项卡在最右，出现时得先滚过去
        self._draw()
        self._show_spec(self._ctx_spec[name])

    def _show_spec(self, groups):
        key = self.ctx_cur
        page = self._ctx_cache.get(key)
        if page is None:
            page = tk.Frame(self.panel, bg=self.BG)
            row = tk.Frame(page, bg=self.BG)
            row.pack(fill="x", padx=8, pady=5, anchor="w")
            self._build_spec_row(row, groups)
            self._ctx_cache[key] = page
            self._fit_panel(page)
        page.place(x=0, y=0, relwidth=1)
        page.lift()
        for p in self._page_cache.values():
            try:
                p.place_forget()
            except Exception:
                pass
        for k, p in self._ctx_cache.items():
            if p is not page:
                try:
                    p.place_forget()
                except Exception:
                    pass

    def _build_spec_row(self, row, groups):
        for gi, grp in enumerate(groups):
            if not grp:
                continue
            if gi:
                tk.Frame(row, bg=self.SEP, width=1).pack(side="left", fill="y", padx=6)
            g = tk.Frame(row, bg=self.BG)
            g.pack(side="left", fill="y")
            rest = grp
            if len(grp) > 1:
                b = self._spec_btn(g, grp[0], big=True)
                if b is not None:
                    b.pack(side="left", fill="y", padx=(2, 6))
                rest = grp[1:]
            for ci in range(0, len(rest), self.ROW_H):
                col = tk.Frame(g, bg=self.BG)
                col.pack(side="left", anchor="n")
                for item in rest[ci:ci + self.ROW_H]:
                    b = self._spec_btn(col, item)
                    if b is not None:
                        b.pack(fill="x", pady=1)

    def _spec_btn(self, parent, item, big=False):
        label, kind, cmd = item
        size = ICO.BIG if big else ICO.SMALL
        ic = ICO.icon_kind(kind if kind != "auto" else ICO.kind_of(label), size, self.BAR_BG)
        b = tk.Button(parent, text=label, image=ic, compound=("top" if big else "left"),
                      font=("Segoe UI", 11 if big else 10), relief="flat",
                      bg=self.BAR_BG, fg=self.SEL_FG, activebackground=self.HOVER_BG,
                      activeforeground=self.SEL_FG, anchor="center",
                      padx=(8 if big else 7), pady=(3 if big else 2),
                      cursor="hand2", command=cmd)
        return b

    def _groups(self, menu):
        """按菜单里的分隔线切组，每组铺一竖列。"""
        groups, cur = [], []
        try:
            n = menu.index("end")
        except Exception:
            return groups
        for i in range(n + 1):
            try:
                if menu.type(i) == "separator":
                    if cur:
                        groups.append(cur)
                        cur = []
                    continue
            except Exception:
                continue
            cur.append(i)
        if cur:
            groups.append(cur)
        return groups

    def _btn(self, col, menu, idx, big=False, small_top=False):
        try:
            label = menu.entrycget(idx, "label")
            state = menu.entrycget(idx, "state")
            kind = menu.type(idx)
        except Exception:
            return None
        size = ICO.BIG if big else ICO.SMALL
        ic = ICO.icon(label, size, self.BAR_BG)
        if kind == "cascade" and ICO.kind_of(label) == "dot":
            ic = ICO.icon_kind("submenu", size, self.BAR_BG)      # 类别按钮：点开有子菜单
        top = big or small_top
        b = tk.Button(col, text=label, image=ic,
                      compound=("top" if top else "left"),
                      font=("Segoe UI", 10 if big else (9 if small_top else 10)), relief="flat",
                      bg=self.BAR_BG, fg=self.SEL_FG, activebackground=self.HOVER_BG,
                      activeforeground=self.SEL_FG, anchor="center",
                      padx=(8 if big else (6 if small_top else 7)),
                      pady=(3 if big else (1 if small_top else 2)),
                      state=state, cursor=("hand2" if state != "disabled" else ""))
        if kind == "cascade":                  # 子菜单（排列 / 工作区 / 选项卡主题 / 面板…）
            try:
                sub = menu.nametowidget(menu.entrycget(idx, "menu"))
            except Exception:
                sub = None
            if sub is not None:
                # 子菜单：延迟一拍再弹、并往下让开鼠标。X11 上 tk_popup 会立刻把指针
                # 压住的那一项当成选中，抬手的残余事件就把第一项给“自动点了”。
                b.configure(command=lambda s=sub, bb=b: pop_menu_at(
                    s, bb.winfo_rootx(), bb.winfo_rooty() + bb.winfo_height()))
        else:
            b.configure(command=lambda m=menu, i=idx, lb=label: _invoke_by_label(m, i, lb))
        b._psd_idx = idx
        return b


# ---------- 自绘标题栏 + 快捷访问工具栏 ----------

class TitleBar(tk.Frame):
    """先把系统窗体主题屏蔽掉（overrideredirect），再自己画一条标题栏：
       左：应用图标 + 快捷访问工具栏(QAT)；中：文档名 — 软件名 [兼容模式]；右：最小化/最大化/关闭。
    """
    H = 42
    BG = "#FFFFFF"
    HOVER = "#E9E8E7"
    CLOSE = "#E81123"
    INK = "#1F1F1F"
    MUTED = "#605E5C"
    ACCENT = "#2B579A"
    SEP = "#E1DFDD"
    FAM = "Segoe UI"

    def __init__(self, studio):
        super().__init__(studio, bg=self.BG, height=self.H, bd=0, highlightthickness=0)
        self.studio = studio
        self.pack_propagate(False)
        self._maxed = False
        self._norm = None
        self._drag = None
        self._dark = False
        self._shown = {"save": True, "undo": True, "redo": True, "print": True}
        self._qat = {}

        left = tk.Frame(self, bg=self.BG)
        left.pack(side="left", fill="y")
        self._left = left
        self.logo = tk.Label(left, text="Ps", bg=self.ACCENT, fg="#FFFFFF",
                             font=(self.FAM, 11, "bold"), padx=4, pady=0)
        self.logo.pack(side="left", padx=(10, 8), pady=11)

        spec = (("save", "保存 (Ctrl+S)", self._save),
                ("undo", "撤销 (Ctrl+Z)", self._undo),
                ("redo", "重做 (Ctrl+Shift+Z)", self._redo),
                ("print", "快速打印 (Ctrl+P)", self._print))
        for kind, tip, cmd in spec:
            b = tk.Label(left, bg=self.BG, bd=0, image=ICO.icon_kind(kind, 26, self.BG))
            b.pack(side="left", padx=2, pady=5)
            b.bind("<Button-1>", lambda e, c=cmd: c())
            self._hover(b, tip)
            self._qat[kind] = b

        self.more = tk.Label(left, text="▾", bg=self.BG, fg=self.MUTED, font=(self.FAM, 10), padx=5)
        self.more.pack(side="left", padx=(2, 0))
        self.more.bind("<Button-1>", self._on_more)
        self._hover(self.more)

        right = tk.Frame(self, bg=self.BG)
        right.pack(side="right", fill="y")
        self._right = right
        self.b_close = self._wbtn(right, "✕", self._close, close=True)
        self.b_max = self._wbtn(right, "□", self._toggle_max)
        self.b_min = self._wbtn(right, "—", self._minimize)

        self.mid = tk.Frame(self, bg=self.BG)
        self.mid.pack(side="left", fill="both", expand=True)
        self.lbl = tk.Label(self.mid, text="(未打开文档) — PhotoForge [兼容模式]",
                            bg=self.BG, fg=self.INK, font=(self.FAM, 11))
        self.lbl.place(relx=0.5, rely=0.5, anchor="center")

        self._sep = tk.Frame(self, bg=self.SEP, height=1)
        self._sep.pack(side="bottom", fill="x")

        for w in (self, self.mid, self.lbl, left, self.logo):
            w.bind("<Button-1>", self._press)
            w.bind("<B1-Motion>", self._drag_move)
            w.bind("<ButtonRelease-1>", self._release)
        for w in (self, self.mid, left):
            w.bind("<Double-Button-1>", lambda e: self._toggle_max())

    # -- 外观
    def _th(self):
        """当前标题栏配色：深色模式返回压暗的色，浅色返回默认色。"""
        if getattr(self, "_dark", False):
            return {"bg": "#333337", "hover": "#3E3E42", "ink": "#E8E8E8",
                    "muted": "#A8A8A8", "sep": "#454545"}
        return {"bg": self.BG, "hover": self.HOVER, "ink": self.INK,
                "muted": self.MUTED, "sep": self.SEP}

    def set_dark(self, dark):
        self._dark = bool(dark)
        t = self._th()
        try:
            self.configure(bg=t["bg"])
            for w in (self._left, self._right, self.mid):
                w.configure(bg=t["bg"])
            self.lbl.configure(bg=t["bg"], fg=t["ink"])
            self.more.configure(bg=t["bg"], fg=t["muted"])
            self._sep.configure(bg=t["sep"])
            for b in (self.b_min, self.b_max, self.b_close):
                b.configure(bg=t["bg"], fg=t["ink"])
            for kind, lb in self._qat.items():
                lb.configure(bg=t["bg"], image=ICO.icon_kind(kind, 26, t["bg"]))
        except Exception:
            pass

    def _hover(self, w, tip=None):
        w.bind("<Enter>", lambda e: w.configure(bg=self._th()["hover"]))
        w.bind("<Leave>", lambda e: w.configure(bg=self._th()["bg"]))

    def _wbtn(self, parent, text, cmd, close=False):
        b = tk.Label(parent, text=text, bg=self.BG, fg=self.INK, font=(self.FAM, 12), width=3)
        b.pack(side="right", fill="y")
        # 注意：<Button-1> 与 <ButtonPress-1> 在 Tk 里是同一个事件，
        # 两个都 bind 会把取色那条覆盖掉、顺手把点击命令也顶掉——所以只留一条。
        b.bind("<Button-1>", lambda e: (b.configure(
            bg=self.CLOSE if close else self._th()["hover"],
            fg="#FFFFFF" if close else self._th()["ink"]), cmd()))
        b.bind("<Enter>", lambda e: b.configure(
            bg=self.CLOSE if close else self._th()["hover"],
            fg="#FFFFFF" if close else self._th()["ink"]))
        b.bind("<Leave>", lambda e: b.configure(bg=self._th()["bg"], fg=self._th()["ink"]))
        return b

    def set_caption(self, doc_name=None, app_name="PhotoForge", compat=True):
        txt = f"{doc_name or '(未打开文档)'} — {app_name}"
        if compat:
            txt += " [兼容模式]"
        self.lbl.configure(text=txt)

    def set_compat(self, on=True):
        self.set_caption(getattr(self, "_doc", None), compat=on)

    # -- 拖动 / 最大化
    def _press(self, e):
        # 最大化时拖标题栏 = 还原成普通尺寸，并让标题栏原样留在鼠标下面，
        # 这样一拖就跟着走，不会“先跳回上次的位置”再开始移动。
        zoomed = False
        try:
            zoomed = (self.studio.state() == "zoomed")
        except Exception:
            zoomed = False
        if zoomed or self._maxed:
            self._unmax_under_cursor(e)
        try:
            self.studio.update()          # 等 WM 把 normal 状态和 geometry 真正落地
        except Exception:
            pass
        self._drag = (e.x_root, e.y_root, self.studio.winfo_x(), self.studio.winfo_y())
        try:
            self.studio.set_drag_freeze(True)     # 拖动期间先藏画布大图，避免一路拖影
        except Exception:
            pass

    def _unmax_under_cursor(self, e):
        """把最大化窗口还原成普通尺寸，且保持鼠标在标题栏上的相对位置不动。"""
        st = self.studio
        try:
            wa = st._workarea()
        except Exception:
            wa = (0, 0, st.winfo_screenwidth(), st.winfo_screenheight())
        # 1) 解析 _norm 里的尺寸；满屏/非法就退回默认小窗
        w = h = 0
        try:
            geo = str(self._norm or "")
            w = int(geo.split("x")[0])
            h = int(geo.split("x")[1].split("+")[0])
        except Exception:
            w = h = 0
        if w <= 0 or h <= 0 or (w >= wa[2] - 8 and h >= wa[3] - 8):
            w = min(1280, max(wa[2] - 120, 720))
            h = min(860, max(wa[3] - 100, 480))
        w = max(320, min(w, wa[2]))
        h = max(200, min(h, wa[3]))
        # 2) 鼠标当前压在标题栏的哪个横向比例 / 离窗口顶多远
        wx = st.winfo_x()
        wy = st.winfo_y()
        ww = max(1, st.winfo_width())
        fx = (e.x_root - wx) / float(ww)
        fx = min(max(fx, 0.0), 1.0)
        ty = min(max(e.y_root - wy, 0), max(self.H - 1, 0))
        nx = int(round(e.x_root - fx * w))
        ny = int(round(e.y_root - ty))
        # 3) 夹边：标题栏必须留在工作区里
        nx = min(max(nx, wa[0] - w + 160), max(wa[0], wa[0] + wa[2] - 160))
        ny = min(max(ny, wa[1]), max(wa[1], wa[1] + wa[3] - 48))
        try:
            if st.state() == "zoomed":
                st.state("normal")
                st.update_idletasks()
        except Exception:
            pass
        st.geometry("%dx%d+%d+%d" % (w, h, nx, ny))
        try:
            st.update()
        except Exception:
            pass
        self._maxed = False
        try:
            self.b_max.configure(text="□")
        except Exception:
            pass
        try:
            import psdconfig as _C
            _C.set(st.cfg, "ui.maxed", False)
            _C.set(st.cfg, "ui.geometry_norm", "%dx%d+%d+%d" % (w, h, nx, ny))
        except Exception:
            pass
        try:
            st._make_grips_show(True)
        except Exception:
            pass
        self._norm = "%dx%d+%d+%d" % (w, h, nx, ny)

    def _drag_move(self, e):
        if not self._drag:
            return
        try:                       # 还在 zoomed 就先请 WM 还原，否则 geometry 请求会被忽略
            if self.studio.state() == "zoomed":
                self.studio.state("normal")
                self.studio.update_idletasks()
                self._maxed = False
                self.b_max.configure(text="□")
        except Exception:
            pass
        dx = e.x_root - self._drag[0]
        dy = e.y_root - self._drag[1]
        # 节流：间隔太短的重建排不进 X 服务器，反而越拖越脏
        now = time.time()
        if now - getattr(self, "_last_move", 0) < 0.05:
            return
        self._last_move = now
        # 钳一下：别把窗口拖到屏幕外，至少留 160px 宽 + 一整条标题栏可见
        try:
            wa = self.studio._workarea()
        except Exception:
            wa = (0, 0, self.studio.winfo_screenwidth(), self.studio.winfo_screenheight())
        w = self.studio.winfo_width() or 800
        x_min, y_min, x_max, y_max = wa[0] - (w - 160), wa[1], wa[0] + wa[2] - 160, wa[1] + wa[3] - 48
        x = min(max(self._drag[2] + dx, x_min), x_max)
        y = min(max(self._drag[3] + dy, y_min), y_max)
        self.studio.geometry(f"+{x}+{y}")

    def _release(self, e):
        self._drag = None
        try:
            self.studio.set_drag_freeze(False)
        except Exception:
            pass
        if not self._maxed:            # 记成「普通尺寸」，下次最大化还原就回这里
            try:
                self._norm = self.studio.geometry()
                import psdconfig as _C
                _C.set(self.studio.cfg, "ui.geometry_norm", self._norm)
            except Exception:
                pass

    def _toggle_max(self):
        st = self.studio
        try:                       # WM 说已经最大化了，就跟内部标志对齐
            if st.state() == "zoomed":
                self._maxed = True
        except Exception:
            pass
        try:
            wa = st._workarea()
        except Exception:
            wa = (0, 0, st.winfo_screenwidth(), st.winfo_screenheight())
        if self._maxed:
            geo = self._norm or ""
            # _norm 可能被存成「满屏」，那就等于没还原：改用工作区里的小窗
            try:
                gw = int(str(geo).split("x")[0]) if geo else 0
                gh = int(str(geo).split("x")[1].split("+")[0]) if geo else 0
                if (not geo) or (gw >= wa[2] - 8 and gh >= wa[3] - 8):
                    geo = "%dx%d+%d+%d" % (min(1280, max(wa[2] - 120, 720)),
                                           min(860, max(wa[3] - 100, 480)),
                                           wa[0] + max((wa[2] - min(1280, wa[2] - 120)) // 2, 0),
                                           wa[1] + 40)
            except Exception:
                geo = geo or "%dx%d+%d+%d" % (max(wa[2] - 120, 720), max(wa[3] - 100, 480),
                                              wa[0] + 60, wa[1] + 40)
            # 还原的尺寸也别比工作区还大
            try:
                w = min(int(str(geo).split("x")[0]), wa[2])
                h = min(int(str(geo).split("x")[1].split("+")[0]), wa[3])
                x = int(str(geo).split("+")[1])
                y = int(str(geo).split("+")[2])
                x = min(max(x, wa[0]), max(wa[0], wa[0] + wa[2] - w))
                y = min(max(y, wa[1]), max(wa[1], wa[1] + wa[3] - h))
                geo = "%dx%d+%d+%d" % (w, h, x, y)
            except Exception:
                pass
            st.geometry(geo)
            self._maxed = False
            self.b_max.configure(text="□")
            try:
                import psdconfig as _C
                _C.set(st.cfg, "ui.maxed", False)
            except Exception:
                pass
            try:
                st._make_grips_show(True)
            except Exception:
                pass
        else:
            self._norm = st.geometry()
            try:
                import psdconfig as _C
                _C.set(st.cfg, "ui.geometry_norm", self._norm)
                _C.set(st.cfg, "ui.maxed", True)
            except Exception:
                pass
            st.geometry("%dx%d+%d+%d" % (wa[2], wa[3], wa[0], wa[1]))
            self._maxed = True
            self.b_max.configure(text="❐")
            try:
                st._make_grips_show(False)
            except Exception:
                pass

    def _minimize(self):
        """普通窗口模式：直接交给 WM 最小化就行。"""
        try:
            self.studio.iconify()
        except Exception:
            try:
                self.studio.withdraw()
            except Exception:
                pass

    def _close(self):
        self.studio.quit_app()

    # -- QAT 动作
    def _tab(self):
        try:
            return self.studio.current()
        except Exception:
            return None

    def _save(self):
        self.studio.save_current()

    def _undo(self):
        t = self._tab()
        if t is not None:
            EDU.do_undo(t)

    def _redo(self):
        t = self._tab()
        if t is not None:
            EDU.do_redo(t)

    def _print(self):
        self.studio.print_current()

    def _on_more(self, e):
        m = tk.Menu(self, tearoff=0)
        names = (("save", "保存"), ("undo", "撤销"), ("redo", "重做"), ("print", "快速打印"))
        for kind, name in names:
            m.add_checkbutton(label=name, onvalue=True, offvalue=False,
                              variable=tk.BooleanVar(value=self._shown[kind]),
                              command=lambda k=kind: self._toggle_item(k))
        m.add_separator()
        m.add_command(label="只在标题栏保留图标（隐藏文字）", command=lambda: self.studio.status("快捷访问工具栏：图标模式"))
        pop_menu_at(m, e.x_root, e.y_root)

    def _toggle_item(self, kind):
        self._shown[kind] = not self._shown[kind]
        w = self._qat[kind]
        if self._shown[kind]:
            w.pack(side="left", padx=1, pady=6)
        else:
            w.pack_forget()
