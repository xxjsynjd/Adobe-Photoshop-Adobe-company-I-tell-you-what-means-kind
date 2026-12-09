#!/usr/bin/env python3
"""PSDem —— Photoshop Design Document Effects Manager（滤镜安装器）

作用：把散落各地的滤镜 .py 装进统一目录，做契约校验，登记清单，能列、能查、能卸。

    python3 psdem.py install filter_xxx.py   # 装（可多个）
    python3 psdem.py list                    # 已装滤镜
    python3 psdem.py info 高斯模糊            # 看详情
    python3 psdem.py remove 高斯模糊          # 卸
    python3 psdem.py doctor                  # 体检目录与清单

安装目录：
    $PREFIX/lib/Adobe-Photoshop-OpenSource-Edition/PSDem/site-packages/
清单：
    .../site-packages/_psdem_manifest.json
"""
import argparse
import hashlib
import importlib.util
import json
import os
import shutil
import sys
import time

try:
    import psdplatform as _PLAT
    ROOT = _PLAT.plugin_root()
except Exception:
    PREFIX = os.environ.get("PREFIX", "/data/data/com.termux/files/usr")
    ROOT = os.path.join(PREFIX, "lib", "Adobe-Photoshop-OpenSource-Edition", "PSDem")
SITE = os.path.join(ROOT, "site-packages")
MANIFEST = os.path.join(SITE, "_psdem_manifest.json")

REQUIRED = ("NAME", "CATEGORY", "apply")


def ensure():
    os.makedirs(SITE, exist_ok=True)


def load_manifest():
    if not os.path.isfile(MANIFEST):
        return {"filters": [], "updated": None}
    try:
        with open(MANIFEST, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        return {"filters": [], "updated": None}
    data.setdefault("filters", [])
    return data


def save_manifest(data):
    data["updated"] = time.strftime("%Y-%m-%d %H:%M:%S")
    tmp = MANIFEST + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, MANIFEST)


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def probe(path):
    """把待装的滤镜先导入一次，验契约；返回 (info, 错误)。"""
    name = "_psdem_probe_" + str(abs(hash(path)))
    try:
        spec = importlib.util.spec_from_file_location(name, path)
        mod = importlib.util.module_from_spec(spec)
        sys.modules[name] = mod
        spec.loader.exec_module(mod)
    except Exception as e:
        return None, "导入失败：%s: %s" % (type(e).__name__, e)
    missing = [k for k in REQUIRED if not hasattr(mod, k)]
    if missing:
        return None, "缺少 " + "/".join(missing)
    if not callable(getattr(mod, "apply")):
        return None, "apply 不是函数"
    info = {
        "name": str(mod.NAME).strip(),
        "category": str(mod.CATEGORY).strip(),
        "version": str(getattr(mod, "VERSION", "1.0")),
        "author": str(getattr(mod, "AUTHOR", "PSDem")),
        "desc": str(getattr(mod, "DESCRIPTION", "")),
        "params": [p.get("key") for p in list(getattr(mod, "PARAMS", []) or [])
                   if isinstance(p, dict)],
        "file": os.path.basename(path),
    }
    if not info["name"]:
        return None, "NAME 是空的"
    return info, None


def cmd_install(args):
    ensure()
    data = load_manifest()
    by_file = {f["file"]: f for f in data["filters"]}
    ok = fail = 0
    for src in args.files:
        if not os.path.isfile(src):
            print("× 找不到 %s" % src)
            fail += 1
            continue
        info, err = probe(src)
        if err:
            print("× %s：%s" % (os.path.basename(src), err))
            fail += 1
            continue
        dst = os.path.join(SITE, info["file"])
        shutil.copyfile(src, dst)
        os.chmod(dst, 0o777)
        info.update({"sha256": sha256(dst), "installed": time.strftime("%Y-%m-%d %H:%M:%S"),
                     "source": os.path.abspath(src)})
        by_file[info["file"]] = info
        print("√ %-20s [%s] → %s" % (info["name"], info["category"], info["file"]))
        ok += 1
    data["filters"] = sorted(by_file.values(), key=lambda f: (f["category"], f["name"]))
    save_manifest(data)
    print("\n装入 %d 个，失败 %d 个。目录：%s" % (ok, fail, SITE))
    return 0 if fail == 0 else 1


