# -*- coding: utf-8 -*-
"""把分类结果固化为“证据层”：规则候选只带出处，不当作结论。

输出：
  out/evidence/rules_unreviewed.jsonl  每条候选规则 + 来源 + 时间戳 + status=unreviewed
  out/evidence/_index.md               按主题统计 + 抽样复核清单
"""
import argparse
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

from src.core.paths import app_root as _app_root  # noqa: E402
ROOT = _app_root()


def norm(s):
    s = re.sub(r"[\s，。；、,.;:：]+", "", s or "")
    return s


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--in", dest="inp", default=str(ROOT / "out" / "asr_sv" / "_all" / "_all.jsonl"))
    ap.add_argument("--out", default=str(ROOT / "out" / "evidence"))
    args = ap.parse_args()

    src = Path(args.inp)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    rows = [json.loads(l) for l in src.read_text(encoding="utf-8").splitlines() if l.strip()]

    by_topic = defaultdict(list)
    seen = set()
    for r in rows:
        for rule in r.get("rules") or []:
            key = (r.get("topic"), norm(rule))
            if not key[1] or key in seen:
                continue
            seen.add(key)
            is_doc = str(r.get("source", "")).startswith(("doc:", "doctxt:"))
            by_topic[r.get("topic") or "其他"].append({
                "topic": r.get("topic"),
                "rule": rule,
                "source": r.get("source"),
                "file": r.get("file"),
                "start": None if is_doc else r.get("start"),
                "end": None if is_doc else r.get("end"),
                "locator": "document" if is_doc else "timestamp",
                "layer": "evidence",
                "status": "unreviewed",
            })

    with open(out / "rules_unreviewed.jsonl", "w", encoding="utf-8", newline="\n") as f:
        for t in by_topic:
            for item in by_topic[t]:
                f.write(json.dumps(item, ensure_ascii=False) + "\n")

    total = sum(len(v) for v in by_topic.values())
    md = ["# 证据层：规则候选（未复核）", "",
          "> 这一层只是“课程里这么说过”，**不是**已验证规则；进下游前必须过复核 + 回测两层。", "",
          "| 主题 | 候选条数 |", "|---|---:|"]
    for t, v in sorted(by_topic.items(), key=lambda kv: -len(kv[1])):
        md.append("| %s | %d |" % (t, len(v)))
    md.append("| **合计** | **%d** |" % total)
    md.append("")
    md.append("## 抽样复核清单（每来源 5 条，人工核对是否与原文一致）")
    md.append("")
    per = Counter()
    for r in rows:
        s = r.get("source")
        if per[s] < 5 and r.get("rules"):
            per[s] += 1
            md.append("- [%s] %s %s–%s ｜ %s｜%s" % (
                s, r.get("file"), r.get("start"), r.get("end"),
                (r.get("summary") or "")[:60], (r.get("rules") or [""])[0][:60]))
    md.append("")
    (out / "_index.md").write_text("\n".join(md), encoding="utf-8")
    print("rules", total, "topics", len(by_topic))


if __name__ == "__main__":
    main()
