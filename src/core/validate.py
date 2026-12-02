import re
import threading

from .schema import Item


def norm(s):
    return re.sub(r"\s+", "", s or "")


def quote_in_source(quote, source_text):
    q, t = norm(quote), norm(source_text)
    return bool(q) and q in t


GENERIC_VISUAL_NOTES = {"无有效画面信息", "无有效画面", ""}


def mark_duplicate(item: Item, seen: set, lock=None):
    raw = item.content.raw_quote
    visual = item.content.visual_note
    if raw:
        key_text = raw
    elif visual and visual not in GENERIC_VISUAL_NOTES:
        key_text = visual
    else:
        # 无有效画面/通用占位文本不按内容去重，避免把不同图片错误折叠
        key_text = item.item_id
    key = (item.kind, norm(key_text))
    if lock is not None:
        with lock:
            dup = key in seen
            seen.add(key)
    else:
        dup = key in seen
        seen.add(key)
    item.validator.duplicate = dup
    return item


def load_seen(output_path):
    """从已有输出恢复 seen 集合，保证 resume 后 duplicate 标记正确。"""
    import json
    from pathlib import Path

    seen = set()
    p = Path(output_path)
    if not p.exists():
        return seen
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            d = json.loads(line)
        except Exception:
            continue
        c = d.get("content") or {}
        q = c.get("raw_quote") or c.get("visual_note")
        if q:
            seen.add((d.get("kind", ""), norm(q)))
    return seen
