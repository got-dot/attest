# -*- coding: utf-8 -*-
"""给每条规则回填“逐字原文 + 定位”。

读 out/evidence/rules_semantic.jsonl
输出 out/evidence/rules_final.jsonl
- quote：原文里真实存在的句子（逐字）
- locator：source/file/start/end（视频秒级；文档为 locator 或文件级）
- quote_found：本地能否对上（False 表示需要 LLM 对齐或人工）
"""
import argparse
import json
import re
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

from src.core.paths import app_root as _app_root  # noqa: E402
ROOT = _app_root()
P = re.compile(r"[\s，。？！、；：,.;:!?（）()\[\]【】\"'·…—\-]+")


def norm(t):
    return P.sub("", t or "")


def grams(s, n=3):
    return {s[i:i + n] for i in range(len(s) - n + 1)}


def load_segments(source, file, cache):
    key = (source, file)
    if key in cache:
        return cache[key]
    kind, _, name = source.partition(":")
    segs = []
    if kind == "video":
        p = ROOT / "out" / "asr_sv" / name / (file + ".jsonl")
        if p.exists():
            for line in p.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    s = json.loads(line)
                    segs.append({"text": s["text"], "start": s.get("start"), "end": s.get("end"),
                                 "loc": None})
    else:
        sub = "doc_text_txt" if kind == "doctxt" else "doc_text"
        p = ROOT / "out" / sub / name / (file + ".json")
        if p.exists():
            for s in json.loads(p.read_text(encoding="utf-8"))["segments"]:
                segs.append({"text": s["text"], "start": None, "end": None, "loc": s.get("start")})
    for s in segs:
        s["_norm"] = norm(s["text"])
        s["_grams"] = grams(s["_norm"])
    cache[key] = segs
    return segs


def best_quote(rule, segs):
    rg = grams(norm(rule))
    if not rg:
        return None, 0.0
    best, score = None, 0.0
    for s in segs:
        if not s["_grams"]:
            continue
        sc = len(rg & s["_grams"]) / len(rg)
        if sc > score:
            best, score = s, sc
    # 相邻两段拼接再试一次（规则可能跨段）
    for i in range(len(segs) - 1):
        comb = segs[i]["_norm"] + segs[i + 1]["_norm"]
        sc = len(rg & grams(comb)) / len(rg)
        if sc > score:
            best = {"text": segs[i]["text"] + segs[i + 1]["text"],
                    "start": segs[i]["start"], "end": segs[i + 1]["end"], "loc": segs[i]["loc"]}
            score = sc
    return best, score


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--in", dest="inp", default=str(ROOT / "out" / "evidence" / "rules_semantic.jsonl"))
    ap.add_argument("--out", default=str(ROOT / "out" / "evidence" / "rules_final.jsonl"))
    ap.add_argument("--min-score", type=float, default=0.45)
    args = ap.parse_args()

    rows = [json.loads(l) for l in Path(args.inp).read_text(encoding="utf-8").splitlines() if l.strip()]
    cache = {}
    out = []
    found = 0
    for r in rows:
        src0 = {}
        best = None
        best_score = 0.0
        for src in (r.get("sources") or [])[:8]:
            segs = load_segments(src.get("source"), src.get("file"), cache)
            seg, score = best_quote(r["rule"], segs)
            if score > best_score:
                best, best_score, src0 = seg, score, src
        seg, score = best, best_score
        ok = seg is not None and score >= args.min_score
        if ok:
            found += 1
        out.append({
            "topic": r["topic"],
            "rule": r["rule"],
            "quote": seg["text"] if ok else None,
            "quote_found": ok,
            "score": round(score, 2),
            "locator": {
                "source": src0.get("source"), "file": src0.get("file"),
                "start": seg.get("start") if ok else None,
                "end": seg.get("end") if ok else None,
                "loc": seg.get("loc") if ok else None,
            },
            "sources": r.get("sources") or [],
        })

    with open(args.out, "w", encoding="utf-8", newline="\n") as f:
        for r in out:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print("rules", len(out), "quote_found", found, "%.1f%%" % (100 * found / len(out)))


if __name__ == "__main__":
    main()
