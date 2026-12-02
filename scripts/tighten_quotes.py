# -*- coding: utf-8 -*-
"""把"引文"收紧成最小句窗，并算出规则与原文的覆盖率。

背景：rules_final.jsonl 里的 quote 大多是一整块原文（中位数 425 字），只有 20.8% 的规则
真的逐字出现在里面。本脚本用 FTS5 索引找候选段，再在候选里找"句数最少、覆盖最高"的窗口，
输出可核验的最小引文 + 覆盖率，供人工和下游判断这条规则是"照抄"还是"转述"。

用法：
  python -m scripts.tighten_quotes                 # 全量 -> out/evidence/quotes_tight.jsonl
  python -m scripts.tighten_quotes --limit 300     # 小样
  python -m scripts.tighten_quotes --min-coverage 0.8
"""
import argparse
import functools
import json
import re
import sys
import time
import unicodedata
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

from src.core.paths import app_root as _app_root  # noqa: E402
ROOT = _app_root()
PUNCT = re.compile(r"[\s，。？！、；：,.;:!?（）()\[\]【】\"'·…—\-]+")
SENT = re.compile(r"(?<=[。！？；!?;])|\n+")


def norm(t):
    return PUNCT.sub("", unicodedata.normalize("NFKC", t or ""))


def grams(s, n=3):
    if len(s) < n:
        return frozenset([s]) if s else frozenset()
    return frozenset(s[i:i + n] for i in range(len(s) - n + 1))


def sentences(text):
    return [p.strip() for p in SENT.split(text or "") if (p or "").strip()]


@functools.lru_cache(maxsize=8192)
def _sent_grams(text):
    """同一段原文只切句、建三角组一次。"""
    return tuple((s, grams(norm(s))) for s in sentences(text))


def best_window(rule_grams, text, max_sent=3):
    """找句数 <= max_sent、覆盖率最高的窗口；同分取更短的。

    先用三角组交集筛出"沾边"的句子，只评估这些句子附近的窗口。
    """
    if not rule_grams:
        return None, 0.0
    sents = _sent_grams(text)
    if not sents:
        return None, 0.0
    total = len(rule_grams)
    hit_idx = [i for i, (_s, g) in enumerate(sents) if g & rule_grams]
    if not hit_idx:
        return None, 0.0
    cand = set()
    for i in hit_idx:
        for start in range(max(0, i - max_sent + 1), i + 1):
            for k in range(1, max_sent + 1):
                if start + k <= len(sents) and any(j in hit_idx for j in range(start, start + k)):
                    cand.add((start, k))
    best_span, best_score, best_len = None, 0.0, 10 ** 9
    for start, k in sorted(cand):
        acc = set()
        for j in range(start, start + k):
            acc |= sents[j][1]
        sc = len(rule_grams & acc) / total
        span_len = sum(len(norm(sents[j][0])) for j in range(start, start + k))
        if sc > best_score + 1e-9 or (abs(sc - best_score) < 1e-9 and span_len < best_len):
            best_span = (start, k, "".join(sents[j][0] for j in range(start, start + k)))
            best_score, best_len = sc, span_len
    return best_span, best_score


def _window(rule_norm, width=24):
    if len(rule_norm) <= width:
        return rule_norm
    mid = (len(rule_norm) - width) // 2
    return rule_norm[mid:mid + width]


def tighten(row, con):
    """用 FTS 索引取候选段，再在候选里找最小句窗。"""
    from scripts import quote_index as qi

    rule = row.get("rule") or ""
    rg = grams(norm(rule))
    base = {"topic": row.get("topic"), "rule": rule, "span": None, "coverage": 0.0,
            "verbatim": False, "source": None, "file": None, "label": None, "sentences": None}
    if not rg:
        return base

    window = _window(norm(rule))
    hits = qi.search(window, limit=5, db=qi.DB, con=con) if window else []

    best = {"span": None, "score": 0.0}
    for h in hits:
        span, sc = best_window(rg, h["text"])
        if span and sc > best["score"]:
            _i, k, text = span
            best = {"span": text, "score": sc, "source": h["source"], "file": h["file"],
                    "label": h["label"], "sentences": k}

    # 索引没命中（规则是转述、用词差太多）时，退回它自己记录的原文块
    if best["score"] < 0.5 and row.get("quote"):
        span, sc = best_window(rg, row["quote"])
        if span and sc > best["score"]:
            _i, k, text = span
            loc = row.get("locator") or {}
            best = {"span": text, "score": sc, "source": loc.get("source"),
                    "file": loc.get("file"), "label": loc.get("loc"), "sentences": k}

    base.update({
        "span": best["span"],
        "coverage": round(best["score"], 3),
        "verbatim": bool(best["span"]) and norm(rule) in norm(best["span"]),
        "source": best.get("source"),
        "file": best.get("file"),
        "label": best.get("label"),
        "sentences": best.get("sentences"),
    })
    return base


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--in", dest="inp", default=str(ROOT / "out" / "evidence" / "rules_final.jsonl"))
    ap.add_argument("--out", default=str(ROOT / "out" / "evidence" / "quotes_tight.jsonl"))
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--min-coverage", type=float, default=0.0)
    args = ap.parse_args()

    from scripts import quote_index as qi
    if not qi.DB.exists():
        print("没有引文索引，先跑：attest index")
        return 2

    rows = [json.loads(l) for l in Path(args.inp).read_text(encoding="utf-8").splitlines() if l.strip()]
    if args.limit:
        rows = rows[:args.limit]
    con = qi.connect(qi.DB)
    out = []
    buckets = {"verbatim": 0, "high": 0, "mid": 0, "low": 0}
    t0 = time.time()
    try:
        for i, r in enumerate(rows, 1):
            if i % 500 == 0:
                print("  ... %d/%d（%.0fs）" % (i, len(rows), time.time() - t0), flush=True)
            t = tighten(r, con)
            if args.min_coverage and t["coverage"] < args.min_coverage:
                continue
            if t["verbatim"]:
                buckets["verbatim"] += 1
            elif t["coverage"] >= 0.8:
                buckets["high"] += 1
            elif t["coverage"] >= 0.5:
                buckets["mid"] += 1
            else:
                buckets["low"] += 1
            out.append(t)
    finally:
        con.close()

    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(args.out).with_suffix(".jsonl.tmp")
    with tmp.open("w", encoding="utf-8", newline="\n") as f:
        for t in out:
            f.write(json.dumps(t, ensure_ascii=False) + "\n")
    tmp.replace(args.out)

    total = max(1, len(out))
    print(json.dumps({
        "rows": len(out),
        "verbatim": buckets["verbatim"],
        "coverage>=0.8": buckets["high"],
        "0.5-0.8": buckets["mid"],
        "<0.5(疑似转述)": buckets["low"],
        "verbatim_rate": round(100 * buckets["verbatim"] / total, 1),
        "locatable_rate": round(100 * (buckets["verbatim"] + buckets["high"]) / total, 1),
        "seconds": round(time.time() - t0, 1),
        "out": args.out,
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
