"""历史记录数据层：把每份文档的撤销栈升级成「状态列表 + 当前位置」。

PS 的历史记录面板列的是**状态**，点一下回到那个状态。这里同样：
hist[0] = 打开/新建时的状态，之后每个动作结束落一个条目，hpos = 当前显示的状态。

快照仍然整份 PSD 快照（和原来的撤销栈一样的开销），
额外只有「动作名」这一层，用来在面板上显示「画笔 / 填充 / 裁剪 …」。
"""


def _snap(tab):
    import psdedit as E
    return E.snapshot(tab.psd)


def _msnap(tab):
    try:
        import psdmask as M
        return M.snap(tab)
    except Exception:
        return None


def _limits():
    try:
        import psdedit_ui as EDU
        return int(EDU.UNDO_MAX), int(EDU.UNDO_BYTES)
    except Exception:
        return 10, 240 * 1024 * 1024


def ensure(tab):
    """第一次访问时补一个基准状态（打开的文件 / 新建的空白文档）。"""
    hist = getattr(tab, "hist", None)
    if hist:
        return hist
    tab.hist = [dict(blob=_snap(tab), masks=_msnap(tab), path=getattr(tab, "path", None),
                     dirty=bool(getattr(tab, "dirty", False)),
                     name=("打开" if getattr(tab, "path", None) else "新建"),
                     kind="state")]
    tab.hpos = 0
    tab._pending = None
    return tab.hist


def trim(tab):
    """步数 + 总字节双闸门，和撤销栈同一套上限。"""
    steps, nbytes = _limits()
    hist = tab.hist
    dropped = 0
    while len(hist) > steps and len(hist) > 2:
        hist.pop(0)
        dropped += 1
    while len(hist) > 2 and sum(len(e["blob"]) for e in hist) > nbytes:
        hist.pop(0)
        dropped += 1
    if dropped:
        tab.hpos = max(0, tab.hpos - dropped)


def sync(tab, force=False):
    """把「上一个动作之后的状态」落进 hist。

    push_undo 是在动作**开始前**调用的，所以新状态要等到下一次动作或撤销时才落盘；
    force=True 用于撤销/跳转前，先保住当前画面，才能再重做回来。
    """
    ensure(tab)
    pend = getattr(tab, "_pending", None)
    if not pend:
        return False
    if tab.hpos < len(tab.hist) - 1:
        if not force:        # 撤销过又没做新动作，别把旧状态记成新动作
            return False
        del tab.hist[tab.hpos + 1:]
    tab.hist.append(dict(blob=_snap(tab), masks=_msnap(tab), path=getattr(tab, "path", None),
                         dirty=bool(getattr(tab, "dirty", False)),
                         name=pend, kind="state"))
    tab.hpos = len(tab.hist) - 1
    tab._pending = None
    trim(tab)
    return True


def push(tab, label):
    """动作开始前调用：收尾上一步、丢掉重做分支、挂上这一步的名字。"""
    ensure(tab)
    sync(tab)
    if tab.hpos < len(tab.hist) - 1:
        del tab.hist[tab.hpos + 1:]
    tab._pending = label or "操作"


def _apply(tab, idx):
    e = tab.hist[idx]
    import psdedit as E
    tab.psd = E.restore(e["blob"])
    if e.get("masks") is not None:
        try:
            import psdmask as _MK
            _MK.restore(tab, e["masks"])
        except Exception:
            pass
    tab.hpos = idx
    tab.refresh()
    try:
        tab.mark_dirty()
    except Exception:
        pass
    return e


def can_undo(tab):
    ensure(tab)
    return tab.hpos > 0 or bool(getattr(tab, "_pending", None))


def can_redo(tab):
    ensure(tab)
    return tab.hpos < len(tab.hist) - 1


def undo(tab):
    ensure(tab)
    sync(tab, force=True)
    if tab.hpos <= 0:
        return None
    return _apply(tab, tab.hpos - 1)


def redo(tab):
    ensure(tab)
    sync(tab, force=True)
    if tab.hpos >= len(tab.hist) - 1:
        return None
    return _apply(tab, tab.hpos + 1)


def jump(tab, idx):
    """点历史记录里的某一行：直接回到那个状态。"""
    ensure(tab)
    sync(tab, force=True)
    idx = max(0, min(int(idx), len(tab.hist) - 1))
    if idx == tab.hpos:
        return None
    return _apply(tab, idx)


def new_snapshot(tab, name=None):
    """创建新快照：原地复制当前状态，作为一条可以点回来的存档。"""
    ensure(tab)
    sync(tab, force=True)
    n = 1 + sum(1 for e in tab.hist if e.get("kind") == "snapshot")
    e = dict(blob=_snap(tab), masks=_msnap(tab), path=getattr(tab, "path", None),
             dirty=bool(getattr(tab, "dirty", False)),
             name=name or ("快照 %d" % n), kind="snapshot")
    tab.hist.insert(tab.hpos + 1, e)
    tab.hpos += 1
    return e


def duplicate(tab, idx):
    """复制步骤：把选中的状态再插一条副本（原状态不动）。"""
    ensure(tab)
    idx = max(0, min(int(idx), len(tab.hist) - 1))
    src = tab.hist[idx]
    e = dict(src)
    e["name"] = str(src.get("name", "状态")) + " 副本"
    e["kind"] = src.get("kind", "state")
    tab.hist.insert(idx + 1, e)
    if idx < tab.hpos:
        tab.hpos += 1
    return e


def delete(tab, idx):
    """删除历史记录：删掉选中这一步以及它之后的状态（和 PS 一致），基准状态不动。"""
    ensure(tab)
    idx = max(0, min(int(idx), len(tab.hist) - 1))
    if idx <= 0 or len(tab.hist) <= 1:
        return False
    sync(tab, force=True)
    del tab.hist[idx:]
    tab.hpos = min(tab.hpos, len(tab.hist) - 1)
    _apply(tab, tab.hpos)
    return True


def rows(tab):
    """面板要显示的行：(序号, 名字, 是否当前, 是否快照, 是否是"未来"状态)。"""
    ensure(tab)
    out = []
    for i, e in enumerate(tab.hist):
        out.append((i, e.get("name", "状态"), i == tab.hpos,
                    e.get("kind") == "snapshot", i > tab.hpos))
    return out
