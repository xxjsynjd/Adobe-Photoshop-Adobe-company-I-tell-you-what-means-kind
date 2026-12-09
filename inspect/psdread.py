#!/usr/bin/env python3
"""psdread —— 读取 PSD/PSB 的画布与图层结构（iPad/Termux 版 PS 的第一步）

用法：
  psdread.py doc.psd                 # 树形结构
  psdread.py doc.psd --json          # 结构化输出
  psdread.py doc.psd --flat          # 扁平列表（带完整路径）
  psdread.py doc.psd --sizes         # 只报尺寸
  psdread.py doc.psd --csv out.csv   # 导出图层表
  psdread.py doc.psd --thumb outdir  # 导出合成图与各图层 PNG
"""
import argparse, csv, json, logging, os, sys

logging.getLogger("psd_tools").setLevel(logging.CRITICAL)

try:
    from psd_tools import PSDImage
except ImportError:
    sys.exit("缺少 psd-tools：pip install --no-index --find-links ~/PSD-Tools psd-tools")

COLOR_MODES = {0: "Bitmap", 1: "Grayscale", 2: "Indexed", 3: "RGB", 4: "CMYK",
               7: "Multichannel", 8: "Duotone", 9: "Lab"}
DOC_KINDS = {1: "PSD", 2: "PSB"}


def blend_name(layer):
    b = getattr(layer, "blend_mode", None)
    if b is None:
        return "normal"
    return str(getattr(b, "name", b)).split(".")[-1].lower()


def flag(layer, name):
    """psd-tools 里 has_mask / has_vector_mask 等是方法，直接 getattr 会拿到真值函数。"""
    v = getattr(layer, name, None)
    if callable(v):
        try:
            return bool(v())
        except Exception:
            return False
    return bool(v)


def bbox_of(layer):
    b = getattr(layer, "bbox", None)
    return tuple(int(v) for v in b) if b else None


def layer_dict(layer):
    b = bbox_of(layer)
    d = {
        "name": layer.name,
        "kind": layer.kind,
        "visible": flag(layer, "visible"),
        "opacity": int(getattr(layer, "opacity", 255)),
        "blend": blend_name(layer),
        "bbox": list(b) if b else None,
        "size": [b[2] - b[0], b[3] - b[1]] if b else None,
        "offset": [b[0], b[1]] if b else None,
        "layer_id": getattr(layer, "layer_id", None),
        "clipping": flag(layer, "clipping_layer"),
        "has_mask": flag(layer, "has_mask"),
        "has_vector_mask": flag(layer, "has_vector_mask"),
        "effects": [type(e).__name__ for e in (getattr(layer, "effects", None) or [])],
        "text": None,
        "children": [],
    }
    if layer.kind == "type":
        t = getattr(layer, "text", None)
        if isinstance(t, str):
            d["text"] = " ".join(t.split())[:80]
    if layer.is_group():
        d["children"] = [layer_dict(c) for c in layer]
    return d


def flatten(nodes, prefix=""):
    for n in nodes:
        path = f"{prefix}/{n['name']}" if prefix else n["name"]
        yield n, path
        yield from flatten(n.get("children", []), path)


def load(path):
    psd = PSDImage.open(path)
    info = {
        "file": os.path.abspath(path),
        "bytes": os.path.getsize(path),
        "kind": DOC_KINDS.get(psd.version, f"ver{psd.version}"),
        "width": psd.width,
        "height": psd.height,
        "depth": psd.depth,
        "color_mode": COLOR_MODES.get(int(psd.color_mode), str(psd.color_mode)),
        "channels": psd.channels,
        "layers": [layer_dict(l) for l in psd],
    }
    return psd, info


def count(nodes):
    by_kind, total, visible = {}, 0, 0
    for n, _ in flatten(nodes):
        total += 1
        by_kind[n["kind"]] = by_kind.get(n["kind"], 0) + 1
        if n["visible"]:
            visible += 1
    return total, visible, by_kind


def human(n):
    for u in ("B", "KB", "MB", "GB"):
        if n < 1024 or u == "GB":
            return f"{n:.1f}{u}" if u != "B" else f"{n}B"
        n /= 1024


