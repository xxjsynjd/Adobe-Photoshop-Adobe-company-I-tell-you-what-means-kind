# scipy 1.18.1 Android/Termux 构建记录

产物：scipy-1.18.1-cp314-cp314-android_24_arm64_v8a.whl
大小：22051939
sha256：f22631940e18781168458f1e018239b1f95fd250d770f5e0e141ba5a6634f87f

## 环境
- Termux aarch64，Python 3.14.10，clang 21.1.8，flang 21.1.8，numpy 2.5.5，openblas
- 构建：python3 -m pip wheel . --no-build-isolation --no-deps

## 四类报错与修法
1. 隔离构建重编 numpy -> ccoshl/csinhl/ctanhl 未声明
   bionic 无 long double 复数函数；用 --no-build-isolation 复用已装 numpy。
2. meson Unknown compiler -> 装 flang，FC=flang。
3. clog/cpow 隐式声明
   bionic complex.h 用 __INTRODUCED_IN(26)，工具链内置 target 为 android24；
   编译加 -target aarch64-linux-android30，并需 -lm（符号在 libm 中，@@LIBC_O）。
4. pthread_getaffinity_np/setaffinity_np 未声明
   subprojects/duccfft/ducc0/infra/threading.cc 三处
   `defined(_GNU_SOURCE)` -> `defined(_GNU_SOURCE) && !defined(__ANDROID__)`

## 依赖补齐
- pybind11 3.0.4 + CMAKE_PREFIX_PATH=$PREFIX/lib/python3.14/site-packages/pybind11
- pythran 0.19.0，~/.pythranrc 中 CC/CXX 带 --target=aarch64-linux-android30

## 待决
- wheel 平台标签仍为 android_24，实际按 API30 构建，发布前需决定重打标签或改 sysconfig platform。
