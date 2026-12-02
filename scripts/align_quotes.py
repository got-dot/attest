# -*- coding: utf-8 -*-
"""对 quote_not_found 的规则做 LLM 对齐：从候选原文片段里摘出逐字引用。

输入 out/evidence/rules_final.jsonl
输出 out/evidence/rules_aligned.jsonl（全部规则；未对齐的 quote 仍为 null）
支持断点：已存在输出时跳过已处理（按 rule+sources 键）。
"""
import argparse
import json
import re
import sys
from pathlib import Path

from src.core import llm

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

from src.core.paths import app_root as _app_root  # noqa: E402
ROOT = _app_root()
P = re.compile(r"[\s，。？！、；：,.;:!?（）()\[\]【】\"'·…—\-]+")

SYSTEM = """你是逐字校对员。用户给你一条规则，以及原文候选片段。
请从候选片段里**原样摘出一句**（可跨句，但必须逐字来自片段）能支持这条规则的文字。
不允许改写、不允许合并不同位置、不允许补字。
如果片段里确实没有对应内容，quote 输出 null。

只输出 JSON：{"quote": "..."} 或 {"quote": null}"""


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
                    segs.append({"text": s["text"]})
    else:
        sub = "doc_text_txt" if kind == "doctxt" else "doc_text"
        p = ROOT / "out" / sub / name / (file + ".json")
        if p.exists():
            for s in json.loads(p.read_text(encoding="utf-8"))["segments"]:
                segs.append({"text": s["text"]})
    cache[key] = segs
    return segs


def candidates(rule, segs, k=4):
    rg = grams(norm(rule))
    scored = []
    for i, s in enumerate(segs):
        g = grams(norm(s["text"]))
        if not g:
            continue
        sc = len(rg & g) / len(rg) if rg else 0
        scored.append((sc, i))
    scored.sort(reverse=True)
    out = []
    for sc, i in scored[:k]:
        chunk = segs[i]["text"]
        if i + 1 < len(segs):
            chunk += segs[i + 1]["text"]
        out.append(chunk[:1200])
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--in", dest="inp", default=str(ROOT / "out" / "evidence" / "rules_final.jsonl"))
    ap.add_argument("--out", default=str(ROOT / "out" / "evidence" / "rules_aligned.jsonl"))
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()

    rows = [json.loads(l) for l in Path(args.inp).read_text(encoding="utf-8").splitlines() if l.strip()]
    out = Path(args.out)
    done = {}
    if out.exists():
        for l in out.read_text(encoding="utf-8").splitlines():
            if l.strip():
                d = json.loads(l)
                done[(d["rule"], json.dumps(d["locator"], sort_keys=True))] = d

    def key(r):
        return (r["rule"], json.dumps(r["locator"], sort_keys=True))

    todo = [r for r in rows if not r.get("quote_found") and key(r) not in done]
    if args.limit:
        todo = todo[:args.limit]

    cache = {}
    fixed = 0
    fresh = not out.exists()
    with open(out, "a", encoding="utf-8", newline="\n") as f:
        if fresh:
            for r in rows:
                if r.get("quote_found"):
                    f.write(json.dumps(r, ensure_ascii=False) + "\n")
        for i, r in enumerate(todo, 1):
            cands = []
            for src in (r.get("sources") or [])[:4]:
                cands += candidates(r["rule"], load_segments(src.get("source"), src.get("file"), cache))
            if not cands:
                continue
            prompt = "规则：%s\n\n候选片段：\n%s" % (r["rule"], "\n---\n".join(cands[:4]))
            quote = None
            try:
                d = llm.parse_json(llm.chat([
                    {"role": "system", "content": SYSTEM},
                    {"role": "user", "content": prompt},
                ]))
                quote = d.get("quote")
            except Exception as e:
                print("[err]", str(e)[:60], flush=True)
            if quote and isinstance(quote, str):
                qn = norm(quote)
                if qn and any(qn in norm(c) for c in cands):
                    r = dict(r)
                    r["quote"] = quote
                    r["quote_found"] = True
                    r["aligned_by_llm"] = True
                    fixed += 1
                else:
                    r = dict(r)
                    r["aligned_by_llm"] = False
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
            if i % 50 == 0:
                f.flush()
                print("aligned", i, "fixed", fixed, flush=True)

    print("todo", len(todo), "fixed", fixed)


if __name__ == "__main__":
    main()
