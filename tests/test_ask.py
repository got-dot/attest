# -*- coding: utf-8 -*-
"""et ask：问句拆分、证据拼装、JSON 输出。"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import ask  # noqa: E402


def test_terms_strips_question_words():
    ts = ask.terms("移动止损在什么情况下做")
    assert "移动止损" in ts
    assert all(len(t) >= 3 for t in ts)


def test_terms_falls_back_for_short_query():
    assert ask.terms("银行线") == ["银行线"]
    assert ask.terms("止损") == ["止损"] or ask.terms("止损") == []


def test_pack_text_numbers_evidence():
    rows = [{"source": "video:18", "file": "第09课", "label": "41:30-42:00",
             "text": "移动止损只在反向PB时做", "score": 0.9}]
    out = ask.pack_text("移动止损", rows)
    assert "[1] video:18 / 第09课 / 41:30-42:00" in out
    assert "移动止损只在反向PB时做" in out
    assert "## 问题" in out


def test_retrieve_merges_and_dedups(monkeypatch):
    from scripts import quote_index as qi

    hits = [
        {"source": "video:18", "file": "a", "label": "0-1", "text": "移动止损只在反向PB时做"},
        {"source": "video:18", "file": "a", "label": "0-1", "text": "移动止损只在反向PB时做"},
        {"source": "video:09", "file": "b", "label": "2-3", "text": "移动止损要看天图"},
    ]
    monkeypatch.setattr(qi, "search", lambda term, limit=5: hits)
    rows = ask.retrieve("移动止损在什么情况下做", k=5)
    assert len(rows) == 2
    assert all("source" in r and "text" in r for r in rows)


def test_main_json_without_hits(monkeypatch, capsys):
    monkeypatch.setattr(ask, "retrieve", lambda q, k=6: [])
    sys.argv = ["ask", "不存在的问题"]
    assert ask.main() == 2
    assert "没有找到相关证据" in capsys.readouterr().out


def test_main_json_output(monkeypatch, capsys):
    monkeypatch.setattr(ask, "retrieve", lambda q, k=6: [
        {"source": "video:09", "file": "x", "label": "0-1", "text": "证据", "score": 0.5, "full_text": "证据"}
    ])
    sys.argv = ["ask", "测试", "--json"]
    assert ask.main() == 0
    data = json.loads(capsys.readouterr().out)
    assert data["query"] == "测试" and data["evidence"][0]["source"] == "video:09"
