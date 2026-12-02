# -*- coding: utf-8 -*-
"""ASR-only 批处理：视频 → out/asr_sv/<name>.jsonl（不调用 LLM）。

单独成脚本是为了先把转写跑完，再做主题分类；主流程 text 模式会调用 LLM。
"""
import argparse
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from scripts.jobs_open import ensure_panel
from src.video import asr_sensevoice

VIDEO_EXT = ("*.mp4", "*.ts", "*.wmv", "*.f4v", "*.avi", "*.mkv", "*.mov")


def _one(job):
    video, outdir, resume = job
    video = Path(video)
    outdir = Path(outdir)
    target = outdir / (video.stem + ".jsonl")
    if resume and target.exists() and target.stat().st_size > 0:
        return video.name, -1
    try:
        segs = asr_sensevoice.transcribe(video, outdir)
        return video.name, sum(len(s["text"]) for s in segs)
    except Exception as e:  # 单个视频失败不拖垮整批
        return video.name, -2, str(e)[:200]


def main():
    ap = argparse.ArgumentParser(description="SenseVoice 批量转写（不调用 LLM）")
    ap.add_argument("--in", dest="inp", required=True)
    ap.add_argument("--out", required=True, help="ASR 输出目录（每个视频一个 jsonl）")
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--no-resume", dest="resume", action="store_false", default=True)
    args = ap.parse_args()

    ensure_panel()

    videos = []
    for pat in VIDEO_EXT:
        videos.extend(sorted(Path(args.inp).glob(pat)))
    if args.limit:
        videos = videos[:args.limit]
    if not videos:
        raise SystemExit("没有找到视频")

    outdir = Path(args.out)
    outdir.mkdir(parents=True, exist_ok=True)
    jobs = [(str(v), str(outdir), args.resume) for v in videos]

    total = 0
    with ProcessPoolExecutor(max_workers=max(1, args.workers)) as ex:
        failed = 0
        for r in ex.map(_one, jobs):
            name, chars = r[0], r[1]
            if chars == -1:
                print("[skip]", name, flush=True)
            elif chars == -2:
                failed += 1
                print("[FAIL] %s  %s" % (name, r[2]), flush=True)
            else:
                total += chars
                print("[done] %s  %d chars" % (name, chars), flush=True)
    print(json.dumps({"videos": len(videos), "chars": total, "failed": failed}, ensure_ascii=False))


if __name__ == "__main__":
    main()
