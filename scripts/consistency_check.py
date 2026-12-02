# -*- coding: utf-8 -*-
"""跨来源一致性检查：找出“同一主题、说法相似但一个肯定一个否定”的规则对。

输出 out/review/_consistency.md
"""
import json
import re
from collections import defaultdict
from difflib import SequenceMatcher
from pathlib import Path

from src.core.paths import app_root as _app_root  # noqa: E402
ROOT = _app_root()
P = re.compile(r"[\s，。？！、；：,.;:!?（）()\[\]【】\"'·…—\-]+")
NEG = ("不", "无", "没", "别", "勿", "禁止", "避免")


def norm(s):
    return P.sub("", s or "")


def neg(s):
    return any(n in s for n in NEG)


def main():
    rows = [json.loads(l) for l in (ROOT / "out" / "evidence" / "rules_unreviewed.jsonl")
            .read_text(encoding="utf-8").splitlines() if l.strip()]
    by_topic = defaultdict(list)
    for r in rows:
        by_topic[r["topic"]].append(r)

    conflicts = []
    for topic, items in by_topic.items():
        seen = set()
        for i in range(len(items)):
            a = items[i]
            na = norm(a["rule"])
            if len(na) < 6 or na in seen:
                continue
            seen.add(na)
            for b in items[i + 1:]:
                nb = norm(b["rule"])
                if len(nb) < 6 or nb in seen:
                    continue
                if neg(na) == neg(nb):
                    continue
                if SequenceMatcher(None, na, nb).ratio() >= 0.75:
                    conflicts.append((topic, a, b))
                    seen.add(nb)
                    break

    md = ["# 跨来源一致性检查（自动）", "",
          "> 只找“说法高度相似、但一个带否定一个不带”的对；真正的冲突要人工判断。", "",
          "命中 %d 对。" % len(conflicts), ""]
    for topic, a, b in conflicts[:80]:
        md.append("- **[%s]** [%s] %s ｜ vs ｜ [%s] %s ｜ %s" % (
            topic, a["source"], a["rule"][:60], b["source"], b["rule"][:60], b["file"]))
    (ROOT / "out" / "review" / "_consistency.md").write_text("\n".join(md), encoding="utf-8")
    print("conflicts", len(conflicts))


if __name__ == "__main__":
    main()
