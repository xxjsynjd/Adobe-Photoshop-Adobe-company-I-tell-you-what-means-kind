# scikit-image 0.26.0 Android (arm64) wheel 构建记录

- 设备：小米平板 2410CRP4CC / Android 17 / Termux / Python 3.14.10 / clang 21.1.8
- 源码：scikit_image-0.26.0.tar.gz（清华镜像，sha256 f5f970ab04efad85c24714321fcc91613fcb64ef2a892a13167df2f3e59199fa）
- 关键环境：CC/CXX = clang/clang++ --target=aarch64-linux-android30，FC=flang，
  CMAKE_PREFIX_PATH=$PREFIX/lib/python3.14/site-packages/pybind11
- 依赖：meson 1.12.1 / meson-python 0.22.1 / ninja 1.13.2 / Cython 3.3.1 / pythran 0.19.0 / numpy 2.5.5
- 流程：meson setup build-android --buildtype=release（零告警）→ meson compile -j4（165/165 通过）
  → pip wheel . --no-build-isolation --no-deps -C builddir=build-android
- 与 scipy 相比：**未需任何源码补丁**（无 ducc0 的 pthread_getaffinity_np 问题）
- 系统已有 pkg 版 python-scikit-image 0.26.0，未覆盖；测试装到 ~/skimage_test
- 冒烟：data.camera 512x512 正常；canny/peak_local_max/label/regionprops/resize/warp_affine/
  gaussian/equalize_hist/watershed/threshold_li/disk 11 项通过
- 实体：scikit_image-0.26.0-cp314-cp314-android_24_arm64_v8a.whl
