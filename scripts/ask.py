# -*- coding: utf-8 -*-
"""attest ask：把"问题"变成"证据包裹"，可选让 LLM 基于包裹作答。

设计要点：
- 默认不调 LLM，只做检索 + 拼装（确定性、免费、可复现）；
- 每条证据带出处（source/file/time 或 page），回答里的编号能点回原文；
- 片段用最小句窗，不是整块 900 字；
- 同一出处只保留一条，避免把同一个说法塞 5 遍。

用法：
  python -m scripts.ask "移动止损在什么情况下做"
  python -m scripts.ask "银行线" --k 6 --json
  python -m scripts.ask "PB 信号强弱" --llm          # 需要 DEEPSEEK_API_KEY
"""
import argparse
import json
import os
import re
import sys
import unicodedata
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

from src.core.paths import app_root as _app_root  # noqa: E402
ROOT = _app_root()
sys.path.insert(0, str(ROOT))

PUNCT = re.compile(r"[\s，。？！、；：,.;:!?（）()\[\]【】\"'·…—\-]+")


def norm(t):
    return PUNCT.sub("", unicodedata.normalize("NFKC", t or ""))


QUESTION_WORDS = ["在什么情况下", "什么情况下", "为什么", "怎么样", "怎么", "如何", "是否",
                  "可以", "应该", "需要", "哪些", "多少", "有没有", "是不是", "什么", "吗", "呢",
                  "的", "了", "是", "在", "和", "与", "或", "我", "你"]


def terms(query):
    """把自然语言问句拆成可用于检索的词（>=3 字，FTS5 trigram 的下限）。"""
    q = norm(query)
    for w in QUESTION_WORDS:
        q = q.replace(w, " ")
    parts = [x for x in q.split() if len(x) >= 3]
    if not parts:
        parts = [norm(query)] if len(norm(query)) >= 3 else []
    # 长词再补几个 4 字窗口，提升召回
    extra = []
    for x in parts:
        if len(x) > 6:
            extra.extend(x[i:i + 4] for i in range(0, len(x) - 3, 3))
    return (parts + extra)[:8]


def _windows(text, query, max_sent=2):
    """在命中段里挑最贴近 query 的 1-2 句，避免整块塞进上下文。"""
    from scripts.tighten_quotes import best_window, grams
    span, score = best_window(grams(norm(query)), text, max_sent=max_sent)
    return (span[2], score) if span else (text, 0.0)


def retrieve(query, k=6):
    from scripts import quote_index as qi
    merged = {}
    for term in terms(query):
        for rank, h in enumerate(qi.search(term, limit=k * 3)):
            key = (h["source"], h["file"], h["label"])
            rec = merged.setdefault(key, {"hit": h, "score": 0.0, "n": 0})
            rec["score"] += 1.0 / (rank + 1)
            rec["n"] += 1
    ordered = sorted(merged.values(), key=lambda r: (-r["n"], -r["score"]))
    hits = [r["hit"] for r in ordered]
    seen = set()
    out = []
    for h in hits:
        key = (h["source"], h["file"], h["label"])
        if key in seen:
            continue
        seen.add(key)
        span, score = _windows(h["text"], query)
        out.append({
            "source": h["source"],
            "file": h["file"],
            "label": h["label"],
            "text": span,
            "score": round(score, 3),
            "full_text": h["text"],
        })
        if len(out) >= k:
            break
    return out


def pack_text(query, rows):
    lines = ["## 问题", query, "", "## 证据（按相关度）", ""]
    for i, r in enumerate(rows, 1):
        where = "%s / %s" % (r["source"], r["file"])
        if r["label"]:
            where += " / %s" % r["label"]
        lines.append("[%d] %s" % (i, where))
        for para in (r["text"] or "").split("\n"):
            para = para.strip()
            if para:
                lines.append("    " + para)
        lines.append("")
    return "\n".join(lines)


def ask_llm(query, rows, timeout=60):
    from src.core import llm as llm_mod
    context = pack_text(query, rows)
    messages = [
        {"role": "system", "content": "你只依据用户提供的证据回答。每条结论后面用 [编号] 标注依据；"
                                      "证据不足就直说不知道，不要补课外知识。"},
        {"role": "user", "content": context + "\n请用中文回答，3-6 句，必须带 [编号] 引用。"},
    ]
    return llm_mod.chat(messages, temperature=0.0, timeout=timeout)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("query", nargs="+", help="问题或关键词")
    ap.add_argument("--k", type=int, default=6, help="取几条证据（默认 6）")
    ap.add_argument("--json", action="store_true", help="输出 JSON（给程序用）")
    ap.add_argument("--llm", action="store_true", help="用 LLM 基于证据作答（需要 API key）")
    args = ap.parse_args()

    query = " ".join(args.query).strip()
    rows = retrieve(query, args.k)

    if args.json:
        print(json.dumps({"query": query, "evidence": rows}, ensure_ascii=False, indent=2))
        return 0 if rows else 2

    if not rows:
        print("没有找到相关证据。换个说法，或先跑 attest index 重建索引。")
        return 2

    print(pack_text(query, rows))

    if args.llm:
        if not os.getenv("DEEPSEEK_API_KEY"):
            print("（跳过大模型作答：没有 DEEPSEEK_API_KEY）")
            return 0
        print("## 回答")
        print(ask_llm(query, rows))
    return 0


if __name__ == "__main__":
    sys.exit(main())
