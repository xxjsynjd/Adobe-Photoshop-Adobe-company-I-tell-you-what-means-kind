# -*- coding: utf-8 -*-
import os, subprocess, time, tkinter as tk
from psd_tools import PSDImage
import psdstudio, psdoptions as OPT
p = os.path.expanduser("~/abr_demo.psd")
app = psdstudio.Studio()
app.add_doc(PSDImage.open(p), p)
app.update(); app.deiconify(); app.geometry("2080x1140+0+32"); app.update()
subprocess.run(["termux-notification", "--title", "正在执行任务", "--content", "功能区选项卡条"])
print("选项卡 =", app.ribbon._names)
print("当前 =", app.ribbon.cur, " 菜单栏 =", repr(app.cget("menu")),
      " ribbon 高 =", app.ribbon.winfo_height())

def buttons(w, out=None):
    out = [] if out is None else out
    for c in w.winfo_children():
        if isinstance(c, tk.Button):
            out.append(c)
        buttons(c, out)
    return out

for name in app.ribbon._names:
    app.ribbon.show(name); app.update()
    bs = buttons(app.ribbon.panel)
    print(f"  {name}: 按钮 {len(bs)} 个, 可用 {sum(1 for b in bs if str(b.cget('state'))!='disabled')}")

app.ribbon.show("编辑"); app.update(); time.sleep(0.3); app.update()
subprocess.run(["import", "-window", "root", os.path.expanduser("~/rb1.png")])

# 点「编辑」里的「全选」验证命令能走通
for b in buttons(app.ribbon.panel):
    if b.cget("text") == "全部":
        b.invoke(); app.update(); time.sleep(0.2)
        print("点「全部」后状态栏 =", app.statusbar.cget("text"))
        break
subprocess.run(["import", "-window", "root", os.path.expanduser("~/rb2.png")])

# 文件块 → 文件页，ribbon 应隐藏
app.nb.header.event_generate("<Button-1>", x=int(sum(app.nb._file_hit)/2), y=16)
app.update(); time.sleep(0.3)
print("文件页 =", app.backstage.winfo_ismapped(), " ribbon 可见 =", app.ribbon.winfo_ismapped())
subprocess.run(["import", "-window", "root", os.path.expanduser("~/rb3.png")])
app.backstage.close(); app.update(); time.sleep(0.2)
print("返回后 ribbon 可见 =", app.ribbon.winfo_ismapped(), " 菜单栏 =", repr(app.cget("menu")))
subprocess.run(["import", "-window", "root", os.path.expanduser("~/rb4.png")])
app.destroy(); print("RB-OK")
