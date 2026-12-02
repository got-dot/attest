# -*- coding: utf-8 -*-
"""SenseVoice（sherpa-onnx）后端：视频 → 16k 单声道 → 30s 分块转写。

为什么分块：整段送进模型会严重掉字（实测 7 分钟视频 829 字 vs 分块 1627 字），
且分块后速度约快 5 倍。
"""
import hashlib
import os
import tempfile
import wave
from pathlib import Path

import numpy as np

from src.core import proc

from src.core.paths import app_root as _app_root  # noqa: E402
ROOT = _app_root()
MODEL = ROOT / ".cache" / "models" / "sensevoice" / "model.int8.onnx"
TOKENS = ROOT / ".cache" / "models" / "sensevoice" / "tokens.txt"
SR = 16000
CHUNK_SEC = int(os.environ.get("EXTRACT_SV_CHUNK", "30"))

_REC = None


def get_recognizer():
    global _REC
    if _REC is None:
        import sherpa_onnx

        if not MODEL.exists() or not TOKENS.exists():
            raise RuntimeError(f"SenseVoice 模型缺失：{MODEL} / {TOKENS}")
        _REC = sherpa_onnx.OfflineRecognizer.from_sense_voice(
            model=str(MODEL),
            tokens=str(TOKENS),
            num_threads=int(os.environ.get("ASR_CPU_THREADS", "8")),
            use_itn=True,
        )
    return _REC


def _to_wav(video: Path) -> Path:
    h = hashlib.md5(str(video).encode("utf-8")).hexdigest()[:10]
    wav = Path(tempfile.gettempdir()) / f"sv_{h}.wav"
    r = proc.run_hidden(
        [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-i", str(video), "-vn", "-ac", "1", "-ar", str(SR), "-f", "wav", str(wav),
        ],
        capture_output=True,
        text=True,
    )
    if r.returncode != 0:
        raise RuntimeError("ffmpeg 转 wav 失败：" + (r.stderr or "")[-800:])
    return wav


def transcribe(video, asr_out=None):
    video = Path(video)
    rec = get_recognizer()
    wav = _to_wav(video)
    try:
        with wave.open(str(wav), "rb") as w:
            raw = w.readframes(w.getnframes())
        samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    finally:
        try:
            wav.unlink(missing_ok=True)
        except Exception:
            pass

    step = CHUNK_SEC * SR
    out = []
    for i in range(0, len(samples), step):
        seg = samples[i:i + step]
        if len(seg) < SR // 2:
            continue
        st = rec.create_stream()
        st.accept_waveform(SR, seg)
        rec.decode_stream(st)
        text = (st.result.text or "").strip()
        if not text:
            continue
        out.append({
            "start": round(i / SR, 2),
            "end": round(min((i + len(seg)) / SR, len(samples) / SR), 2),
            "text": text,
        })

    if asr_out:
        p = Path(asr_out)
        p.mkdir(parents=True, exist_ok=True)
        path = p / (video.stem + ".jsonl")
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            for s in out:
                f.write(__import__("json").dumps(s, ensure_ascii=False) + "\n")
    return out
