# -*- coding: utf-8 -*-
"""金标评测：拿人工复核过的样本，量当前流水线的表现。

金标来源：`attest review --gold N` 导出的 tests/fixtures/gold.jsonl，
每行 {rule, span, decision, flag, coverage}，decision 取 a/x/e/s。

用法：
  python -m scripts.gold_eval
  python -m scripts.gold_eval --json
"""
import argparse
import json
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

from src.core.paths import app_root as _app_root  # noqa: E402
ROOT = _app_root()
GOLD = ROOT / "tests" / "fixtures" / "gold.jsonl"
TIGHT = ROOT / "out" / "evidence" / "quotes_tight.jsonl"


def load_jsonl(p):
    p = Path(p)
    if not p.exists():
        return []
    return [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]


def norm(t):
    return "".join((t or "").split())


def evaluate(gold, tight):
    """对每条金标，看当前流水线给出的 coverage 与人工判定是否一致。"""
    by_rule = {norm(r.get("rule")): r for r in tight}
    rows = []
    for g in gold:
        r = g.get("rule") or ""
        cur = by_rule.get(norm(r)) or {}
        rows.append({
            "rule": r[:60],
            "decision": g.get("decision"),
            "gold_verbatim": bool(g.get("span")) and norm(r) in norm(g.get("span")),
            "now_verbatim": bool(cur.get("verbatim")),
            "gold_coverage": g.get("coverage"),
            "now_coverage": cur.get("coverage"),
            "found": bool(cur),
        })
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    gold = load_jsonl(GOLD)
    if not gold:
        print("还没有金标。先跑：./attest review  （过 100 条后 ./attest review --gold 100）")
        return 2

    tight = load_jsonl(TIGHT)
    rows = evaluate(gold, tight)
    n = max(1, len(rows))

    decided = {}
    for r in rows:
        decided[r["decision"]] = decided.get(r["decision"], 0) + 1
    agree = sum(1 for r in rows if r["gold_verbatim"] == r["now_verbatim"])
    missing = sum(1 for r in rows if not r["found"])

    out = {
        "gold_rows": len(rows),
        "decisions": decided,
        "verbatim_agreement": round(100.0 * agree / n, 1),
        "not_in_current_output": missing,
    }
    if args.json:
        print(json.dumps({"summary": out, "rows": rows}, ensure_ascii=False, indent=2))
        return 0

    print("金标 %d 条：%s" % (len(rows), decided))
    print("与当前产物一致率（逐字判定）：%.1f%%" % out["verbatim_agreement"])
    if missing:
        print("其中 %d 条在当前产物里找不到（规则可能被合并或改写）" % missing)
    bad = [r for r in rows if r["gold_verbatim"] != r["now_verbatim"]]
    for r in bad[:5]:
        print("  分歧：决策=%s 金标逐字=%s 当前逐字=%s  %s" % (
            r["decision"], r["gold_verbatim"], r["now_verbatim"], r["rule"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
