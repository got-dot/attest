# -*- coding: utf-8 -*-
"""冲突自动归类：判断 38 对“相似但否定相反”的规则，哪些真冲突。"""
import json
import re
import sys
from collections import defaultdict
from difflib import SequenceMatcher
from pathlib import Path

from src.core import llm

sys.stdout.reconfigure(encoding="utf-8")
from src.core.paths import app_root as _app_root  # noqa: E402
ROOT = _app_root()
P = re.compile(r"[\s，。？！、；：,.;:!?（）()\[\]【】\"'·…—\-]+")
NEG = ("不", "无", "没", "别", "勿", "禁止", "避免")

SYSTEM = """你是交易规则审校员。用户给你若干对规则，每对都“说法相似但一个带否定”。
请判断每一对是“真冲突”（两条规则确实互相矛盾，不能同时成立）还是“误命中”（只是措辞不同、或否定词修饰的对象不同）。
只输出 JSON：{"labels": {"1": "true", "2": "false", ...}}，true=真冲突。"""


def norm(s):
    return P.sub("", s or "")


def neg(s):
    return any(n in s for n in NEG)


rows = [json.loads(l) for l in (ROOT / 'out' / 'evidence' / 'rules_semantic.jsonl').read_text(encoding='utf-8').splitlines()]
by = defaultdict(list)
for r in rows:
    by[r["topic"]].append(r)

pairs = []
for topic, items in by.items():
    seen = set()
    for i in range(len(items)):
        a = items[i]
        na = norm(a["rule"])
        if len(na) < 6 or na in seen:
            continue
        seen.add(na)
        for b in items[i + 1:]:
            nb = norm(b["rule"])
            if len(nb) < 6 or nb in seen or neg(na) == neg(nb):
                continue
            if SequenceMatcher(None, na, nb).ratio() >= 0.75:
                pairs.append((topic, a, b))
                seen.add(nb)
                break

listing = "\n".join("%d. [%s] A: %s || B: %s" % (i + 1, t, a["rule"][:80], b["rule"][:80])
                    for i, (t, a, b) in enumerate(pairs))
labels = {}
try:
    d = llm.parse_json(llm.chat([
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": listing},
    ]))
    labels = d.get("labels") or {}
except Exception as e:
    print("label failed", e)

md = ["# 跨来源冲突（自动归类）", "",
      "共 %d 对；模型判定为真冲突的排在前面。" % len(pairs), ""]
for i, (t, a, b) in enumerate(pairs, 1):
    lab = labels.get(str(i), "?")
    md.append("- **%s** [%s] A: %s ｜ B: %s" % (
        "真冲突" if lab in ("true", True) else ("误命中" if lab in ("false", False) else "未判定"),
        t, a["rule"][:70], b["rule"][:70]))
(ROOT / 'out' / 'review' / '_consistency_labeled.md').write_text("\n".join(md), encoding="utf-8")
print("pairs", len(pairs), "true", sum(1 for k, v in labels.items() if v in ("true", True)))
