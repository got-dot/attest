# -*- coding: utf-8 -*-
"""文档分类：读 out/doc_text/<source>/*.json → LLM 分段 → _classified/。

用法：python -m scripts.classify_docs --in out/doc_text/01_Robin课程 [--workers 3]
"""
import argparse
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from src.core import llm, profile
SYSTEM = """你是%s。用户给你一段文档（每行 [位置] 文本），
按内容切分并分类，输出严格 JSON。

主题只能从：%s

输出格式：
{"summary": "整篇一句话总结",
 "segments": [{"start": "位置", "end": "位置", "topic": "主题",
               "summary": "这一小段讲了什么（20-40字）",
               "rules": ["可复述的规则/要点，没有就空数组"]}]}

要求：
- start/end 必须原样使用输入里方括号中的“位置”（如 p12、s3、c7），不要编造时间；
- 只写文档里确实说了的内容；
- 数字、比例、点位保留原样。""" % (profile.prompt_role(), "、".join(profile.topics()))
from scripts.jobs_open import ensure_panel

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

MAX_CHARS = 8000
DEFAULT_SKIP = list(profile.skip_patterns())


def build(segs):
    return "文档内容如下（[位置] 文本）：\n" + "\n".join(
        "[%s-%s] %s" % (s["start"], s["end"], s["text"]) for s in segs)


def split(segs, limit=MAX_CHARS):
    parts, cur, n = [], [], 0
    for s in segs:
        if n + len(s["text"]) > limit and cur:
            parts.append(cur)
            cur, n = [], 0
        cur.append(s)
        n += len(s["text"])
    if cur:
        parts.append(cur)
    return parts


def run_part(part):
    content = llm.chat([
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": build(part)},
    ])
    return llm.parse_json(content)


def safe(part):
    try:
        return run_part(part), []
    except Exception as e:
        if len(part) > 1 and sum(len(x["text"]) for x in part) > 2500:
            mid = len(part) // 2
            a, ea = safe(part[:mid])
            b, eb = safe(part[mid:])
            return {"summary": " ".join(filter(None, [a.get("summary"), b.get("summary")])),
                    "segments": (a.get("segments") or []) + (b.get("segments") or [])}, ea + eb
        return {"summary": "", "segments": []}, [str(e)[:160]]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--in", dest="inp", required=True)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--workers", type=int, default=1)
    ap.add_argument("--skip", nargs="*", default=DEFAULT_SKIP)
    args = ap.parse_args()

    base = Path(args.inp)
    files = sorted(p for p in base.glob("*.json")
                   if not p.name.startswith("_")
                   and not any(k in p.stem for k in args.skip))
    if args.limit:
        files = files[:args.limit]
    outdir = base / "_classified"
    outdir.mkdir(exist_ok=True)

    if args.dry_run:
        total = 0
        for p in files:
            data = json.loads(p.read_text(encoding="utf-8"))
            c = sum(len(s["text"]) for s in data["segments"])
            total += c
            print("%-50s %3d 段 %7d 字" % (p.stem[:50], len(data["segments"]), c))
        print("合计 %d 文件 / %d 字；粗估约 ¥%.1f" % (len(files), total, total / 1e6 * 3))
        return

    ensure_panel()

    def process(p):
        data = json.loads(p.read_text(encoding="utf-8"))
        segs = data["segments"]
        target = outdir / (p.stem + ".json")
        if not segs:
            target.write_text(json.dumps({"file": data["file"], "segments": []}, ensure_ascii=False),
                              encoding="utf-8")
            print("[empty]", p.stem)
            return
        if target.exists():
            print("[skip]", p.stem)
            return
        results, summaries, errors = [], [], []
        for part in split(segs):
            d, err = safe(part)
            summaries.append(d.get("summary") or "")
            results.extend(d.get("segments") or [])
            errors.extend(err)
        target.write_text(json.dumps({
            "file": data["file"], "kind": data.get("kind"),
            "summary": " ".join(x for x in summaries if x), "segments": results,
            "errors": errors,
        }, ensure_ascii=False, indent=1), encoding="utf-8")
        print("[done] %-40s %3d 段" % (p.stem[:40], len(results)), flush=True)

    if args.workers > 1:
        with ThreadPoolExecutor(max_workers=args.workers) as ex:
            list(ex.map(process, files))
    else:
        for p in files:
            process(p)


if __name__ == "__main__":
    main()
