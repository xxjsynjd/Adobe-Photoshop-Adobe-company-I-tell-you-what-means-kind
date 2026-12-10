"""路径 / 存储选区 与 PSD 文件的持久化（PS 兼容写法）。

路径 -> 图像资源块（8BIM 路径记录，2000+i 为命名路径，1025 为工作路径）
选区 -> 合并图像数据的额外 Alpha 通道（-1、-2 …，PS 里显示成 Alpha 1/2/3）

两份中文名字另外塞进私有资源块 4010（PS 会忽略），读回时用作显示名。
"""

import io
import json

from psd_tools.psd import PSD
from psd_tools.psd.image_resources import (
    ImageResource,
    AlphaNamesUnicode,
    AlphaIdentifiers,
)
from psd_tools.psd.vector import (
    Path,
    ClosedPath,
    OpenPath,
    ClosedKnotLinked,
    OpenKnotLinked,
    PathFillRule,
)

PATH_BASE = 2000
PATH_LAST = 2997
WORK_PATH_KEY = 1025
NAME_RES = 4010

_COLOR_CHANNELS = {0: 1, 1: 1, 2: 1, 4: 1, 7: 4, 8: 1, 9: 4}


def _color_count(header):
    mode = int(getattr(header, "color_mode", 3) or 3)
    if mode == 3:                       # RGB
        return 3
    if mode == 4:                       # CMYK
        return 4
    return _COLOR_CHANNELS.get(mode, 1)


# ---------------------------------------------------------------- 路径
def _norm(v, span):
    """PSD 路径坐标是相对画布归一化的 [-16,16] 定点数（[0,1] 表示整幅）。"""
    span = float(span) or 1.0
    return float(v) / span


def _knots(path, width, height):
    anchors = path.get("anchors") or []
    closed = bool(path.get("closed"))
    kls = ClosedKnotLinked if closed else OpenKnotLinked
    out = []
    for a in anchors:
        x = float(a.get("x", 0.0))
        y = float(a.get("y", 0.0))
        hin = a.get("hin") or (x, y)
        hout = a.get("hout") or (x, y)
        out.append(
            kls(
                preceding=(_norm(hin[1], height), _norm(hin[0], width)),
                anchor=(_norm(y, height), _norm(x, width)),
                leaving=(_norm(hout[1], height), _norm(hout[0], width)),
            )
        )
    return out, closed


def encode_path(path, width, height):
    """把我们的路径 dict 编成 8BIM 路径记录的字节。"""
    items = [PathFillRule()]
    knots, closed = _knots(path, width, height)
    if len(knots) >= 2:
        items.append((ClosedPath if closed else OpenPath)(items=knots))
    buf = io.BytesIO()
    Path(items).write(buf)
    return buf.getvalue()


def decode_path(data, width, height):
    """把路径资源的字节解成 [{anchors, closed}] 列表（一个资源可含多个子路径）。"""
    result = []
    try:
        items = Path.read(io.BytesIO(data))
    except Exception:
        return result
    for item in items:
        if not isinstance(item, (ClosedPath, OpenPath)):
            continue
        closed = isinstance(item, ClosedPath)
        anchors = []
        for k in item:
            ay, ax = k.anchor
            py, px = k.preceding
            ly, lx = k.leaving
            anchors.append(
                {
                    "x": float(ax) * width,
                    "y": float(ay) * height,
                    "hin": (float(px) * width, float(py) * height),
                    "hout": (float(lx) * width, float(ly) * height),
                }
            )
        if len(anchors) >= 2:
            result.append({"anchors": anchors, "closed": closed})
    return result


def _drop_paths(res):
    for key in list(res.keys()):
        k = int(getattr(key, "value", key))
        if k == WORK_PATH_KEY or PATH_BASE <= k <= PATH_LAST:
            del res[key]


def attach_paths(psd, tab):
    """保存前把 tab 里的路径写进 psd 的图像资源块。"""
    res = psd._record.image_resources
    _drop_paths(res)
    paths = list(getattr(tab, "_tk_paths", []) or [])
    if not paths:
        return
    sel = getattr(tab, "_path_sel", None)
    width, height = psd.width, psd.height
    for i, p in enumerate(paths):
        if PATH_BASE + i > PATH_LAST:
            break
        try:
            data = encode_path(p, width, height)
        except Exception:
            continue
        if not data:
            continue
        res[PATH_BASE + i] = ImageResource(
            key=PATH_BASE + i, name="Path %d" % (i + 1), data=data
        )
        if i == sel:                       # PS 的工作路径
            res[WORK_PATH_KEY] = ImageResource(
                key=WORK_PATH_KEY, name="", data=data
            )
    keep = _read_names(res)
    keep["path"] = [str(p.get("name") or ("路径 %d" % (i + 1))) for i, p in enumerate(paths)]
    _write_names(res, keep)


def read_paths(psd):
    """从 psd 资源里解出路径列表 [(name, pathdict)]。"""
    res = psd._record.image_resources
    names = _read_names(res).get("path") or []
    width, height = psd.width, psd.height
    out = []
    for key in range(PATH_BASE, PATH_LAST + 1):
        item = res.get(key)
        if item is None:
            continue
        for j, p in enumerate(decode_path(item.data, width, height)):
            idx = len(out)
            name = names[idx] if idx < len(names) else ""
            if not name:
                name = "路径 %d" % (idx + 1)
            if j:                                   # 一个资源里多个子路径
                name = "%s-%d" % (name, j + 1)
            p["name"] = name
            out.append(p)
    if not out:                                    # 只有工作路径
        item = res.get(WORK_PATH_KEY)
        if item is not None:
            for j, p in enumerate(decode_path(item.data, width, height)):
                p["name"] = "工作路径" if not j else "工作路径-%d" % (j + 1)
                out.append(p)
    return out


