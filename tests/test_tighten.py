# -*- coding: utf-8 -*-
"""引文收紧的纯函数测试（不碰索引、不碰真实数据）。"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import tighten_quotes as tq  # noqa: E402


def test_norm_strips_punct_and_width():
    assert tq.norm("止损，２％！") == "止损2%"


def test_grams_short_text():
    assert tq.grams("ab") == frozenset(["ab"])
    assert tq.grams("") == frozenset()


def test_best_window_picks_single_sentence():
    rule = tq.grams(tq.norm("移动止损只在反向PB出现时"))
    text = "第一句是废话。第二句：移动止损只在反向PB出现时执行。第三句也是废话。"
    span, score = tq.best_window(rule, text)
    assert span is not None
    assert "移动止损" in span[2]
    assert span[1] <= 2 and score > 0.8


def test_best_window_returns_none_when_no_overlap():
    rule = tq.grams(tq.norm("完全无关的内容"))
    assert tq.best_window(rule, "一二三四五。六七八九十。")[0] is None


def test_tighten_marks_verbatim(monkeypatch):
    import json
    from scripts import quote_index as qi

    class FakeCon:
        def close(self):
            pass

    text = "第一句。移动止损只在反向PB出现时执行。第三句。"
    monkeypatch.setattr(qi, "search", lambda *a, **k: [
        {"source": "video:09", "file": "x", "label": "00:10", "text": text, "score": 0.0}
    ])
    t = tq.tighten({"topic": "t", "rule": "移动止损只在反向PB出现时执行"}, FakeCon())
    assert t["verbatim"] is True
    assert t["coverage"] > 0.9
    assert t["source"] == "video:09"


def test_tighten_falls_back_to_quote(monkeypatch):
    from scripts import quote_index as qi
    monkeypatch.setattr(qi, "search", lambda *a, **k: [])
    row = {"topic": "t", "rule": "反向PB时移动止损", "quote": "反向PB时就要移动止损，然后再看。",
           "locator": {"source": "doc:05", "file": "y", "loc": "c1"}}
    t = tq.tighten(row, None)
    assert t["span"] and t["source"] == "doc:05"
