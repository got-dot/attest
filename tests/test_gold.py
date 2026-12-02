# -*- coding: utf-8 -*-
"""金标夹具的格式校验：没有金标时跳过，有则校验字段。"""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

GOLD = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "gold.jsonl"


def test_gold_fixture_shape():
    if not GOLD.exists():
        pytest.skip("还没有金标（./attest review --gold 100 生成）")
    rows = [json.loads(l) for l in GOLD.read_text(encoding="utf-8").splitlines() if l.strip()]
    assert rows, "金标文件为空"
    for r in rows:
        assert r.get("rule")
        assert r.get("decision") in {"a", "x", "e", "s"}
