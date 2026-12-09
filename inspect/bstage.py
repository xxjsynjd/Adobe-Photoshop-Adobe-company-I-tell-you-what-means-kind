# -*- coding: utf-8 -*-
import os, subprocess, time
from psd_tools import PSDImage
import psdstudio, psdoptions as OPT
p = os.path.expanduser("~/abr_demo.psd")
app = psdstudio.Studio()
for _ in range(2):
    app.add_doc(PSDImage.open(p), p)
app.update(); app.deiconify(); app.geometry("2080x1140+0+32"); app.update()
subprocess.run(["termux-notification", "--title", "正在执行任务", "--content", "文件页 Backstage"])
def shot(n):
    app.update(); time.sleep(0.35); app.update()
    subprocess.run(["import", "-window", "root", os.path.expanduser(n)])

print("文件块命中 =", app.nb._file_hit)
app.nb.header.event_generate("<Button-1>", x=int(sum(app.nb._file_hit)/2), y=16)
app.update(); time.sleep(0.3)
bs = app.backstage
print("Backstage 可见 =", bs.winfo_ismapped(), " 菜单栏 =", repr(app.cget("menu")), " 当前项 =", bs.item)
shot("~/bs1.png")

for k in bs.ITEMS:
    bs._select(k); app.update()
    print(f"  {k}: 标题={bs.title_lb.cget('text')} 子件={len(bs.body.winfo_children())}")
bs._select("打开"); app.update(); time.sleep(0.2)
shot("~/bs2.png")
bs._select("打印"); app.update(); time.sleep(0.2)
shot("~/bs3.png")

# 关闭全部（不保存）+ 回到界面
app.docs[0].dirty = False; app.docs[1].dirty = False
bs._select("关闭全部"); app.update()
bs.body.winfo_children()[-1].invoke()
app.update(); time.sleep(0.3)
print("执行关闭全部后 文档数 =", len(app.docs), " Backstage 可见 =", bs.winfo_ismapped(),
      " 菜单栏还原 =", bool(app.cget("menu")))
shot("~/bs4.png")
app.destroy(); print("BS-OK")
