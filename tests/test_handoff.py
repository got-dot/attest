# -*- coding: utf-8 -*-
"""交接层契约 + 逐字可定位率（需要 out/handoff 产物，没有就跳过）。"""
import json
import sys
from pathlib import Path

import pytest

from src.core.paths import app_root as _app_root  # noqa: E402
ROOT = _app_root()
sys.path.insert(0, str(ROOT))

from src.core.schema import Item  # noqa: E402

handoff_dir = ROOT / "out" / "handoff"
FILES = ["items_rules_v1.jsonl", "items_noise.jsonl", "items_image_ocr.jsonl"]


def rows(name):
    p = handoff_dir / name
    if not p.exists():
        pytest.skip("缺少 %s（先跑 scripts.export_handoff）" % p)
    out = []
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            out.append(json.loads(line))
    return out


@pytest.mark.parametrize("name", FILES)
def test_handoff_items_match_schema(name):
    bad = []
    for d in rows(name):
        try:
            Item.model_validate(d)
        except Exception as e:
            bad.append(str(e)[:120])
    assert not bad, "前 3 条失败：%s" % bad[:3]


def test_quote_locatable_rate_at_least_90_percent():
    items = rows("items_rules_v1.jsonl")
    checked = [i for i in items if i.get("validator", {}).get("quote_in_source") is not None]
    assert checked, "没有任何 quote_in_source 标记"
    ok = sum(1 for i in checked if i["validator"]["quote_in_source"])
    rate = ok / len(checked)
    assert rate >= 0.90, "逐字可定位率 %.1f%% < 90%%" % (rate * 100)


def test_item_ids_unique():
    ids = [i["item_id"] for i in rows("items_rules_v1.jsonl")]
    assert len(ids) == len(set(ids)), "item_id 有重复"