def print_tree(nodes, info):
    total, visible, by_kind = count(nodes)
    doc = f"{info['width']}×{info['height']}  {info['color_mode']}/{info['depth']}bit  {info['channels']}ch"
    print(f"文件  {os.path.basename(info['file'])}  ({human(info['bytes'])}, {info['kind']})")
    print(f"画布  {doc}")
    top = len(nodes)
    print(f"图层  顶层 {top} / 全部 {total}（可见 {visible}）：" + "、".join(f"{k} {v}" for k, v in sorted(by_kind.items())))

    def walk(items, prefix=""):
        for i, n in enumerate(items):
            last = i == len(items) - 1
            mark = "└─" if last else "├─"
            size = f"{n['size'][0]}×{n['size'][1]}" if n["size"] else "—"
            off = f"@{n['offset'][0]},{n['offset'][1]}" if n["offset"] else ""
            flags = []
            if not n["visible"]:
                flags.append("隐藏")
            if n["opacity"] < 255:
                flags.append(f"不透明度{n['opacity']*100//255}%")
            if n["blend"] != "normal":
                flags.append(n["blend"])
            if n["clipping"]:
                flags.append("剪贴蒙版")
            if n["has_mask"]:
                flags.append("蒙版")
            if n["has_vector_mask"]:
                flags.append("矢量蒙版")
            if n["effects"]:
                flags.append("+" + "/".join(n["effects"]))
            tag = ("  " + " ".join(flags)) if flags else ""
            txt = f"  「{n['text']}」" if n["text"] else ""
            print(f"{prefix}{mark}[{n['kind']}]{n['name']!r} {size} {off}{tag}{txt}")
            if n["children"]:
                walk(n["children"], prefix + ("   " if last else "│  "))

    walk(nodes)


def export_thumbs(psd, outdir):
    os.makedirs(outdir, exist_ok=True)
    comp = psd.composite()
    if comp is not None:
        p = os.path.join(outdir, "_composite.png")
        comp.save(p)
        print(f"合成图 {p} {comp.size[0]}×{comp.size[1]}")
    ok = fail = 0
    for n, _ in flatten([layer_dict(l) for l in psd]):
        pass
    def dump(layer, prefix=""):
        nonlocal ok, fail
        name = "".join(ch if ch.isalnum() or ch in "._-" else "_" for ch in layer.name)[:60] or "layer"
        try:
            img = layer.topil()
            if img is None:
                raise ValueError("无像素")
            path = os.path.join(outdir, f"{prefix}{name}.png")
            img.save(path)
            ok += 1
            print(f"  图层 {path} {img.size[0]}×{img.size[1]}")
        except Exception as e:
            fail += 1
            print(f"  跳过 {layer.name!r}: {e}")
        if layer.is_group():
            for c in layer:
                dump(c, prefix + name + "__")
    for l in psd:
        dump(l)
    print(f"导出完成：{ok} 成功，{fail} 跳过")


def main():
    ap = argparse.ArgumentParser(description="读取 PSD/PSB 的画布与图层结构")
    ap.add_argument("path")
    ap.add_argument("--json", action="store_true", help="输出 JSON")
    ap.add_argument("--flat", action="store_true", help="扁平列表")
    ap.add_argument("--sizes", action="store_true", help="只输出尺寸信息")
    ap.add_argument("--csv", metavar="FILE", help="导出 CSV 图层表")
    ap.add_argument("--thumb", metavar="DIR", help="导出合成图与图层 PNG")
    ap.add_argument("-v", "--verbose", action="store_true", help="显示 psd-tools 解析警告")
    a = ap.parse_args()

    if a.verbose:
        logging.getLogger("psd_tools").setLevel(logging.WARNING)

    psd, info = load(a.path)

    if a.json:
        print(json.dumps(info, ensure_ascii=False, indent=2))
    elif a.flat:
        total, visible, by_kind = count(info["layers"])
        print(f"{os.path.basename(info['file'])} {info['width']}×{info['height']} {info['color_mode']}/{info['depth']} 图层{total}")
        for n, path in flatten(info["layers"]):
            size = f"{n['size'][0]}×{n['size'][1]}" if n["size"] else "—"
            print(f"{path}\t{n['kind']}\t{size}\t{'显示' if n['visible'] else '隐藏'}\t{n['opacity']}")
    elif a.sizes:
        print(f"{os.path.basename(info['file'])}: 画布 {info['width']}×{info['height']} {info['color_mode']}/{info['depth']}bit")
        for n, path in flatten(info["layers"]):
            size = f"{n['size'][0]}×{n['size'][1]}" if n["size"] else "空"
            print(f"  {path}  {size}")
    elif a.csv:
        with open(a.csv, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["路径", "类型", "宽", "高", "左", "上", "不透明度", "混合", "可见", "剪贴蒙版", "蒙版", "效果", "文字"])
            for n, path in flatten(info["layers"]):
                b = n["bbox"] or [None] * 4
                w.writerow([path, n["kind"], n["size"][0] if n["size"] else "", n["size"][1] if n["size"] else "",
                            b[0], b[1], n["opacity"], n["blend"], int(n["visible"]), int(n["clipping"]),
                            int(n["has_mask"]), "/".join(n["effects"]), n["text"] or ""])
        print(f"已写入 {a.csv}")
    else:
        print_tree(info["layers"], info)

    if a.thumb:
        export_thumbs(psd, a.thumb)


if __name__ == "__main__":
    main()
