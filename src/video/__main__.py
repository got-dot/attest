import argparse
import hashlib
import json
import os
import subprocess
import tempfile
import threading
from pathlib import Path

os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")
os.environ.setdefault("HF_HUB_DISABLE_XET", "1")

from src.core import config, llm, proc, runner, validate
from src.core.schema import Content, Item, Locator, Source, Validator
from src.video import frames as frames_mod

PROMPT = Path(__file__).with_name("prompt.md").read_text(encoding="utf-8")
_MODEL = None
# 中文首选 SenseVoice（30s 分块）；whisper 保留可回退
ASR_BACKEND = os.environ.get("EXTRACT_ASR", "sensevoice")


def format_seconds(sec):
    if sec is None:
        return None
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = sec % 60
    return f"{h:02d}:{m:02d}:{s:06.3f}"


def _clean_opt(v):
    if v is None:
        return None
    s = str(v).strip()
    if s == "" or s.lower() in {"null", "none", "未提及", "无"}:
        return None
    return s


def load_asr(path):
    segs = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            segs.append(json.loads(line))
    return segs


def get_model():
    global _MODEL
    if _MODEL is None:
        from faster_whisper import WhisperModel
        _threads = int(os.environ.get("ASR_CPU_THREADS", "8"))
        _name = os.environ.get("EXTRACT_ASR_MODEL", "large-v3")
        _MODEL = WhisperModel(_name, device="cpu", compute_type="int8", cpu_threads=_threads)
    return _MODEL


def transcribe(video, asr_out):
    """raw 视频 → ASR（本管线自己的缓存，不读旧项目的 ASR）。"""
    if ASR_BACKEND == "sensevoice":
        from src.video import asr_sensevoice
        return asr_sensevoice.transcribe(video, asr_out)
    model = get_model()
    src = str(video)
    tmp = None
    if Path(video).suffix.lower() in {".wmv", ".f4v"}:
        h = hashlib.md5(str(video).encode("utf-8")).hexdigest()[:8]
        tmp = Path(tempfile.gettempdir()) / f"asr_{h}.wav"
        r = proc.run_hidden(
            [
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-i", str(video), "-vn", "-ac", "1", "-ar", "16000", str(tmp),
            ],
            capture_output=True,
            text=True,
        )
        if r.returncode != 0:
            raise RuntimeError("ffmpeg wmv/f4v 转 wav 失败：" + (r.stderr or "")[-800:])
        src = str(tmp)
    try:
        segments, _ = model.transcribe(src, language="zh", word_timestamps=True)
        out = [{"start": round(s.start, 2), "end": round(s.end, 2), "text": s.text} for s in segments]
    finally:
        if tmp is not None:
            try:
                tmp.unlink(missing_ok=True)
            except Exception:
                pass
    if asr_out:
        Path(asr_out).mkdir(parents=True, exist_ok=True)
        p = Path(asr_out) / (video.stem + ".jsonl")
        with open(p, "w", encoding="utf-8", newline="\n") as f:
            for s in out:
                f.write(json.dumps(s, ensure_ascii=False) + "\n")
    return out


def ensure_frames(video, frames_out, idx):
    """raw 视频 → 每 15 秒 1 帧（旧版；frames 模式改用 frames.py 的 5 秒密抽）。"""
    out = Path(frames_out)
    out.mkdir(parents=True, exist_ok=True)
    prefix = f"v{idx:02d}"
    if any(out.glob(f"{prefix}_*.png")):
        return
    proc.run_hidden(
        [
            "ffmpeg", "-hide_banner", "-loglevel", "error", "-i", str(video),
            "-vf", "fps=1/15", "-q:v", "2", str(out / f"{prefix}_%03d.png"),
        ],
        capture_output=True,
        text=True,
    )


def windows_from_segments(segs, max_chars=2000):
    cur, start, end, chars = [], None, None, 0
    for s in segs:
        t = (s.get("text") or "").strip()
        if not t:
            continue
        if len(t) > max_chars:
            if cur:
                yield {"start": start, "end": end, "text": "\n".join(cur)}
                cur, start, chars = [], None, 0
            # 超长单段按 max_chars 切开，避免单个处理单元过大
            for off in range(0, len(t), max_chars):
                chunk = t[off:off + max_chars]
                yield {"start": s.get("start"), "end": s.get("end"), "text": chunk}
            continue
        if start is None:
            start = s.get("start")
        cur.append(t)
        chars += len(t)
        end = s.get("end")
        if chars >= max_chars:
            yield {"start": start, "end": end, "text": "\n".join(cur)}
            cur, start, chars = [], None, 0
    if cur:
        yield {"start": start, "end": end, "text": "\n".join(cur)}


