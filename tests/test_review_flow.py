# -*- coding: utf-8 -*-
"""复核决策回流交接层的测试。"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import export_handoff as eh  # noqa: E402


def test_load_review_decisions_maps_rule_hash(tmp_path):
    p = tmp_path / "decisions.jsonl"
    rows = [
        {"rule_hash": "x1", "decision": "a", "rule": "规则甲"},
        {"rule_hash": "x2", "decision": "x", "rule": "规则乙"},
        {"rule_hash": "x3", "decision": "s", "rule": ""},
    ]
    p.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")
    d = eh.load_review_decisions(p)
    import hashlib
    assert d[hashlib.sha1("规则甲".encode()).hexdigest()[:16]] == "a"
    assert d[hashlib.sha1("规则乙".encode()).hexdigest()[:16]] == "x"
    assert len(d) == 2  # 空 rule 跳过


def test_load_review_decisions_missing_file(tmp_path):
    assert eh.load_review_decisions(tmp_path / "nope.jsonl") == {}


def test_load_review_decisions_skips_bad_json(tmp_path):
    p = tmp_path / "decisions.jsonl"
    p.write_text('{"rule": "ok", "decision": "a"}\nnot json\n', encoding="utf-8")
    d = eh.load_review_decisions(p)
    assert len(d) == 1
