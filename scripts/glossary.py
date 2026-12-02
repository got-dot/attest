# -*- coding: utf-8 -*-
"""术语校正 + 噪音标记（不调用 API，可反复跑）。"""
import re

# 只放"确定错、且会污染检索"的词；不确定的不动
from src.core import profile

GLOSSARY = profile.glossary()
COURSE_KW = profile.course_keywords()

REPEAT = re.compile(r"(.)\1{3,}")



def normalize(text: str) -> str:
    t = text
    for a, b in GLOSSARY:
        t = t.replace(a, b)
    t = REPEAT.sub(lambda m: m.group(1) * 2, t)   # 很很很很 -> 很很
    t = re.sub(r"。{2,}", "。", t)
    t = re.sub(r"[ \t]+", " ", t)
    return t.strip()


def is_noise(text: str) -> bool:
    t = text.strip()
    if not t:
        return True
    if REPEAT.search(t):
        return True
    low = t.lower()
    if not any(k in low for k in COURSE_KW):
        # 无课程关键词且很短、或标点极少 -> 疑似音乐/闲聊
        if len(t) < 12:
            return True
        if len(t) > 40 and t.count("，") + t.count("。") <= 1:
            return True
    return False
