# -*- coding: utf-8 -*-
"""对比两次全链跑：旧快照 vs 当前产物。

用法：python scripts/compare_runs.py out/_runs/<snapshot>
"""
import json
import sys
from pathlib import Path

from src.core.paths import app_root as _app_root  # noqa: E402
ROOT = _app_root()


def lines(p):
    p = Path(p)
    if not p.exists():
        return 0
    with p.open(encoding="utf-8", errors="ignore") as f:
        return sum(1 for line in f if line.strip())


def main():
    snap = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    targets = [
        ("_all/all_segments.jsonl", "合并分段"),
        ("evidence/rules_unreviewed.jsonl", "证据打包"),
        ("evidence/rules_semantic.jsonl", "语义判同"),
        ("evidence/rules_final.jsonl", "回填原文"),
        ("evidence/rules_aligned.jsonl", "引文对齐"),
        ("handoff/items_rules_v1.jsonl", "交接·规则"),
        ("handoff/items_noise.jsonl", "交接·噪音"),
        ("handoff/items_image_ocr.jsonl", "交接·插图"),
    ]
    print("%-14s %10s %10s %8s" % ("阶段", "旧", "新", "变化"))
    for rel, label in targets:
        old = lines(snap / rel) if snap else 0
        new = lines(ROOT / "out" / rel)
        delta = new - old
        pct = ("%+.1f%%" % (100.0 * delta / old)) if old else "-"
        print("%-14s %10d %10d %8s %s" % (label, old, new, ("%+d" % delta), pct))

    # 引文质量
    fin = ROOT / "out" / "evidence" / "rules_final.jsonl"
    if fin.exists():
        rows = [json.loads(l) for l in fin.read_text(encoding="utf-8").splitlines() if l.strip()]
        found = sum(1 for r in rows if r.get("quote_found"))
        print("\n回填可定位：%d/%d = %.1f%%" % (found, len(rows), 100.0 * found / max(1, len(rows))))
        scores = sorted(r.get("score") or 0 for r in rows)
        if scores:
            print("分数中位数 %.2f，>=0.45 比例 %.1f%%" % (
                scores[len(scores) // 2], 100.0 * sum(1 for s in scores if s >= 0.45) / len(scores)))

    tight = ROOT / "out" / "evidence" / "quotes_tight.jsonl"
    if tight.exists():
        rows = [json.loads(l) for l in tight.read_text(encoding="utf-8").splitlines() if l.strip()]
        n = max(1, len(rows))
        verb = sum(1 for r in rows if r.get("verbatim"))
        loc = sum(1 for r in rows if r.get("verbatim") or (r.get("coverage") or 0) >= 0.8)
        print("引文收紧：逐字 %.1f%%，可定位 %.1f%%（%d 条）" % (100.0 * verb / n, 100.0 * loc / n, len(rows)))


if __name__ == "__main__":
    main()
