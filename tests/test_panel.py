# -*- coding: utf-8 -*-
"""TUI 面板的纯函数测试（不碰终端、不起进程）。"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import panel  # noqa: E402

ANSI_START = chr(27) + "["


def _data(jobs):
    return {"generated": "2026-12-02 01:00:00", "jobs": jobs}


def _job(**kw):
    base = {
        "pid": 1234,
        "title": "文档提取（含扫描件 OCR）",
        "cmd": ".venv-linux/bin/python -m scripts.doc_extract --src raw",
        "started": "01:00:00",
        "elapsed": 65,
        "progress": None,
        "memory_mb": 256.0,
    }
    base.update(kw)
    return base


def test_cut_counts_cjk_as_two_columns():
    assert panel._width("文档提取") == 8
    assert panel._width(panel._cut("文档提取", 4)) <= 4
    assert panel._cut("文档提取", 4).endswith("…")
    assert panel._cut("abcdef", 3) == "ab…"
    assert panel._cut("abc", 3) == "abc"


def test_pad_pads_to_width():
    s = panel._pad("abc", 6)
    assert s.startswith("abc") and panel._width(s) == 6


def test_bar_bounds():
    assert panel._bar(0, 10, 10) == "·" * 10
    assert panel._bar(10, 10, 10) == "█" * 10
    assert panel._bar(5, 10, 10) == "█" * 5 + "·" * 5
    assert panel._bar(0, 0, 4) == "·" * 4


def test_dur_formats():
    assert panel._dur(None) == "-"
    assert panel._dur(9) == "9s"
    assert panel._dur(65) == "1m05s"
    assert panel._dur(3725) == "1h02m"


def test_render_empty_state():
    lines = panel.render(_data([]))
    text = "\n".join(lines)
    assert "没有正在运行的" in text


def test_render_shows_progress_and_pid():
    job = _job(progress={"done": 3, "total": 9, "unit": "视频", "eta_seconds": 120})
    text = "\n".join(panel.render(_data([job])))
    assert "1234" in text
    assert "3/9" in text
    assert "剩余 2m00s" in text


def test_render_marks_selected_row():
    jobs = [_job(), _job(pid=2, title="另一任务")]
    text = "\n".join(panel.render(_data(jobs), selected=1))
    assert "▸另一任务" in text


def test_render_handles_long_command(tmp_path):
    long_cmd = "x" * 400
    text = "\n".join(panel.render(_data([_job(cmd=long_cmd)])))
    assert "详情" in text


def test_render_is_colored_but_plain_safe():
    # 有转义序列（TUI），但不应该出现裸换行把布局打散
    lines = panel.render(_data([_job()]))
    assert all("\n" not in line for line in lines)
    assert any(ANSI_START in line for line in lines)
