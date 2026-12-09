#!/usr/bin/env python3
"""build_desktop.py —— 一条命令出本机平台的 PhotoForge 桌面包。

    python build_desktop.py            # 用 PhotoForge.spec 出 onedir，再压成发布物
    python build_desktop.py --clean    # 先清 build/ dist/
    python build_desktop.py --out ~/out

输出（dist/ 下）：
    Windows  PhotoForge-win64.zip          解压后双击 PhotoForge/PhotoForge.exe
    macOS    PhotoForge-macos.zip          内含 PhotoForge.app
    Linux    PhotoForge-linux-x86_64.tar.gz 解压后 ./PhotoForge/PhotoForge

依赖：pip install pyinstaller psd-tools==1.10.9 pillow numpy
（scipy / scikit-image / aggdraw 属可选增强，缺了不影响启动）
"""
import argparse
import os
import shutil
import subprocess
import sys
import tarfile
import zipfile

ROOT = os.path.dirname(os.path.abspath(__file__))
APP = "PhotoForge"


def run(cmd, cwd=None):
    print("+", " ".join(cmd))
    subprocess.check_call(cmd, cwd=cwd or ROOT)


def zip_dir(src, out_zip):
    with zipfile.ZipFile(out_zip, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for base, _dirs, files in os.walk(src):
            for f in files:
                full = os.path.join(base, f)
                z.write(full, os.path.relpath(full, os.path.dirname(src)))


def tar_dir(src, out_tar):
    with tarfile.open(out_tar, "w:gz") as t:
        t.add(src, arcname=APP)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--clean", action="store_true")
    ap.add_argument("--out", default=os.path.join(ROOT, "dist"))
    args = ap.parse_args()

    if args.clean:
        for d in ("build", "dist"):
            if os.path.isdir(os.path.join(ROOT, d)):
                shutil.rmtree(os.path.join(ROOT, d))

    run([sys.executable, "-m", "PyInstaller", "PhotoForge.spec",
         "--noconfirm", "--distpath", args.out, "--workpath", os.path.join(ROOT, "build")])

    is_win = sys.platform.startswith("win")
    is_mac = sys.platform == "darwin"
    dist_root = args.out

    if is_mac:
        target = os.path.join(dist_root, APP + ".app")
        out = os.path.join(dist_root, "PhotoForge-macos.zip")
        if shutil.which("ditto"):        # ditto 才能保住 .app 的符号链接与资源派生属性
            run(["ditto", "-c", "-k", "--sequesterRsrc", "--keepParent",
                 os.path.basename(target), out], cwd=dist_root)
        else:
            zip_dir(target, out)
    elif is_win:
        target = os.path.join(dist_root, APP)
        out = os.path.join(dist_root, "PhotoForge-win64.zip")
        zip_dir(target, out)
    else:
        target = os.path.join(dist_root, APP)
        arch = os.uname().machine
        out = os.path.join(dist_root, "PhotoForge-linux-%s.tar.gz" % arch)
        chmod_tree(target)
        tar_dir(target, out)

    size = os.path.getsize(out)
    print("\n==> %s  (%.1f MB)" % (out, size / 1048576.0))


def chmod_tree(root):
    """Linux 发布物：目录 755、普通文件 644、可执行与 .so 755（避免解压后丢执行位）。"""
    for base, dirs, files in os.walk(root):
        os.chmod(base, 0o755)
        for d in dirs:
            try:
                os.chmod(os.path.join(base, d), 0o755)
            except OSError:
                pass
        for f in files:
            p = os.path.join(base, f)
            try:
                mode = os.stat(p).st_mode
                if mode & 0o111 or f.endswith((".so", ".so.1")) or "/" not in p:
                    os.chmod(p, 0o755)
                else:
                    os.chmod(p, 0o644)
            except OSError:
                pass
    exe = os.path.join(root, APP)
    if os.path.exists(exe):
        os.chmod(exe, 0o755)


if __name__ == "__main__":
    main()