# ---------------------------------------------------------------- 名字
def _read_names(res):
    item = res.get(NAME_RES)
    if item is not None:
        try:
            return json.loads(bytes(item.data).decode("utf-8"))
        except Exception:
            pass
    out = {}
    item = res.get(1045)                 # PS 自己的 Alpha 通道名
    if item is not None:
        data = item.data
        try:
            names = list(data) if hasattr(data, "__iter__") and not isinstance(data, (bytes, bytearray)) else []
            if names:
                out["sel"] = [str(n) for n in names]
        except Exception:
            pass
    return out


def _write_names(res, mapping):
    try:
        data = json.dumps(mapping, ensure_ascii=False).encode("utf-8")
    except Exception:
        return
    res[NAME_RES] = ImageResource(key=NAME_RES, name="Photoforge", data=data)


# ---------------------------------------------------------------- 选区（Alpha 通道）
def _mask_plane(mask, width, height):
    """bool 掩膜 -> 8bit 灰度通道字节（行优先）。"""
    import numpy as np

    arr = np.asarray(mask)
    if arr.ndim != 2:
        return None
    out = np.zeros((height, width), dtype=np.uint8)
    h = min(height, arr.shape[0])
    w = min(width, arr.shape[1])
    if h and w:
        sub = arr[:h, :w]
        out[:h, :w] = np.where(sub, 255, 0).astype("uint8")
    return out.tobytes()


def _merged_planes(rec, psd, color):
    """取合并图像的 color 个通道平面；优先用 psd 现算，避免写坏的分段。"""
    if psd is not None:
        try:
            comp = psd.composite(force=True)
            if comp is not None:
                img = comp.convert("RGB") if comp.mode != "RGB" else comp
                return [img.getchannel(i).tobytes() for i in range(color)]
        except Exception:
            pass
    try:
        return list(rec.image_data.get_data(rec.header)[:color])
    except Exception:
        return None


def write_alphas(path, tab, psd=None):
    """保存后再处理：把存储选区写成额外 Alpha 通道（PS 兼容）。"""
    masks = list((getattr(tab, "saved_sels", None) or {}).values())
    names = list((getattr(tab, "saved_sels", None) or {}).keys())
    with open(path, "rb") as f:
        rec = PSD.read(f)
    hdr = rec.header
    width, height = hdr.width, hdr.height
    if int(getattr(hdr, "depth", 8) or 8) != 8:
        return                        # 只处理 8 位文档
    color = _color_count(hdr)
    planes = _merged_planes(rec, psd, color)
    if planes is None:
        return
    planes = list(planes)
    extra_names = []
    for m in masks:
        plane = _mask_plane(m, width, height)
        if plane is None:
            continue
        planes.append(plane)
        idx = len(extra_names) + 1
        extra_names.append(names[idx - 1] if idx - 1 < len(names) else "Alpha %d" % idx)
    hdr.channels = len(planes)
    rec.image_data.set_data(planes, hdr)
    keep = _read_names(rec.image_resources)
    keep["sel"] = extra_names
    _write_names(rec.image_resources, keep)
    try:                                  # PS 认的 Alpha 通道名（unicode 资源 1045）
        names_obj = AlphaNamesUnicode([n for n in extra_names])
        rec.image_resources[1045] = ImageResource(
            key=1045, name="", data=names_obj
        )
        ids = AlphaIdentifiers([0x100000000 - (i + 1) for i in range(len(extra_names))])
        rec.image_resources[1053] = ImageResource(
            key=1053, name="", data=ids
        )
    except Exception:
        pass
    with open(path, "wb") as f:
        rec.write(f)


def read_alphas(psd):
    """从合并图像数据里读出额外通道，返回 [(name, 8bit numpy 数组)]。"""
    rec = psd._record
    hdr = rec.header
    if int(getattr(hdr, "depth", 8) or 8) != 8:
        return []
    color = _color_count(hdr)
    try:
        planes = rec.image_data.get_data(hdr)
    except Exception:
        return []
    extra = planes[color:]
    names = _read_names(rec.image_resources).get("sel") or []
    out = []
    import numpy as np

    for i, plane in enumerate(extra):
        try:
            arr = np.frombuffer(plane, dtype="uint8")
            arr = arr.reshape((hdr.height, hdr.width))
        except Exception:
            continue
        name = names[i] if i < len(names) and names[i] else "Alpha %d" % (i + 1)
        out.append((name, arr > 127))
    return out


# ---------------------------------------------------------------- 入口
def load_into(tab, psd):
    """打开文档后把文件里的路径 / 选区搬进 tab。"""
    got = {}
    paths = read_paths(psd)
    if paths:
        got["paths"] = paths
    alphas = read_alphas(psd)
    if alphas:
        got["sels"] = alphas
    if not got:
        return got
    if paths:
        tab._tk_paths = paths
        tab._path_sel = 0 if paths else None
    for name, mask in alphas:
        if not hasattr(tab, "saved_sels"):
            tab.saved_sels = {}
        tab.saved_sels[name] = mask
    return got
