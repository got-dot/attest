# -*- coding: utf-8 -*-
"""把 ASR 分段转成字幕（SRT / WebVTT）。纯文本处理，不碰模型。"""
from pathlib import Path


def _ts(sec, sep=","):
    sec = max(0.0, float(sec))
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    ms = int(round((s - int(s)) * 1000))
    if ms == 1000:
        ms, s = 0, int(s) + 1
    return "%02d:%02d:%02d%s%03d" % (int(h), int(m), int(s), sep, ms)


def split_text(text, max_chars=42):
    """按标点/长度切行，尽量不把一句话拆断。"""
    text = (text or "").strip()
    if len(text) <= max_chars:
        return [text] if text else []
    parts, buf = [], ""
    for ch in text:
        buf += ch
        if ch in "，。！？；、,.!?;" and len(buf) >= max_chars:
            parts.append(buf)
            buf = ""
        elif len(buf) >= max_chars * 1.6:
            parts.append(buf)
            buf = ""
    if buf:
        parts.append(buf)
    return [p.strip() for p in parts if p.strip()]


def _chunks(segs, max_chars):
    """把过长的分段按字数比例重新分配时间，产出 (start, end, line)。"""
    out = []
    for seg in segs:
        lines = split_text(seg.get("text", ""), max_chars)
        if not lines:
            continue
        start, end = float(seg.get("start", 0)), float(seg.get("end", 0))
        total = sum(len(x) for x in lines) or 1
        total_t = max(end - start, 0.001)
        acc = 0
        for line in lines:
            s = start + total_t * (acc / total)
            acc += len(line)
            e = start + total_t * (acc / total)
            out.append((s, e, line))
    return out


def to_srt(segs, max_chars=42):
    blocks = []
    for i, (s, e, line) in enumerate(_chunks(segs, max_chars), 1):
        blocks.append("%d\n%s --> %s\n%s\n" % (i, _ts(s), _ts(e), line))
    return "\n".join(blocks)


def to_vtt(segs, max_chars=42):
    blocks = ["WEBVTT\n"]
    for i, (s, e, line) in enumerate(_chunks(segs, max_chars), 1):
        blocks.append("%d\n%s --> %s\n%s\n" % (i, _ts(s, "."), _ts(e, "."), line))
    return "\n".join(blocks)


def write_captions(segs, out_path, fmt="srt", max_chars=42):
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    body = to_srt(segs, max_chars) if fmt == "srt" else to_vtt(segs, max_chars)
    out_path.write_text(body, encoding="utf-8")
    return out_path
