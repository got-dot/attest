# -*- coding: utf-8 -*-
"""证据层自动抽检（保守版），支持视频与文档两种来源。

输出 out/review/spotcheck.jsonl + _spotcheck.md
"""
import argparse
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

from src.core.paths import app_root as _app_root  # noqa: E402
ROOT = _app_root()
PUNCT = re.compile(r"[\s，。？！、；：,.;:!?（）()\[\]【】\"'·…—\-]+")
NUM = re.compile(r"\d+(?:\.\d+)?%?")
from src.core import profile
TERMS = profile.course_keywords() or ("规则", "步骤", "条件", "数字")


def norm(t):
    return PUNCT.sub("", t or "")


def to_sec(s):
    m = re.match(r"(\d+):(\d+)", s or "")
    return int(m.group(1)) * 60 + int(m.group(2)) if m else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--evidence", default=str(ROOT / "out" / "evidence" / "rules_unreviewed.jsonl"))
    ap.add_argument("--out", default=str(ROOT / "out" / "review"))
    args = ap.parse_args()

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    cache = {}

    def load(source, file):
        key = (source, file)
        if key in cache:
            return cache[key]
        kind, _, name = source.partition(":")
        if kind == "video":
            p = ROOT / "out" / "asr_sv" / name / (file + ".jsonl")
            segs = [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()] if p.exists() else []
        else:
            sub = "doc_text_txt" if kind == "doctxt" else "doc_text"
            p = ROOT / "out" / sub / name / (file + ".json")
            segs = json.loads(p.read_text(encoding="utf-8"))["segments"] if p.exists() else []
        cache[key] = segs
        return segs

    def slice_text(source, file, start, end):
        segs = load(source, file)
        if source.startswith("video:"):
            a, b = to_sec(start), to_sec(end)
            if a is None or b is None:
                return ""
            return norm("".join(s["text"] for s in segs if s["end"] > a and s["start"] < b))
        # 文档：locator 精确匹配
        return norm("".join(s["text"] for s in segs if s["start"] == start and s["end"] == end))

    def all_text(source, file):
        return norm("".join(s["text"] for s in load(source, file)))

    rows = [json.loads(l) for l in Path(args.evidence).read_text(encoding="utf-8").splitlines() if l.strip()]
    results = []
    stats = Counter()
    for r in rows:
        seg = slice_text(r["source"], r["file"], r["start"], r["end"])
        full = all_text(r["source"], r["file"])
        # 文档类的定位是 LLM 生成的 mm:ss，和原始 locator 对不上：退化为“整篇核对”
        if r["source"].startswith(("doc:", "doctxt:")) and not seg:
            seg = full
        rule = r["rule"]

        missing_num = []
        for n in NUM.findall(rule):
            if n in seg or n in full:
                continue
            bare = n.rstrip("%")
            if bare and (bare in seg or bare in full):
                continue
            missing_num.append(n)

        missing_term = [t for t in TERMS if t in rule and t not in seg and t not in full]

        if missing_num or missing_term:
            verdict = "risk"
        elif not seg:
            verdict = "drift"
        else:
            verdict = "ok"

        stats[verdict] += 1
        results.append({**r, "missing_numbers": missing_num, "missing_terms": missing_term, "verdict": verdict})

    with open(out / "spotcheck.jsonl", "w", encoding="utf-8", newline="\n") as f:
        for r in results:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    md = ["# 证据层自动抽检（保守版）", "", "| 结论 | 条数 |", "|---|---:|"]
    for k in ("ok", "drift", "risk"):
        md.append("| %s | %d |" % (k, stats[k]))
    md.append("")
    md.append("> ok=数字/术语在原文能找到；drift=该段原文未取到；risk=数字或术语找不到，优先人工。")
    md.append("")
    md.append("## 风险条目（每来源最多 8 条）")
    md.append("")
    bysrc = defaultdict(list)
    for r in results:
        if r["verdict"] == "risk":
            bysrc[r["source"]].append(r)
    for s, items in sorted(bysrc.items()):
        md.append("### %s（risk %d 条）" % (s, len(items)))
        for r in items[:8]:
            md.append("- %s %s–%s ｜ %s ｜ 缺数字=%s 缺术语=%s" % (
                r["file"], r["start"], r["end"], r["rule"][:60],
                r["missing_numbers"], r["missing_terms"]))
        md.append("")
    (out / "_spotcheck.md").write_text("\n".join(md), encoding="utf-8")
    print("checked", len(results), dict(stats))


if __name__ == "__main__":
    main()
