# -*- coding: utf-8 -*-
"""freshness（阶段过期判定）测试：全部在 tmp 目录里造迷你阶段。"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import freshness as fr  # noqa: E402


def _mini(tmp_path, monkeypatch):
    raw = tmp_path / "raw"
    out = tmp_path / "out"
    raw.mkdir()
    out.mkdir()
    (raw / "a.txt").write_text("hello", encoding="utf-8")
    monkeypatch.setattr(fr, "ROOT", tmp_path)
    monkeypatch.setattr(fr, "RAW", raw)
    monkeypatch.setattr(fr, "MANIFEST", out / "manifest.json")
    monkeypatch.setattr(fr, "STAGES", {
        "docs": {"inputs": [("raw", ["*.txt"])], "code": [], "outputs": ["out/doc_text"],
                 "cmd": "python -m scripts.doc_extract"},
    })
    return raw, out


def test_fingerprint_changes_when_input_changes(tmp_path, monkeypatch):
    raw, _ = _mini(tmp_path, monkeypatch)
    fp1, n1 = fr.fingerprint("docs")
    assert n1 == 1
    p = raw / "a.txt"
    p.write_text("hello world", encoding="utf-8")
    fp2, _ = fr.fingerprint("docs")
    assert fp1 != fp2


def test_outputs_ok_reports_missing(tmp_path, monkeypatch):
    _, out = _mini(tmp_path, monkeypatch)
    ok, missing = fr.outputs_ok("docs")
    assert ok is False and missing == ["out/doc_text"]
    (out / "doc_text").mkdir()
    ok, missing = fr.outputs_ok("docs")
    assert ok is True and missing == []


def test_plan_unknown_then_fresh(tmp_path, monkeypatch):
    _, out = _mini(tmp_path, monkeypatch)
    (out / "doc_text").mkdir()
    rows = fr.plan()
    assert rows[0]["state"] == "unknown"
    fr.main.__globals__  # noqa: B018  (保持 import 使用)
    import sys as _s
    old = _s.argv
    _s.argv = ["freshness", "mark", "all"]
    try:
        fr.main()
    finally:
        _s.argv = old
    rows = fr.plan()
    assert rows[0]["state"] == "fresh"


def test_plan_stale_when_input_touched(tmp_path, monkeypatch):
    raw, out = _mini(tmp_path, monkeypatch)
    (out / "doc_text").mkdir()
    (out / "manifest.json").write_text('{"docs": {"fingerprint": "deadbeef", "inputs": 1}}',
                                       encoding="utf-8")
    rows = fr.plan()
    assert rows[0]["state"] == "stale"
    assert "输入/代码变了" in rows[0]["why"]


def test_plan_missing_when_output_absent(tmp_path, monkeypatch):
    _, _out = _mini(tmp_path, monkeypatch)
    rows = fr.plan()
    assert rows[0]["state"] == "missing"
    assert "产物缺" in rows[0]["why"]
