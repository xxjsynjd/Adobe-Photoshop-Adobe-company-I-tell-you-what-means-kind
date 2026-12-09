"""ABR 解析器测试：自己按 v6/v7/v10/v2 三种布局写样本，再读回来比对像素。"""
import os
import struct
import tempfile

import numpy as np
from PIL import Image

import abrread as AR

TMP = os.environ.get("TMPDIR", tempfile.gettempdir())


# ---------------------------------------------------------------- 写样本

def _mask(w, h):
    """测试用笔尖：中心实心圆 + 外圈渐隐 + 左上角一个方块，便于判断方向。"""
    yy, xx = np.mgrid[0:h, 0:w]
    cx, cy, R = (w - 1) / 2.0, (h - 1) / 2.0, min(w, h) / 2.0
    r = np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2)
    a = np.clip(1.0 - r / R, 0, 1)
    a[:h // 3, :w // 3] = 1.0          # 左上角方块：验证没有上下/左右翻转
    return a.astype(np.float32)


def _packbits(row):
    """最朴素的 PackBits 编码：全字面量。"""
    out = bytearray()
    n = len(row)
    i = 0
    while i < n:
        chunk = min(128, n - i)
        out.append(chunk - 1)
        out += bytes(row[i:i + chunk])
        i += chunk
    return bytes(out)


def _pixels(mask, compress):
    inv = np.clip(np.rint((1.0 - mask) * 255), 0, 255).astype(np.uint8)
    h, w = inv.shape
    if not compress:
        return inv.tobytes()
    out = bytearray()
    for y in range(h):
        enc = _packbits(inv[y].tobytes())
        out += struct.pack(">H", len(enc)) + enc     # 长度与数据逐行交错
    return bytes(out)


def _entry_body(mask, sub, compress, layout):
    w, h = mask.shape[1], mask.shape[0]
    head = b""
    if layout == "v6":
        head = b"0" * 37
        head += b"\x00" * (10 if sub == 1 else 264)
    elif layout == "v10":
        head = b"0" * 36
    body = head + struct.pack(">iiii", 0, 0, h, w) + struct.pack(">H", 8) + bytes([compress])
    return body + _pixels(mask, compress)


def write_abr(path, masks, version=6, sub=2, compress=False, layout="v6", sig=True):
    blobs = []
    for m in masks:
        body = _entry_body(m, sub, compress, layout)
        blobs.append(struct.pack(">I", len(body)) + body)
        pad = (4 - len(body) % 4) % 4
        blobs.append(b"\x00" * pad)
    payload = b"".join(blobs)

    out = b""
    if sig:
        out += b"8BPS"
    out += struct.pack(">HH", version, sub)
    if version in (6, 7, 10):
        out += b"8BIM" + b"samp" + struct.pack(">I", len(payload)) + payload
        pad = (4 - len(payload) % 4) % 4
        out += b"\x00" * pad
    with open(path, "wb") as f:
        f.write(out)
    return path


def write_abr_v2(path, masks, compress=False):
    out = struct.pack(">HH", 2, 0) + struct.pack(">H", len(masks))
    for m in masks:
        name = "画笔A".encode("utf-16-be")
        body = (b"\x00" * 6 + struct.pack(">I", len(name) // 2) + name + b"\x00" * 9)
        w, h = m.shape[1], m.shape[0]
        body += struct.pack(">iiii", 0, 0, h, w) + struct.pack(">H", 8) + bytes([compress])
        body += _pixels(m, compress)
        out += struct.pack(">H", 2) + struct.pack(">I", len(body)) + body
    with open(path, "wb") as f:
        f.write(out)
    return path


# ---------------------------------------------------------------- 测试

def cmp(name, got, want):
    ok = got.shape == want.shape and np.abs(got - want).max() < 0.02
    print(("  OK  " if ok else "  FAIL") +
          f" {name:<28} {got.shape} 最大误差 {np.abs(got - want).max():.4f}")
    return ok


def main():
    masks = [_mask(63, 63), _mask(31, 96)]
    bad = 0
    cases = [
        ("v6 sub=2 RAW", dict(version=6, sub=2, compress=False, layout="v6", sig=True)),
        ("v6 sub=2 RLE", dict(version=6, sub=2, compress=True, layout="v6", sig=True)),
        ("v6 sub=1 RLE", dict(version=6, sub=1, compress=True, layout="v6", sig=False)),
        ("v7 sub=2 RAW", dict(version=7, sub=2, compress=False, layout="v6", sig=True)),
        ("v10 GUID RAW", dict(version=10, sub=0, compress=False, layout="v10", sig=True)),
        ("v10 GUID RLE", dict(version=10, sub=0, compress=True, layout="v10", sig=False)),
    ]
    for label, kw in cases:
        p = os.path.join(TMP, "t_%s.abr" % label.replace(" ", "_").replace("=", ""))
        write_abr(p, masks, **kw)
        try:
            recs = AR.load(p)
            ok = len(recs) == len(masks)
            for i, (r, m) in enumerate(zip(recs, masks)):
                ok = cmp(f"{label} #{i}", r["tip"], m) and ok
            bad += 0 if ok else 1
        except Exception as e:
            print(f"  FAIL {label} 异常 {type(e).__name__}: {e}")
            bad += 1

    p = os.path.join(TMP, "t_v2.abr")
    write_abr_v2(p, masks[:1], compress=False)
    try:
        recs = AR.load(p)
        ok = len(recs) == 1 and cmp("v2 legacy", recs[0]["tip"], masks[0])
        print(f"      名字={recs[0]['name']!r}" if recs else "      空")
        bad += 0 if ok else 1
    except Exception as e:
        print(f"  FAIL v2 legacy 异常 {type(e).__name__}: {e}")
        bad += 1

    # 预设持久化
    try:
        p2 = os.path.join(TMP, "brushes.npz")
        presets = [AR.to_preset(AR.load(os.path.join(TMP, "t_v6_sub2_RAW.abr"))[0])]
        AR.save_presets(presets, p2)
        back = AR.load_presets(p2)
        ok = back and back[0]["name"] == presets[0]["name"] and \
            np.abs(back[0]["tip"] - presets[0]["tip"]).max() < 1e-6
        print("  OK   预设持久化" if ok else "  FAIL 预设持久化")
        bad += 0 if ok else 1
    except Exception as e:
        print(f"  FAIL 预设持久化 {type(e).__name__}: {e}")
        bad += 1

    # 缩略图
    try:
        im = AR.preview_png(AR.load(os.path.join(TMP, "t_v6_sub2_RAW.abr"))[0], 96)
        print(f"  OK   缩略图 {im.size}")
    except Exception as e:
        print(f"  FAIL 缩略图 {type(e).__name__}: {e}")
        bad += 1

    print("\n失败项：", bad if bad else "无")


if __name__ == "__main__":
    main()
