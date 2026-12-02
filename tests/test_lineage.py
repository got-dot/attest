# -*- coding: utf-8 -*-
"""产物血缘（lineage）测试。"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.core import lineage  # noqa: E402


def test_describe_dir_counts_lines_and_skips_meta(tmp_path):
    (tmp_path / "a.jsonl").write_text('{"x":1}\n{"x":2}\n', encoding="utf-8")
    (tmp_path / "b.json").write_text("{}", encoding="utf-8")
    (tmp_path / "_meta.json").write_text("{}", encoding="utf-8")
    d = lineage.describe_dir(tmp_path)
    assert set(d) == {"a.jsonl", "b.json"}
    assert d["a.jsonl"]["lines"] == 2
    assert len(d["a.jsonl"]["sha1"]) == 40


def test_record_writes_meta_with_provenance(tmp_path):
    (tmp_path / "out.jsonl").write_text('{"x":1}\n', encoding="utf-8")
    p = lineage.record("handoff", tmp_path, {"model": "deepseek-chat"})
    meta = json.loads(Path(p).read_text(encoding="utf-8"))
    assert meta["stage"] == "handoff"
    assert meta["model"] == "deepseek-chat"
    assert len(meta["run_id"]) > 10
    assert "out.jsonl" in meta["outputs"]
    assert meta["python"]


def test_load_returns_none_when_missing(tmp_path):
    assert lineage.load(tmp_path) is None


def test_sha1_changes_with_content(tmp_path):
    p = tmp_path / "x.txt"
    p.write_text("a", encoding="utf-8")
    h1 = lineage.sha1_file(p)
    p.write_text("b", encoding="utf-8")
    assert lineage.sha1_file(p) != h1
