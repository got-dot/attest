# -*- coding: utf-8 -*-
"""LLM 精细分类：每个视频 → 时间段（主题 + 摘要 + 规则候选）。

用法：
  python -m scripts.classify --in out/asr_sv/09 --out out/asr_sv/09/_classified --limit 1
  python -m scripts.classify --in out/asr_sv/09 --out out/asr_sv/09/_classified --dry-run
"""
import argparse
import json
import sys
from pathlib import Path

from src.core import llm

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
from scripts.glossary import is_noise, normalize
from src.core import profile
from scripts.jobs_open import ensure_panel

TOPICS = profile.topics()

SYSTEM = """你是%s。用户给你一段课程转写（每行 [mm:ss] 文本），
你要按内容切分并分类，输出严格 JSON，不要解释。

主题只能从这个列表选：%s

输出格式：
{"summary": "整段课程一句话总结",
 "segments": [{"start": "mm:ss", "end": "mm:ss", "topic": "主题",
               "summary": "这一小段讲了什么（20-40字）",
               "rules": ["可复述的规则/要点，没有就空数组"]}]}

要求：
- 按语义切分，每段 1-5 分钟，不要每 30 秒切一次；
- 只写转写里确实说了的内容，不要补充；
- 音乐、段子、打招呼、设备调试等标 topic=其他，summary 写“非课程内容”；
- 数字、比例、点位要保留原样。""" % (profile.prompt_role(), "、".join(TOPICS))


def fmt(sec):
    m, s = divmod(int(sec), 60)
    return "%02d:%02d" % (m, s)


def load_video(p: Path):
    segs = [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]
    out = []
    for s in segs:
        t = normalize(s["text"])
        if is_noise(t):
            continue
        out.append({"start": s["start"], "end": s["end"], "text": t})
    return out


def build_prompt(segs):
    lines = []
    for s in segs:
        lines.append("[%s-%s] %s" % (fmt(s["start"]), fmt(s["end"]), s["text"]))
    return "课程转写如下：\n" + "\n".join(lines)


def classify(segs, chunks=3):
    """长视频分段调用，避免超出上下文。"""
    n = max(1, chunks)
    size = (len(segs) + n - 1) // n
    results = []
    summary = []
    for i in range(0, len(segs), size):
        part = segs[i:i + size]
        content = llm.chat([
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": build_prompt(part)},
        ])
        data = llm.parse_json(content)
        summary.append(data.get("summary") or "")
        results.extend(data.get("segments") or [])
    return {"summary": " ".join(x for x in summary if x), "segments": results}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--in", dest="inp", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--chunks", type=int, default=3, help="每个视频分几次调用")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--resume", action="store_true", default=True)
    args = ap.parse_args()

    if not args.dry_run:
        ensure_panel()

    inp, out = Path(args.inp), Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    files = [p for p in sorted(inp.glob("*.jsonl")) if not p.name.startswith("_")]
    if args.limit:
        files = files[:args.limit]

    total_chars = 0
    for p in files:
        segs = load_video(p)
        total_chars += sum(len(s["text"]) for s in segs)
        if args.dry_run:
            print("%-40s %5d 段 %6d 字" % (p.stem[:40], len(segs), sum(len(s["text"]) for s in segs)))
            continue
        target = out / (p.stem + ".json")
        if not segs:
            target.write_text(json.dumps({"file": p.stem, "summary": "", "segments": []},
                                         ensure_ascii=False), encoding="utf-8")
            print("[empty]", p.stem)
            continue
        if args.resume and target.exists():
            print("[skip]", p.stem)
            continue
        data = classify(segs, args.chunks)
        data["file"] = p.stem
        target.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        print("[done] %-36s %2d 段" % (p.stem[:36], len(data["segments"])), flush=True)

    if args.dry_run:
        print("\n合计 %d 视频 / %d 字；粗估约 ¥%.1f（按 1 字≈1 token、¥1/M 输入 + ¥2/M 输出）"
              % (len(files), total_chars, total_chars / 1e6 * 3))


if __name__ == "__main__":
    main()
