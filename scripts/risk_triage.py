# -*- coding: utf-8 -*-
"""数字/术语复核：对 rules_final 逐条检查，区分“写法差异”和“真对不上”。

输出 out/review/risk_triage.jsonl + _risk.md
"""
import argparse
import json
import re
from collections import Counter
from pathlib import Path

from src.core.paths import app_root as _app_root  # noqa: E402
ROOT = _app_root()
NUM = re.compile(r"\d+(?:\.\d+)?%?")
from src.core import profile  # noqa: E402
TERMS = profile.course_keywords() or ("规则", "条件", "步骤", "数字")
CN = {"零": "0", "一": "1", "二": "2", "三": "3", "四": "4", "五": "5",
      "六": "6", "七": "7", "八": "8", "九": "9"}


def variants(n):
    out = {n, n.replace(".", "点"), n.replace("%", "％")}
    if n.endswith("%"):
        bare = n[:-1]
        out.add(bare)
        out.add("百分之" + bare)
        out.add("百分之" + "".join(CN.get(c, c) for c in bare))
    if "." in n:
        a, b = n.split(".", 1)
        out.add("百分之" + "".join(CN.get(c, c) for c in a) + "点" + "".join(CN.get(c, c) for c in b))
        out.add(a + "点" + b)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--in", dest="inp", default=str(ROOT / "out" / "evidence" / "rules_final.jsonl"))
    ap.add_argument("--out", default=str(ROOT / "out" / "review"))
    args = ap.parse_args()

    rows = [json.loads(l) for l in Path(args.inp).read_text(encoding="utf-8").splitlines() if l.strip()]
    res = []
    stats = Counter()
    for r in rows:
        quote = r.get("quote") or ""
        nums = NUM.findall(r["rule"])
        bad_num = [n for n in nums if not any(v in quote for v in variants(n))]
        bad_term = [t for t in TERMS if t in r["rule"] and t not in quote]
        if not quote:
            verdict = "no_quote"
        elif bad_num or bad_term:
            verdict = "mismatch"
        else:
            verdict = "ok"
        stats[verdict] += 1
        res.append({"topic": r["topic"], "rule": r["rule"], "quote": quote,
                    "mismatch_numbers": bad_num, "mismatch_terms": bad_term, "verdict": verdict})

    out = Path(args.out)
    with open(out / "risk_triage.jsonl", "w", encoding="utf-8", newline="\n") as f:
        for r in res:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    md = ["# 数字/术语复核（自动）", "", "| 结论 | 条数 |", "|---|---:|"]
    for k in ("ok", "mismatch", "no_quote"):
        md.append("| %s | %d |" % (k, stats[k]))
    md.append("")
    md.append("## mismatch 清单（最多 80 条）")
    md.append("")
    for r in [x for x in res if x["verdict"] == "mismatch"][:80]:
        md.append("- [%s] %s ｜ 缺数字=%s 缺术语=%s" % (
            r["topic"], r["rule"][:60], r["mismatch_numbers"], r["mismatch_terms"]))
    (out / "_risk.md").write_text("\n".join(md), encoding="utf-8")
    print(dict(stats))


if __name__ == "__main__":
    main()
