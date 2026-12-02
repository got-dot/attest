# -*- coding: utf-8 -*-
"""复核工作台（review）的纯逻辑测试：队列优先级、决策落盘、撤销、导出金标。"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import review as rv  # noqa: E402


def _write(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n",
                    encoding="utf-8")


def _env(tmp_path, monkeypatch):
    evid = tmp_path / "evidence"
    rev = tmp_path / "review"
    evid.mkdir()
    rev.mkdir()
    monkeypatch.setattr(rv, "EVID", evid)
    monkeypatch.setattr(rv, "REVIEW", rev)
    monkeypatch.setattr(rv, "DECISIONS", rev / "decisions.jsonl")
    monkeypatch.setattr(rv, "GOLD", tmp_path / "gold.jsonl")
    _write(evid / "rules_final.jsonl", [
        {"topic": "t1", "rule": "规则甲", "locator": {"source": "video:09", "file": "a"}},
        {"topic": "t2", "rule": "规则乙", "locator": {"source": "doc:05", "file": "b"}},
        {"topic": "t3", "rule": "规则丙", "locator": {"source": "doc:05", "file": "c"}},
    ])
    _write(evid / "quotes_tight.jsonl", [
        {"topic": "t1", "rule": "规则甲", "span": "规则甲的原文", "coverage": 0.12, "verbatim": False,
         "source": "video:09", "file": "a", "label": "00:10"},
        {"topic": "t2", "rule": "规则乙", "span": "规则乙", "coverage": 1.0, "verbatim": True,
         "source": "doc:05", "file": "b", "label": "p1"},
        {"topic": "t3", "rule": "规则丙", "span": None, "coverage": 0.3, "verbatim": False,
         "source": "doc:05", "file": "c", "label": None},
    ])
    _write(rev / "risk_triage.jsonl", [
        {"rule": "规则甲", "verdict": "mismatch"},
    ])
    return evid, rev


def test_hash_is_stable():
    assert rv.h("abc") == rv.h("abc") and len(rv.h("abc")) == 16


def test_cut_and_wrap_respect_width():
    assert rv.width(rv.cut("文档提取", 4)) <= 4
    lines = rv.wrap("一二三四五六七八九十", 6, 2)
    assert len(lines) <= 2 and all(rv.width(l) <= 6 for l in lines)


def test_queue_prioritizes_mismatch_then_low_coverage(tmp_path, monkeypatch):
    _env(tmp_path, monkeypatch)
    q = rv.build_queue()
    # 乙是逐字命中，不该进队列；甲(mismatch) 排在丙(疑似转述) 前面
    assert [x["rule"] for x in q] == ["规则甲", "规则丙"]
    flags = {x["rule"]: x["flag"] for x in q}
    assert flags["规则甲"] == "数字对不上"
    assert flags["规则丙"] == "疑似转述"


def test_queue_skips_decided(tmp_path, monkeypatch):
    _env(tmp_path, monkeypatch)
    q = rv.build_queue()
    first = q[0]
    rv.record(first, "a")
    q2 = rv.build_queue()
    assert first["key"] not in {x["key"] for x in q2}
    assert rv.stats()["decided"] == 1


def test_record_appends_and_undo_removes(tmp_path, monkeypatch):
    _env(tmp_path, monkeypatch)
    q = rv.build_queue()
    rv.record(q[0], "a")
    rv.record(q[1], "x")
    assert len(rv.load_decisions()) == 2
    rv.undo_last()
    d = rv.load_decisions()
    assert len(d) == 1
    assert list(d.values())[0]["decision"] == "a"


def test_export_gold_writes_rows(tmp_path, monkeypatch):
    _env(tmp_path, monkeypatch)
    q = rv.build_queue()
    rv.record(q[0], "x")
    assert rv.export_gold(10) == 0
    rows = [json.loads(l) for l in rv.GOLD.read_text(encoding="utf-8").splitlines() if l.strip()]
    assert len(rows) == 1 and rows[0]["decision"] == "x"


def test_export_gold_without_decisions_returns_2(tmp_path, monkeypatch):
    _env(tmp_path, monkeypatch)
    assert rv.export_gold() == 2
