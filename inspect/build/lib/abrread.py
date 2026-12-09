"""ABR（Photoshop 画笔集）解析器。

支持三种在真实文件里出现过的布局：
  * v1 / v2（PS 6 以前的顺序式布局）
  * v6 / 7（8BIM + samp 块，PS6~CC2017 主流）
  * v10（PS CC 2018+，samp 块里每支笔刷以 36 字符 GUID 开头）

笔尖一律解成 float32 的 alpha 掩膜（0..1），ABR 里存的是反相灰度（255=不画）。
"""
import os
import struct

MAGIC = b"8BPS"
PAD = lambda n: (4 - (n % 4)) % 4


class AbrError(Exception):
    pass


def _u16(b, o):
    return struct.unpack_from(">H", b, o)[0]


def _s16(b, o):
    return struct.unpack_from(">h", b, o)[0]


def _u32(b, o):
    return struct.unpack_from(">I", b, o)[0]


def _s32(b, o):
    return struct.unpack_from(">i", b, o)[0]


# ---------------------------------------------------------------- PackBits

def _packbits_row(buf, n):
    """解一行 ABR 的 PackBits 数据，返回长度 n 的 bytearray（超出裁掉、不足补 0）。"""
    out = bytearray()
    i = 0
    ln = len(buf)
    while i < ln and len(out) < n:
        v = buf[i]
        i += 1
        if v >= 128:
            v -= 256
        if v < 0:
            if v == -128:          # nop
                continue
            cnt = -v + 1
            if i >= ln:
                break
            out.extend(bytes([buf[i]]) * cnt)
            i += 1
        else:
            cnt = v + 1
            out.extend(buf[i:i + cnt])
            i += cnt
    if len(out) < n:
        out.extend(b"\x00" * (n - len(out)))
    return out[:n]


