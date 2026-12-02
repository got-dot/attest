# -*- coding: utf-8 -*-
"""运行根目录解析：源码运行 vs PyInstaller 打包后。

- 源码：项目根 = src/core 的上两级；
- 打包（frozen）：数据根 = 可执行文件所在目录，这样 out/、.cache/ 落在程序旁边；
- 只读资源（config/）在打包时位于解包目录，单独用 resource_root()。
- 环境变量 EXTRACT_ROOT 可覆盖数据根（测试/多份数据时用）。
"""
import os
import sys
from pathlib import Path


def app_root():
    env = os.getenv("EXTRACT_ROOT")
    if env:
        return Path(env).expanduser().resolve()
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[2]


def resource_root():
    """只读资源（config/ 等）所在目录。"""
    if getattr(sys, "frozen", False):
        base = getattr(sys, "_MEIPASS", None)
        if base:
            return Path(base)
    return app_root()
