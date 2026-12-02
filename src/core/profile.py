# -*- coding: utf-8 -*-
"""领域配置：把主题列表、术语表、噪音关键词从代码里挪出来。

优先级：EXTRACT_PROFILE 环境变量 > config/<name>.json > config/generic.json。
缺字段时用内置默认值补齐，所以只写关心的几项也能跑。
"""
import json
import os
from functools import lru_cache
from pathlib import Path

from src.core.paths import app_root as _app_root  # noqa: E402
ROOT = _app_root()
# 自己读一次项目根 .env：profile 可能被单独导入，不能指望调用方先加载
for _envf in (ROOT / ".env",):
    try:
        from dotenv import load_dotenv
        load_dotenv(_envf, override=False)
    except Exception:
        pass

def config_dir():
    """每次取（便于测试和运行时切换目录）。"""
    return Path(os.getenv("EXTRACT_CONFIG_DIR") or (ROOT / "config"))

DEFAULTS = {
    "name": "generic",
    "description": "通用课程",
    "topics": ["概念", "方法/步骤", "流程/规则", "案例", "工具/平台", "风险/注意", "复盘/评估", "其他"],
    "glossary": [],
    "course_keywords": [],
    "skip_patterns": ["README"],
    "prompt_role": "课程内容整理助手",
    "noise_topic": "其他",
}


def _read(name):
    p = config_dir() / ("%s.json" % name)
    if not p.exists():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


@lru_cache(maxsize=8)
def load(name=None):
    """读 profile 并补齐默认值；名字不存在时退回默认。"""
    name = name or os.getenv("EXTRACT_PROFILE") or "generic"
    data = dict(DEFAULTS)
    data.update(_read("generic"))
    if name != "generic":
        data.update(_read(name))
        data.setdefault("name", name)
    for key, default in DEFAULTS.items():
        if not data.get(key) and isinstance(default, (list, str)):
            data[key] = default
    return data


def topics(name=None):
    return list(load(name)["topics"])


def glossary(name=None):
    return [tuple(x) for x in load(name)["glossary"] if isinstance(x, (list, tuple)) and len(x) == 2]


def course_keywords(name=None):
    return tuple(load(name)["course_keywords"])


def skip_patterns(name=None):
    return tuple(load(name)["skip_patterns"])


def prompt_role(name=None):
    return load(name)["prompt_role"]


def noise_topic(name=None):
    return load(name)["noise_topic"]


def available():
    d = config_dir()
    if not d.is_dir():
        return []
    return sorted(p.stem for p in d.glob("*.json"))