def cmd_remove(args):
    data = load_manifest()
    keys = [k.strip() for k in args.keys]
    removed = 0
    keep = []
    for f in data["filters"]:
        if f["name"] in keys or f["file"] in keys:
            p = os.path.join(SITE, f["file"])
            if os.path.isfile(p):
                os.remove(p)
            print("－ 已卸 %s (%s)" % (f["name"], f["file"]))
            removed += 1
        else:
            keep.append(f)
    data["filters"] = keep
    save_manifest(data)
    if not removed:
        print("没找到匹配的滤镜：%s" % ", ".join(keys))
    return 0


def cmd_list(args):
    data = load_manifest()
    items = data["filters"]
    if not items:
        print("还没装滤镜。用：python3 psdem.py install 你的滤镜.py")
        return 0
    print("%-22s %-8s %-6s %s" % ("名称", "分类", "版本", "文件"))
    print("-" * 64)
    for f in items:
        print("%-22s %-8s %-6s %s" % (f["name"], f["category"], f["version"], f["file"]))
    print("\n共 %d 个；目录 %s" % (len(items), SITE))
    return 0


def cmd_info(args):
    data = load_manifest()
    for f in data["filters"]:
        if f["name"] == args.key or f["file"] == args.key:
            for k, v in f.items():
                if k == "params" and v:
                    print("%-10s %s" % (k, "、".join(v)))
                else:
                    print("%-10s %s" % (k, v))
            return 0
    print("没这个滤镜：%s" % args.key)
    return 1


def cmd_doctor(args):
    ensure()
    data = load_manifest()
    print("目录      %s" % SITE)
    print("清单      %s" % MANIFEST)
    print("磁盘文件  %d 个" % len([n for n in os.listdir(SITE) if n.endswith(".py")]))
    print("清单登记  %d 个" % len(data["filters"]))
    bad = 0
    files = [n for n in os.listdir(SITE) if n.endswith(".py") and not n.startswith("_")]
    for n in files:
        info, err = probe(os.path.join(SITE, n))
        if err:
            print("  × %-30s %s" % (n, err))
            bad += 1
        elif info["file"] not in {f["file"] for f in data["filters"]}:
            print("  ! %-30s 在目录里但没登记（重装一次即可）" % n)
    for f in data["filters"]:
        if not os.path.isfile(os.path.join(SITE, f["file"])):
            print("  ! %-30s 登记了但文件没了" % f["file"])
            bad += 1
        elif f.get("sha256"):
            now = sha256(os.path.join(SITE, f["file"]))
            if now != f["sha256"]:
                print("  ! %-30s 文件被改过（哈希不一致）" % f["file"])
    print("体检完成，问题 %d 处" % bad)
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="psdem", description="PSDem 滤镜安装器")
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("install", help="安装滤镜 .py（可多个）")
    p.add_argument("files", nargs="+")
    p.set_defaults(func=cmd_install)
    p = sub.add_parser("remove", help="按名称或文件名卸载")
    p.add_argument("keys", nargs="+")
    p.set_defaults(func=cmd_remove)
    p = sub.add_parser("list", help="列出已装滤镜")
    p.set_defaults(func=cmd_list)
    p = sub.add_parser("info", help="看单个滤镜详情")
    p.add_argument("key")
    p.set_defaults(func=cmd_info)
    p = sub.add_parser("doctor", help="体检安装目录")
    p.set_defaults(func=cmd_doctor)
    args = ap.parse_args(argv)
    if not getattr(args, "func", None):
        ap.print_help()
        print("\n滤镜目录：%s" % SITE)
        return 0
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
