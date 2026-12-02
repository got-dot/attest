# -*- coding: utf-8 -*-
"""进度统计的纯函数测试。"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src import status  # noqa: E402


def test_bar_width():
    assert status.bar(0, 10, 10) == "[..........]"
    assert status.bar(10, 10, 10) == "[##########]"
    assert status.bar(0, 0) == "-"


def test_files_filters_by_ext(tmp_path):
    (tmp_path / "a.mp4").write_text("")
    (tmp_path / "b.json").write_text("{}")
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "c.wmv").write_text("")
    got = {p.name for p in status.files(tmp_path, status.MEDIA_EXT)}
    assert got == {"a.mp4", "c.wmv"}


def test_files_missing_dir_returns_empty(tmp_path):
    assert status.files(tmp_path / "nope", status.MEDIA_EXT) == []


def test_stems_skips_classified(tmp_path):
    (tmp_path / "a.json").write_text("{}")
    cls = tmp_path / "_classified"
    cls.mkdir()
    (cls / "b.json").write_text("{}")
    assert status.stems(tmp_path) == {"a"}