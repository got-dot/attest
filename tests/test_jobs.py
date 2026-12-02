# -*- coding: utf-8 -*-
"""任务面板的进程采集 / 进度推算测试（纯函数）。"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import jobs  # noqa: E402


def test_arg_parses_quoted_and_plain():
    cmd = 'python -m scripts.doc_extract --src "raw/01_Robin课程" --out out/doc_text'
    assert jobs._arg(cmd, "src") == "raw/01_Robin课程"
    assert jobs._arg(cmd, "out") == "out/doc_text"
    assert jobs._arg(cmd, "missing") is None


def test_progress_counts_inputs_and_outputs(tmp_path):
    inp = tmp_path / "in"
    out = tmp_path / "out"
    inp.mkdir()
    out.mkdir()
    for name in ("a.doc", "b.pdf", "c.pptx"):
        (inp / name).write_text("x")
    (out / "a.json").write_text("{}")
    p = jobs._progress_from_dir(inp, out, time.time() - 10, jobs.DOC_EXT, "文档")
    assert p["done"] == 1
    assert p["total"] == 3
    assert p["unit"] == "文档"
    assert p["eta_seconds"] is not None


def test_progress_ignores_non_target_suffixes(tmp_path):
    inp = tmp_path / "in"
    out = tmp_path / "out"
    inp.mkdir()
    out.mkdir()
    (inp / "a.mp4").write_text("x")
    (inp / "b.txt").write_text("x")
    p = jobs._progress_from_dir(inp, out, None, jobs.VIDEO_EXT, "视频")
    assert p["total"] == 1


def test_progress_returns_none_for_bad_dirs(tmp_path):
    assert jobs._progress_from_dir(tmp_path / "nope", tmp_path, None) is None
    assert jobs._progress_from_dir(None, tmp_path, None) is None


def test_start_ts_and_mem_for_self():
    import os
    ts = jobs._start_ts(os.getpid())
    assert ts is not None and ts > 0
    assert jobs._mem(os.getpid()) > 0
