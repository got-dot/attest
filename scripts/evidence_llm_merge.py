# -*- coding: utf-8 -*-
"""LLM 语义判同：把同主题、同意思的规则合成一条，保留全部出处。

输入 out/evidence/rules_unreviewed.jsonl
输出 out/evidence/rules_semantic.jsonl（或 --merge-into 指定文件，替换对应主题）

鲁棒性：模型偶尔会陷入重复输出（如反复输出同一对编号）直到截断；
检测到解析失败时自动把批次对半拆再试，最小 8 条。
"""
import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

from src.core import llm

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

from src.core.paths import app_root as _app_root  # noqa: E402
ROOT = _app_root()

SYSTEM = """你是交易课程规则的整理员。用户给你一批规则（编号 + 文本），
请判断哪些规则表达的是**同一意思**，可以合并成一条。

只合并真正同义的（说的同一件事、同一条件、同一结论）；
以下情况**不要**合并：
- 数字/比例不同（2% vs 5%）；
- 条件不同（银行线上 vs 银行线下）；
- 一个肯定一个否定；
- 一个是总则、一个是特例。

输出严格 JSON：{"clusters": [[编号,...],[编号,...], ...]}
每条规则必须出现且只出现一次；不能合并的单独成组。
不要输出任何解释，不要重复输出同一组编号。"""


def cluster_part(part, depth=0):
    listing = "\n".join("%d. %s" % (r["_id"], r["rule"][:120]) for r in part)
    try:
        content = llm.chat([
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": listing},
        ], max_tokens=2048)
        data = llm.parse_json(content)
        clusters = data.get("clusters") or []
        ids = [i for c in clusters for i in c]
        # 防重复/漏项
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate ids")
        return clusters
    except Exception as e:
        if len(part) > 8:
            mid = len(part) // 2
            print("[split]", len(part), "->", depth + 1, str(e)[:60], flush=True)
            return cluster_part(part[:mid], depth + 1) + cluster_part(part[mid:], depth + 1)
        return [[r["_id"]] for r in part]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--in", dest="inp", default=str(ROOT / "out" / "evidence" / "rules_unreviewed.jsonl"))
    ap.add_argument("--out", default=str(ROOT / "out" / "evidence"))
    ap.add_argument("--batch", type=int, default=30)
    ap.add_argument("--topics", nargs="*")
    ap.add_argument("--merge-into", default=None)
    args = ap.parse_args()

    rows = [json.loads(l) for l in Path(args.inp).read_text(encoding="utf-8").splitlines() if l.strip()]
    by_topic = defaultdict(list)
    for i, r in enumerate(rows):
        r["_id"] = i
        by_topic[r.get("topic") or "其他"].append(r)
    if args.topics:
        by_topic = {k: v for k, v in by_topic.items() if k in args.topics}

    new_rows = []
    for topic, items in by_topic.items():
        items.sort(key=lambda r: -len(r["rule"]))
        index = {r["_id"]: r for r in items}
        for start in range(0, len(items), args.batch):
            part = items[start:start + args.batch]
            clusters = cluster_part(part)
            for cluster in clusters:
                ids = [i for i in cluster if i in index]
                if not ids:
                    continue
                rep = max((index[i] for i in ids), key=lambda r: len(r["rule"]))
                new_rows.append({
                    "topic": topic,
                    "rule": rep["rule"],
                    "variants": len(ids),
                    "sources": [{"source": index[i].get("source"), "file": index[i].get("file"),
                                 "start": index[i].get("start"), "end": index[i].get("end")} for i in ids],
                })
        print("[topic]", topic, len(items), flush=True)

    outdir = Path(args.out)
    if args.merge_into:
        target = Path(args.merge_into)
        kept = [json.loads(l) for l in target.read_text(encoding="utf-8").splitlines()
                if l.strip() and json.loads(l).get("topic") not in by_topic]
        merged = kept + new_rows
        with open(target, "w", encoding="utf-8", newline="\n") as f:
            for r in merged:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
        print("merged_into", target, "total", len(merged))
        new_rows = merged
    else:
        with open(outdir / "rules_semantic.jsonl", "w", encoding="utf-8", newline="\n") as f:
            for r in new_rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
        cnt = Counter(r["topic"] for r in new_rows)
        md = ["# LLM 语义判同结果", "", "| 主题 | 合并后 |", "|---|---:|"]
        for t, n in cnt.most_common():
            md.append("| %s | %d |" % (t, n))
        md += ["| **合计** | **%d** |" % len(new_rows), ""]
        (outdir / "_semantic.md").write_text("\n".join(md), encoding="utf-8")
        print("in", len(rows), "out", len(new_rows))

    if args.topics:
        cnt = Counter(r["topic"] for r in new_rows)
        print(dict(cnt))


if __name__ == "__main__":
    main()