def build_units(videos, asr_out, need=None):
    units = []
    for v in videos:
        ap = Path(asr_out) / (v.stem + ".jsonl") if asr_out else None
        if ap and ap.exists():
            segs = load_asr(ap)
        else:
            print(f"[video] 转录中（raw → ASR）：{v.name}", flush=True)
            segs = transcribe(v, asr_out)
        for i, w in enumerate(windows_from_segments(segs), 1):
            units.append(
                {
                    "video": v.name,
                    "stem": v.stem,
                    "win_idx": i,
                    "start": w["start"],
                    "end": w["end"],
                    "text": w["text"],
                }
            )
            if need and len(units) >= need:
                return units
    return units


def process(unit, seen, lock):
    messages = [
        {"role": "system", "content": PROMPT},
        {"role": "user", "content": unit["text"]},
    ]
    data = llm.chat_json(messages)
    out = []
    for idx, r in enumerate(data.get("items") or [], 1):
        quote = (r.get("raw_quote") or "").strip()
        if not quote:
            continue
        q = _clean_opt(r.get("quantification"))
        e = _clean_opt(r.get("execution"))
        dims = [str(x) for x in (r.get("dimensions") or [])]
        q_ok = validate.quote_in_source(quote, unit["text"])
        flags = []
        confidence = "medium"
        if not q_ok:
            flags.append("quote_not_found")
            confidence = "low"
        item = Item(
            item_id=f"video_{unit['stem']}_{unit['win_idx']:03d}_{idx:03d}",
            kind="video",
            source=Source(
                file=unit["video"],
                locator=Locator(video=unit["video"], seconds=unit["start"]),
                time=format_seconds(unit["start"]),
            ),
            content=Content(raw_quote=quote, visual_note=None),
            dimensions=dims,
            quantification=q,
            execution=e,
            speaker=None,
            confidence=confidence,
            flags=flags,
            review=bool(flags),
            validator=Validator(
                quote_in_source=q_ok,
                quant_in_source=(None if q is None else validate.quote_in_source(q, unit["text"])),
                exec_in_source=(None if e is None else validate.quote_in_source(e, unit["text"])),
                duplicate=False,
            ),
        )
        validate.mark_duplicate(item, seen, lock)
        out.append(item)
    return out


def main():
    ap = argparse.ArgumentParser(description="video: raw 视频 → items JSONL / 图表帧索引")
    ap.add_argument("--asr", choices=["sensevoice", "whisper"], default=None,
                    help="ASR 后端（默认 sensevoice；whisper 可回退）")
    ap.add_argument("--in", dest="inp", required=True, help="raw/01_Robin课程/09年/视频 或 Robin_18年 目录")
    ap.add_argument("--mode", choices=["text", "frames"], default="text")
    ap.add_argument("--asr-out", default="out/asr", help="本管线 ASR 缓存目录")
    ap.add_argument("--frames-out", default="out/frames", help="本管线抽帧目录")
    ap.add_argument("--index-out", default="out/frames_index.json", help="帧索引（含 is_chart）")
    ap.add_argument("--prefix", default=None, help="frames 模式帧名前缀；分组用 e18/ecourse/eother，默认 v01")
    ap.add_argument("--out", default=None, help="输出 items_video.jsonl（text 模式必填）")
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--limit", type=int, default=0, help="text=前 N 个窗口；frames=前 N 个视频；0=全量")
    ap.add_argument("--offset", type=int, default=0, help="text/frames：跳过排序后的前 N 个视频")
    ap.add_argument("--shard", type=int, default=0, help="分片编号（0..shards-1）")
    ap.add_argument("--shards", type=int, default=1, help="分片总数；>1 时按视频序号取模")
    ap.add_argument("--resume", action="store_true", default=True)
    ap.add_argument("--no-resume", dest="resume", action="store_false")
    args = ap.parse_args()

    if args.asr:
        globals()["ASR_BACKEND"] = args.asr

    videos = (
        sorted(Path(args.inp).glob("*.mp4"))
        + sorted(Path(args.inp).glob("*.ts"))
        + sorted(Path(args.inp).glob("*.wmv"))
    )
    if args.offset:
        videos = videos[args.offset:]
    if args.shards > 1:
        if not (0 <= args.shard < args.shards):
            raise SystemExit("--shard 必须在 0..shards-1")
        videos = [v for i, v in enumerate(videos) if i % args.shards == args.shard]
    if args.mode == "frames":
        _, coverage = frames_mod.build_index(
            videos, args.frames_out, args.index_out, limit=args.limit, workers=args.workers,
            prefix=args.prefix,
        )
        print(json.dumps(coverage, ensure_ascii=False, indent=2), flush=True)
        return
    if not args.out:
        raise SystemExit("--out is required in text mode")

    need = args.limit if args.limit and args.limit > 0 else None
    units = build_units(videos, args.asr_out, need=need)
    seen = validate.load_seen(args.out)
    lock = threading.Lock()

    stats = runner.run(
        units,
        lambda u: f"{u['stem']}:{u['win_idx']}",
        lambda u: process(u, seen, lock),
        args.out,
        args.out + ".failures.jsonl",
        workers=args.workers,
        limit=args.limit,
        resume=args.resume,
        label="video",
    )
    print(json.dumps(stats, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
