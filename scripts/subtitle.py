# -*- coding: utf-8 -*-
"""字幕导出：ASR 分段 → SRT / WebVTT。

用法：
  attest subtitle --in <视频|jsonl|目录> [--format srt|vtt] [--out <文件或目录>]
视频会先转写（本地 SenseVoice）；已转写过的直接读 jsonl，不重复跑模型。
"""
import argparse
import json
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

from src.core.paths import app_root  # noqa: E402
from src.core.subtitle import write_captions  # noqa: E402

ROOT = app_root()
ASR_DIR = ROOT / "out" / "asr_sv"
VIDEO_EXT = (".mp4", ".ts", ".wmv", ".f4v", ".avi", ".mkv", ".mov")


def read_jsonl(p):
    rows = []
    for line in Path(p).read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            rows.append(json.loads(line))
    return rows


def transcribe(video, outdir):
    from src.video import asr_sensevoice
    outdir.mkdir(parents=True, exist_ok=True)
    cache = outdir / (Path(video).stem + ".jsonl")
    if cache.exists() and cache.stat().st_size > 0:
        return read_jsonl(cache)
    segs = asr_sensevoice.transcribe(Path(video), outdir)
    return segs


def main():
    ap = argparse.ArgumentParser(description="把转写结果导出为字幕（SRT / VTT）")
    ap.add_argument("--in", dest="inp", required=True, help="视频 / jsonl / 目录")
    ap.add_argument("--format", choices=("srt", "vtt"), default="srt")
    ap.add_argument("--out", default="", help="输出文件或目录（默认与输入同目录）")
    ap.add_argument("--max-chars", type=int, default=42, help="单行最多字符数")
    args = ap.parse_args()

    src = Path(args.inp).expanduser()
    if not src.exists():
        print("找不到输入：%s" % src)
        return 2

    fmt = args.format
    jobs = []
    if src.is_dir():
        for p in sorted(src.rglob("*")):
            if p.suffix.lower() in VIDEO_EXT or p.suffix == ".jsonl":
                jobs.append(p)
    else:
        jobs.append(src)

    out_arg = Path(args.out).expanduser() if args.out else None
    done = 0
    for item in jobs:
        if item.suffix == ".jsonl":
            segs = read_jsonl(item)
            base = item.with_suffix("")
        else:
            segs = transcribe(item, ASR_DIR / "subtitle")
            base = item.with_suffix("")
        if out_arg and (len(jobs) == 1) and out_arg.suffix.lower() in (".srt", ".vtt"):
            target = out_arg
        elif out_arg:
            out_arg.mkdir(parents=True, exist_ok=True)
            target = out_arg / (base.name + "." + fmt)
        else:
            target = item.parent / (base.name + "." + fmt)
        if not segs:
            print("[skip] %s（没有转写内容）" % item.name)
            continue
        write_captions(segs, target, fmt, args.max_chars)
        print("[ok] %s → %s（%d 条）" % (item.name, target.name, len(segs)))
        done += 1

    print("完成：%d 个字幕" % done)
    return 0 if done else 1


if __name__ == "__main__":
    sys.exit(main())
