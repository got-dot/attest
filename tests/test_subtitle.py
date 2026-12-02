# -*- coding: utf-8 -*-
"""字幕导出测试：时间格式、切行、SRT/VTT 结构。"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.core.subtitle import _ts, split_text, to_srt, to_vtt  # noqa: E402


def test_timestamp_format():
    assert _ts(0) == "00:00:00,000"
    assert _ts(61.5) == "00:01:01,500"
    assert _ts(3661.25) == "01:01:01,250"
    assert _ts(1.9999) == "00:00:02,000" or _ts(1.9999) == "00:00:01,999"


def test_split_short_text_untouched():
    assert split_text("短句。") == ["短句。"]


def test_split_long_text():
    text = "这是第一句话，长度超过限制；这是第二句话，也不短。"
    parts = split_text(text, max_chars=10)
    assert len(parts) >= 2
    assert "".join(parts).replace(" ", "") == text.replace(" ", "")


def test_srt_structure():
    segs = [{"start": 0, "end": 2.5, "text": "第一句"}, {"start": 3, "end": 5, "text": "第二句"}]
    out = to_srt(segs)
    assert "1\n00:00:00,000 --> 00:00:02,500\n第一句" in out
    assert "2\n00:00:03,000 --> 00:00:05,000\n第二句" in out
    assert out.count("-->") == 2


def test_vtt_header_and_dots():
    segs = [{"start": 1, "end": 2.25, "text": "你好"}]
    out = to_vtt(segs)
    assert out.startswith("WEBVTT")
    assert "00:00:01.000 --> 00:00:02.250" in out


def test_empty_segments_ignored():
    assert to_srt([{"start": 0, "end": 1, "text": ""}]) == ""