def _decode_pixels(body, off, w, h, depth, compression):
    """从 off 开始取像素；返回 (mask float32 h×w, 结束偏移)。"""
    nbytes = w * h * (depth // 8)
    if compression == 0:
        raw = body[off:off + nbytes]
        if len(raw) < nbytes:
            raise AbrError(f"原始像素不足：要 {nbytes} 只有 {len(raw)}")
        end = off + nbytes
    else:
        end = off
        for _ in range(h):          # 每行一个 u16 压缩长度
            if end + 2 > len(body):
                raise AbrError("行长度表截断")
            end += 2 + _u16(body, end)
        if end > len(body):
            raise AbrError("压缩数据越界")
        # 重新走一遍解压
        p = off
        rows = []
        for _ in range(h):
            clen = _u16(body, p)
            p += 2
            rows.append(_packbits_row(body[p:p + clen], w * (depth // 8)))
            p += clen
        raw = b"".join(bytes(r) for r in rows)

    if depth == 8:
        arr = _np_from(raw, w, h, ">u1")
    elif depth == 16:
        arr = _np_from(raw, w, h, ">u2")
    elif depth == 1:
        arr = _np_from(raw, w, h, ">u1")
    else:
        raise AbrError(f"不支持的笔尖深度 {depth}")
    mask = (1.0 - arr).astype("float32")     # ABR 是反相的
    return mask, end


def _np_from(raw, w, h, dtype):
    import numpy as np
    arr = np.frombuffer(raw, dtype=dtype)[:w * h].reshape(h, w).astype("float32")
    return arr / (65535.0 if dtype == ">u2" else 255.0)


# ---------------------------------------------------------------- 单支笔刷

def _parse_entry(body, subversion, idx, fallback_name):
    """在一个 brush entry 的 body 里试几种已知布局，成功即返回 dict。"""
    tries = []
    if subversion == 1:
        tries.append(("v6.1", 37, 10))
    tries.append(("v6.2", 37, 264))
    tries.append(("v10-guid", 36, 0))
    tries.append(("v10-bin", 16, 0))
    tries.append(("bare", 0, 0))

    errs = []
    for tag, skip1, skip2 in tries:
        off = skip1 + skip2
        if off + 19 > len(body):
            continue
        try:
            top, left, bottom, right = (_s32(body, off), _s32(body, off + 4),
                                        _s32(body, off + 8), _s32(body, off + 12))
            depth = _u16(body, off + 16)
            comp = body[off + 18]
            w, h = right - left, bottom - top
            if not (1 <= w <= 16384 and 1 <= h <= 16384):
                errs.append(f"{tag}: 外接框不合理 {w}×{h}")
                continue
            if depth not in (8, 16):
                errs.append(f"{tag}: 深度 {depth}")
                continue
            if comp not in (0, 1):
                errs.append(f"{tag}: 压缩标记 {comp}")
                continue
            mask, _end = _decode_pixels(body, off + 19, w, h, depth, comp)
            if float(mask.max()) <= 0.0 and float(mask.min()) >= 1.0:
                errs.append(f"{tag}: 掩膜全空")
                continue
            return {"name": fallback_name, "w": w, "h": h, "spacing": 25,
                    "tip": mask, "layout": tag}
        except Exception as e:
            errs.append(f"{tag}: {type(e).__name__} {e}")
    return None


def _parse_v12(body, version, idx, fallback_name):
    """v1/v2 的顺序式笔刷：type/size 之后是 6 字节杂项 (+ 名字) + 9 字节 + rect。"""
    p = 6
    name = fallback_name
    if version == 2:
        try:
            ln = _u32(body, p)
            p += 4
            nm = body[p:p + ln * 2].decode("utf-16-be", "replace").rstrip("\x00")
            p += ln * 2
            if nm.strip():
                name = nm.strip()
        except Exception:
            pass
    p += 9
    top, left, bottom, right = (_s32(body, p), _s32(body, p + 4),
                                _s32(body, p + 8), _s32(body, p + 12))
    depth = _u16(body, p + 16)
    comp = body[p + 18]
    w, h = right - left, bottom - top
    if not (1 <= w <= 16384 and 1 <= h <= 16384):
        raise AbrError(f"v{version} 外接框不合理 {w}×{h}")
    mask, _end = _decode_pixels(body, p + 19, w, h, depth, comp)
    return {"name": name, "w": w, "h": h, "spacing": 25, "tip": mask, "layout": f"v{version}"}


def _iter_samp(data, start, end, subversion, count_hint=None):
    """遍历 samp 块：每项 4 字节长度 + body。"""
    pos = start
    out = []
    idx = 0
    while pos + 4 <= end and len(out) < (count_hint or 1 << 20):
        try:
            ln = _u32(data, pos)
        except Exception:
            break
        if ln <= 0 or pos + 4 + ln > end + 4:
            break
        body = data[pos + 4: pos + 4 + ln]
        idx += 1
        r = _parse_entry(body, subversion, idx, "")
        if r:
            out.append(r)
        pos = pos + 4 + ln + PAD(ln)
    return out


# ---------------------------------------------------------------- 名字（desc）

def _read_uni(data, p):
    """u32 长度 + UTF-16BE 字符串 -> (text, 新偏移)。"""
    ln = _u32(data, p)
    raw = data[p + 4:p + 4 + ln * 2]
    return raw.decode("utf-16-be", "replace"), p + 4 + ln * 2


def _desc_names(data, start, end):
    """best-effort 从 8BIMdesc 里抽笔刷名字：收集描述符里的 TEXT 项。"""
    names = []
    try:
        p = start
        _ver = _u32(data, p)            # 16
        p += 4
        _cls, p = _read_uni(data, p)    # 顶层 classID
        count = _u32(data, p)
        p += 4
        names = _desc_walk(data, p, count, end)
    except Exception:
        return names
    return names


def _desc_walk(data, p, count, end):
    """解析 count 个描述符条目，返回 (TEXT 列表, 新偏移)。"""
    out = []
    for _ in range(min(count, 4096)):
        _cls, p = _read_uni(data, p)
        ln = _u32(data, p)              # keyID（4 字符 ascii）
        p += 4 + ln
        typ = data[p:p + 4]
        p += 4
        if typ == b"TEXT":
            ln = _u32(data, p)
            out.append(data[p + 4:p + 4 + ln].decode("utf-8", "replace"))
            p += 4 + ln
        elif typ == b"VlLs":
            n = _u32(data, p)
            p += 4
            for _i in range(n):
                itype = data[p:p + 4]
                p += 4
                if itype == b"Objc":
                    _c, p = _read_uni(data, p)
                    n2 = _u32(data, p)
                    p += 4
                    sub, p = _desc_walk(data, p, n2, end)
                    out.extend(sub)
                else:
                    p = _skip_desc_value(data, p, itype, end)
                    if p < 0 or p > end:
                        return out, p
        else:
            p = _skip_desc_value(data, p, typ, end)
            if p < 0 or p > end:
                return out, p
    return out, p


def _skip_desc_value(data, p, typ, end=None):
    """跳过不属于我们的描述符值；返回新偏移（-1 表示失败）。"""
    try:
        if typ in (b"long", b"comp", b"doub", b"UnFl"):
            return p + 8
        if typ == b"bool":
            return p + 1
        if typ in (b"type", b"GlbC", b"Clss"):
            ln = _u32(data, p)
            return p + 4 + ln + PAD_STR(ln)
        if typ == b"enum":
            p2 = _skip_desc_value(data, p, b"type", end)
            return _skip_desc_value(data, p2, b"type", end)
        if typ == b"UntF":
            p += 4
            ln = _u32(data, p)
            return p + 4 + ln + PAD_STR(ln)
        if typ == b"TEXT":
            ln = _u32(data, p)
            return p + 4 + ln
        if typ == b"tdta":
            ln = _u32(data, p)
            return p + 4 + ln
        if typ == b"alis":
            ln = _u32(data, p)
            return p + 4 + ln
        if typ == b"ObAr":
            p += 8
            n = _u32(data, p)
            return p + 4 + n * 16
        if typ == b"VlLs":
            n = _u32(data, p)
            p += 4
            for _ in range(n):
                sub = data[p:p + 4]
                p += 4
                p = _skip_desc_value(data, p, sub, end)
                if p < 0 or (end is not None and p > end):
                    return -1
            return p
        if typ == b"Objc":
            _c, p = _read_uni(data, p)
            n = _u32(data, p)
            p += 4
            for _ in range(n):
                _cc, p = _read_uni(data, p)
                ln = _u32(data, p)
                p += 4 + ln
                t2 = data[p:p + 4]
                p += 4
                p = _skip_desc_value(data, p, t2, end)
                if p < 0 or (end is not None and p > end):
                    return -1
            return p
    except Exception:
        return -1
    return -1


def PAD_STR(n):
    return 0 if n % 4 == 0 else 4 - (n % 4)


# ---------------------------------------------------------------- 入口

def parse(data, filename="brush.abr", want_names=True):
    if len(data) < 8:
        raise AbrError("文件太小")
    pos = 0
    if data[:4] == MAGIC:                # 有的写入器带签名
        pos = 4
    version = _u16(data, pos)
    sub = _u16(data, pos + 2)
    pos += 4
    out = []

    if version in (1, 2):
        count = _u16(data, pos)
        pos += 2
        for i in range(count):
            if pos + 6 > len(data):
                break
            btype = _u16(data, pos)
            size = _u32(data, pos + 2)
            body = data[pos + 6:pos + 6 + size]
            if btype == 2:
                try:
                    out.append(_parse_v12(body, version, i + 1, ""))
                except Exception:
                    pass
            pos = pos + 6 + size
    elif version in (6, 7, 10):
        names = []
        samp = None
        while pos + 12 <= len(data):
            if data[pos:pos + 4] != b"8BIM":
                nxt = data.find(b"8BIM", pos + 1)
                if nxt < 0:
                    break
                pos = nxt
                continue
            key = data[pos + 4:pos + 8]
            size = _u32(data, pos + 8)
            start, end = pos + 12, pos + 12 + size
            if key == b"samp" and samp is None:
                samp = (start, min(end, len(data)))
            elif key == b"desc" and want_names:
                names = _desc_names(data, start, min(end, len(data)))
            pos = start + size + PAD(size)
        if samp:
            out = _iter_samp(data, samp[0], samp[1], sub)
            # 名字对齐：desc 里的 Nm 通常就是笔刷顺序
            if names and len(names) == len(out):
                for r, n in zip(out, names):
                    if n.strip():
                        r["name"] = n.strip()
    else:
        raise AbrError(f"未知 ABR 版本 {version}.{sub}")

    res = []
    for i, r in enumerate(out):
        if r["name"].strip() in ("", "画笔"):
            r["name"] = f"{os.path.splitext(os.path.basename(filename))[0]}_{i + 1}"
        res.append(r)
    return res


def load(path, want_names=True):
    with open(path, "rb") as f:
        data = f.read()
    return parse(data, os.path.basename(path), want_names=want_names)


def to_preset(r, name=None):
    """ABR 结果 -> 工作台 studio.brushes 能吃的 dict。"""
    import numpy as np
    tip = r["tip"]
    return {"name": name or r["name"],
            "size": float(max(r["w"], r["h"])),
            "hardness": 1.0,
            "opacity": 1.0,
            "flow": 1.0,
            "spacing": float(r.get("spacing", 25)),
            "tip": tip,
            "ar": float(r["w"]) / float(r["h"]) if r["h"] else 1.0}


def preview_png(r, size=96):
    """给对话框做缩略图用。"""
    from PIL import Image
    import numpy as np
    m = (np.clip(r["tip"], 0, 1) * 255).astype(np.uint8)
    im = Image.fromarray(m, "L")
    im.thumbnail((size, size), Image.LANCZOS)
    return im


# ---------------------------------------------------------------- 预设持久化

def save_presets(brushes, path):
    """把带位图笔尖的预设存成 npz（json 元数据 + 每条掩膜一个数组）。"""
    import json
    import numpy as np
    meta, keys = [], []
    for i, b in enumerate(brushes):
        tip = b.get("tip")
        meta.append({k: b.get(k) for k in ("name", "size", "hardness", "opacity",
                                           "flow", "spacing", "ar")})
        if tip is not None:
            keys.append((i, np.asarray(tip, np.float32)))
    arrays = {"meta": np.array(json.dumps(meta, ensure_ascii=False))}
    for i, arr in keys:
        arrays["tip_%d" % i] = arr
    np.savez_compressed(path, **arrays)


def load_presets(path):
    import json
    import numpy as np
    z = np.load(path, allow_pickle=False)
    meta = json.loads(str(z["meta"]))
    out = []
    for i, m in enumerate(meta):
        k = "tip_%d" % i
        if k in z.files:
            m["tip"] = z[k]
        out.append(m)
    return out
