from setuptools import setup, find_packages

setup(
    name="numpy",
    version="2.5.5",  # 建议确认一下 numpy 的实际版本，比如 1.26.4 或 2.x
    packages=find_packages(where="data/data/com.termux/files/usr/lib/python3.14/site-packages"),
    package_dir={"": "data/data/com.termux/files/usr/lib/python3.14/site-packages"},
    include_package_data=True,
    # 关键点：告诉打包工具，我们要包含这些编译好的 .so 文件
    package_data={
        "numpy": [
            "*.so", 
            "*/*.so", 
            "*/*/*.so"
        ]
    },
    zip_safe=False,
)
