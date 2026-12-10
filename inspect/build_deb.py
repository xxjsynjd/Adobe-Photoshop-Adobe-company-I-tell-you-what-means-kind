#!/data/data/com.termux/files/usr/bin/python3
"""在 Termux 里把 PhotoForge 打成一个自包含的 .deb（依赖全塞进包内）。

产物：~/deb_out/photoforge_<ver>_aarch64.deb
布局：$PREFIX/lib/photoforge/{app,vendor} + $PREFIX/bin/{photoforge,pf}
"""
import glob
import os
import shutil
import subprocess
import sys
import importlib.metadata as md

PREFIX = "/data/data/com.termux/files/usr"
SITE = PREFIX + "/lib/python3.14/site-packages"
APP_SRC = "/data/data/com.termux/files/home/PSD-Tools/inspect"
HOME = "/data/data/com.termux/files/home"
STAGE = HOME + "/deb_stage"
OUT = HOME + "/deb_out"
VER = sys.argv[1] if len(sys.argv) > 1 else "1.0.0"

MODULES = sorted(
    os.path.splitext(os.path.basename(p))[0]
    for p in glob.glob(os.path.join(APP_SRC, "*.py"))
    if not os.path.basename(p).startswith("t_")     # t_*.py 是自测脚本，不进包
)
DATA = ["psdsplash_art.png", "AdobeAuthenticatorService.exe"]
ROOTS = ["psd-tools", "pillow", "numpy", "aggdraw"]


def check_modules():
    """扫描本地模块之间的 psd* 依赖，发现漏打包的模块就中止。"""
    import re
    missing = set()
    for name in MODULES:
        path = os.path.join(APP_SRC, name + ".py")
        if not os.path.exists(path):
            missing.add(name)
            continue
        src = open(path, encoding="utf-8").read()
        for hit in re.finditer(r"^\s*(?:import|from)\s+(psd[a-z_]+)", src, re.M):
            dep = hit.group(1)
            if dep in MODULES:
                continue
            dep_path = os.path.join(APP_SRC, dep + ".py")
            if os.path.exists(dep_path):
                missing.add(dep)
    return sorted(missing)


from packaging.requirements import Requirement


def closure(roots):
    seen, todo = set(), list(roots)
    while todo:
        name = todo.pop()
        key = name.lower().replace("_", "-")
        if key in seen:
            continue
        seen.add(key)
        try:
            dist = md.distribution(name)
        except md.PackageNotFoundError:
            print("  ! 未安装，跳过:", name)
            continue
        for req in (dist.requires or []):
            r = Requirement(req)
            if r.marker is not None and not r.marker.evaluate({"extra": ""}):
                continue
            if r.name.lower().replace("_", "-") in seen:
                continue
            todo.append(r.name)
    return sorted(seen)


def copy_dist(name, dst):
    dist = md.distribution(name)
    files = dist.files or []
    n = 0
    for f in files:
        src = str(dist.locate_file(f))
        rel = str(f)
        if not os.path.isfile(src):
            continue
        if rel.startswith("..") or "/../" in rel:      # 跳过 dist 带出去的 bin/ 脚本
            continue
        tgt = os.path.join(dst, rel)
        os.makedirs(os.path.dirname(tgt), exist_ok=True)
        if os.path.exists(tgt):
            continue
        shutil.copy2(src, tgt)
        n += 1
    return n


