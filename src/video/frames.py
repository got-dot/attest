import json
import subprocess
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from src.core import config, llm, proc

CHART_PROMPT = Path(__file__).with_name("chart_prompt.md").read_text(encoding="utf-8")
INTERVAL = 5       # 密抽：每 5 秒 1 帧
COARSE_EVERY = 1   # 粗筛：每 5 秒判 1 次，提高图表段覆盖


def format_seconds(sec):
    if sec is None:
        return None
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = sec % 60
    return f"{h:02d}:{m:02d}:{s:06.3f}"


def video_duration(video):
    r = proc.run_hidden(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(video)],
        capture_output=True,
        text=True,
    )
    try:
        return float(r.stdout.strip())
    except Exception:
        return None


def extract_frames(video, out_dir, prefix, interval=INTERVAL):
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    marker = out / f"{prefix}.frames.done"
    existing = sorted(out.glob(f"{prefix}_*.png"))

    # 关键：只有 .frames.done 才代表该视频抽帧完整；不能看到任意 PNG 就跳过。
    if marker.exists() and existing:
        return existing
    if marker.exists() and not existing:
        marker.unlink(missing_ok=True)

    # 没有完整标记：清掉该视频的半成品，只重做这一课/这一个视频。
    for p in existing:
        p.unlink(missing_ok=True)

    proc.run_hidden(
        [
            "ffmpeg", "-hide_banner", "-loglevel", "error", "-i", str(video),
            "-vf", f"fps=1/{interval}", "-q:v", "2", str(out / f"{prefix}_%05d.png"),
        ],
        capture_output=True,
        text=True,
    )
    frames = sorted(out.glob(f"{prefix}_*.png"))
    if frames:
        marker.write_text(
            json.dumps(
                {"prefix": prefix, "video": video.name, "frames": len(frames), "interval": interval},
                ensure_ascii=False,
            )
            + "\n",
            encoding="utf-8",
        )
    return frames


def is_chart(frame):
    msgs = llm.vision_messages(CHART_PROMPT, frame, user_text="只回答 yes 或 no。")
    ans = llm.chat(msgs, model=config.VISION_MODEL, max_tokens=8).strip().lower()
    return ans.startswith("yes") or ans.startswith("是")


def classify(frames, workers=8):
    picks = frames[::COARSE_EVERY]
    results = {}
    with ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
        futs = {ex.submit(is_chart, f): f for f in picks}
        for fut in as_completed(futs):
            f = futs[fut]
            try:
                results[f.name] = fut.result()
            except Exception:
                results[f.name] = None
    return results


def build_segments(frames, results, interval=INTERVAL, coarse_every=COARSE_EVERY):
    segs = []
    for i, f in enumerate(frames):
        if i % coarse_every:
            continue
        t = i * interval
        end = t + interval * coarse_every
        if results.get(f.name):
            if segs and t <= segs[-1][1] + interval:
                segs[-1] = (segs[-1][0], max(segs[-1][1], end))
            else:
                segs.append((t, end))
    return segs


def _skipped(segs, duration):
    if not segs:
        return [(0.0, duration)] if duration else []
    out = []
    cur = 0.0
    for a, b in segs:
        if a > cur:
            out.append((cur, a))
        cur = max(cur, b)
    if duration and cur < duration:
        out.append((cur, duration))
    return out


def build_index(videos, frames_out, index_out, limit=0, workers=8, prefix=None):
    frames_out = Path(frames_out)
    index = []
    coverage = []
    for idx, v in enumerate(videos, 1):
        if limit and idx > limit:
            break
        stem = f"{prefix}_{idx:02d}" if prefix else f"v{idx:02d}"
        frames = extract_frames(v, frames_out, stem)
        if not frames:
            coverage.append({"video": v.name, "status": "no_frames"})
            continue
        res = classify(frames, workers=workers)
        segs = build_segments(frames, res)
        kept = 0
        for i, f in enumerate(frames):
            t = i * INTERVAL
            in_chart = any(a <= t < b for a, b in segs)
            if in_chart:
                kept += 1
            index.append(
                {
                    "frame": f.name,
                    "video": v.name,
                    "seconds": t,
                    "time": format_seconds(t),
                    "is_chart": in_chart,
                }
            )
        dur = video_duration(v)
        coverage.append(
            {
                "video": v.name,
                "duration": dur,
                "frames": len(frames),
                "kept": kept,
                "segments": segs,
                "skipped": _skipped(segs, dur),
                "max_gap": INTERVAL,
            }
        )
    Path(index_out).parent.mkdir(parents=True, exist_ok=True)
    Path(index_out).write_text(json.dumps(index, ensure_ascii=False, indent=2), encoding="utf-8")
    return index, coverage