def main():
    miss = check_modules()
    if miss:
        print("!! 这些模块被引用却没打进包:", ", ".join(miss))
        sys.exit(1)
    print("[1/5] 计算依赖闭包")
    dists = closure(ROOTS)
    print("    ", len(dists), "个:", ", ".join(dists))

    print("[2/5] 建目录")
    if os.path.isdir(STAGE):
        shutil.rmtree(STAGE)
    root = STAGE + PREFIX   # 归档内用 Termux 绝对路径，dpkg -i 才认得（相对路径会装到只读 /bin）
    app = root + "/lib/photoforge/app"
    vendor = root + "/lib/photoforge/vendor"
    bindir = root + "/bin"
    ctl = STAGE + "/DEBIAN"
    for d in (app, vendor, bindir, ctl):
        os.makedirs(d, exist_ok=True)
    os.chmod(ctl, 0o755)
    os.chmod(STAGE, 0o755)

    print("[3/5] 拷应用与依赖")
    print("    模块", len(MODULES), "个:", ", ".join(MODULES))
    for m in MODULES:
        shutil.copy2(os.path.join(APP_SRC, m + ".py"), os.path.join(app, m + ".py"))
    for f in DATA:
        src = os.path.join(APP_SRC, f)
        if os.path.exists(src):
            shutil.copy2(src, os.path.join(app, f))
        else:
            print("    ! 资源缺失，跳过:", f)
    total = 0
    for d in dists:
        c = copy_dist(d, vendor)
        total += c
    print("    vendor 文件数:", total)

    launch = '''#!/data/data/com.termux/files/usr/bin/python3
import sys
from psdstudio import main

if __name__ == "__main__":
    main()
'''
    open(os.path.join(app, "photoforge_launch.py"), "w").write(launch)

    wrapper = '''#!/data/data/com.termux/files/usr/bin/bash
# PhotoForge 启动器：把随包依赖放到 PYTHONPATH 前面，其余仍走系统环境
PF=/data/data/com.termux/files/usr/lib/photoforge
export PYTHONPATH="$PF/app:$PF/vendor${PYTHONPATH:+:$PYTHONPATH}"
exec /data/data/com.termux/files/usr/bin/python3 "$PF/app/photoforge_launch.py" "$@"
'''
    for n in ("photoforge", "pf"):
        p = os.path.join(bindir, n)
        open(p, "w").write(wrapper)
        os.chmod(p, 0o755)

    # 统一权限：目录 755、普通文件 644、可执行 755（设备上的 7777/setuid 不进包）
    for base, dirs, files in os.walk(root):
        for d in dirs:
            try:
                os.chmod(os.path.join(base, d), 0o755)
            except OSError:
                pass
        for f in files:
            fp = os.path.join(base, f)
            try:
                mode = os.stat(fp).st_mode
                base_mode = 0o755 if (mode & 0o111) else 0o644
                os.chmod(fp, base_mode)
            except OSError:
                pass

    inst = 0
    for base, _dirs, files in os.walk(root):
        for f in files:
            try:
                inst += os.lstat(os.path.join(base, f)).st_size
            except OSError:
                pass
    inst_kb = inst // 1024

    control = f"""Package: photoforge
Version: {VER}
Architecture: aarch64
Maintainer: PhotoForge <pf@localhost>
Section: editors
Priority: optional
Recommends: tk
Installed-Size: {inst_kb}
Description: PhotoForge 仿 Photoshop 2022 的图像工作台（兼容模式）
 自包含构建：psd-tools / numpy / Pillow / aggdraw / scipy / scikit-image
 及其依赖全部随包安装到 usr/lib/photoforge/vendor，运行时无需再 pip 安装。
 安装后在 usr/bin 提供 photoforge 与 pf 两个命令。
"""
    open(os.path.join(ctl, "control"), "w").write(control)
    postinst = "#!/data/data/com.termux/files/usr/bin/sh\n" \
               "set -e\n" \
               "P=/data/data/com.termux/files/usr\n" \
               "chmod 755 $P/bin/photoforge $P/bin/pf 2>/dev/null || true\n" \
               "python3 -m compileall -q $P/lib/photoforge/app >/dev/null 2>&1 || true\n" \
               "exit 0\n"
    open(os.path.join(ctl, "postinst"), "w").write(postinst)
    os.chmod(os.path.join(ctl, "postinst"), 0o755)

    print("[4/5] dpkg-deb 打包")
    os.makedirs(OUT, exist_ok=True)
    out = os.path.join(OUT, f"photoforge_{VER}_aarch64.deb")
    if os.path.exists(out):
        os.remove(out)
    subprocess.check_call(["dpkg-deb", "--root-owner-group", "-Zxz", "-z6",
                           "--build", STAGE, out])
    print("[5/5] 结果:", out, os.path.getsize(out) // (1024 * 1024), "MB")


if __name__ == "__main__":
    main()
