# -*- coding: utf-8 -*-
"""导出交接层：规则 items（排除噪音）+ 噪音单列 + 插图 OCR items。"""
import argparse
import hashlib
import json
import re
from pathlib import Path

from src.core.schema import Content, Item, Locator, Source, Validator

from src.core.paths import app_root as _app_root  # noqa: E402
ROOT = _app_root()
NOISE = re.compile(r"(.)\1{3,}|列车|两只老虎|啦啦|歌曲|歌词")


def load_review_decisions(path):
    """读 out/review/decisions.jsonl：rule_hash -> decision（a/x/e/s）。

    复核工作台按 rule 文本取 hash，这里用同一算法回连，保证两边口径一致。
    """
    import hashlib
    out = {}
    p = Path(path)
    if not p.exists():
        return out
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            d = json.loads(line)
        except json.JSONDecodeError:
            continue
        rule = d.get("rule") or ""
        if not rule:
            continue
        out[hashlib.sha1(rule.encode("utf-8")).hexdigest()[:16]] = d.get("decision")
    return out


def locator_of(r):
    loc = r.get("locator") or {}
    kind, _, _ = str(loc.get("source") or "").partition(":")
    l = Locator()
    if kind == "video":
        l.video = loc.get("file")
        if loc.get("start") is not None:
            l.seconds = float(loc["start"])
    else:
        raw = loc.get("loc") or ""
        m = re.match(r"p(\d+)", raw)
        if m:
            l.page = int(m.group(1))
        m = re.match(r"s(\d+)", raw)
        if m:
            l.slide = int(m.group(1))
        m = re.match(r"c(\d+)", raw)
        if m:
            l.chunk_id = raw
    return l


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--in", dest="inp", default=str(ROOT / "out" / "evidence" / "rules_final.jsonl"))
    ap.add_argument("--ocr", default=str(ROOT / "out" / "image_ocr.jsonl"))
    ap.add_argument("--out", default=str(ROOT / "out" / "handoff"))
    args = ap.parse_args()

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    rows = [json.loads(l) for l in Path(args.inp).read_text(encoding="utf-8").splitlines() if l.strip()]

    decisions = load_review_decisions(ROOT / "out" / "review" / "decisions.jsonl")
    n = noise = 0
    with open(out / "items_rules_v1.jsonl", "w", encoding="utf-8", newline="\n") as f, \
         open(out / "items_noise.jsonl", "w", encoding="utf-8", newline="\n") as fn:
        for i, r in enumerate(rows, 1):
            found = bool(r.get("quote_found"))
            review_flag = False
            score = r.get("score") or 0
            conf = "high" if found and score >= 0.6 else ("medium" if found else "low")
            flags = [] if found else ["quote_not_found"]
            # 复核决策回流：a 通过 / x 不成立 / e 待补原文（s 跳过视为未处理）
            dec = decisions.get(hashlib.sha1((r.get("rule") or "").encode("utf-8")).hexdigest()[:16])
            if dec == "a":
                flags.append("reviewed_pass")
                conf = "high"
            elif dec == "x":
                flags.append("reviewed_reject")
                review_flag = True
            elif dec == "e":
                flags.append("reviewed_need_source")
                review_flag = True
            is_noise = bool(NOISE.search(r.get("quote") or r["rule"]))
            if is_noise:
                flags.append("noise_suspect")
            item = Item(
                item_id="rule_%05d" % i,
                kind="video" if str(r["locator"].get("source", "")).startswith("video:") else "text",
                source=Source(file=r["locator"].get("file") or r["locator"].get("source") or "unknown", locator=locator_of(r),
                              channel=r["locator"].get("source")),
                content=Content(raw_quote=r.get("quote") or r["rule"]),
                dimensions=[r.get("topic") or "其他"],
                confidence=conf,
                flags=flags,
                review=(not found) or review_flag,
                validator=Validator(quote_in_source=found),
            )
            line = item.model_dump_json(exclude_none=True) + "\n"
            if is_noise:
                fn.write(line)
                noise += 1
            else:
                f.write(line)
                n += 1

    # 插图 OCR
    ocr_lines = 0
    ocr_path = Path(args.ocr)
    if ocr_path.exists():
        with open(out / "items_image_ocr.jsonl", "w", encoding="utf-8", newline="\n") as fi:
            for j, l in enumerate(ocr_path.read_text(encoding="utf-8").splitlines(), 1):
                if not l.strip():
                    continue
                d = json.loads(l)
                text = "；".join(d.get("texts") or [])[:500]
                item = Item(
                    item_id="img_%05d" % j,
                    kind="image",
                    source=Source(file=d["file"], locator=Locator(image_id=d["file"]),
                          channel="image_ocr"),
                    content=Content(raw_quote=None, visual_note=text or None),
                    dimensions=["插图"],
                    confidence="medium",
                    flags=[] if text else ["no_text"],
                    review=not text,
                )
                fi.write(item.model_dump_json(exclude_none=True) + "\n")
                ocr_lines += 1

    (out / "README.md").write_text(
        "# 交接层说明\n\n"
        "| 文件 | 条数 | 说明 |\n|---|---:|---|\n"
        "| `items_rules_v1.jsonl` | %d | 规则（已剔除噪音），schema 同 `items_*.jsonl` |\n"
        "| `items_noise.jsonl` | %d | 疑似音乐/段子规则，单独存放 |\n"
        "| `items_image_ocr.jsonl` | %d | 插图 OCR，仅画面文字，不产生规则 |\n\n"
        "## 字段\n\n"
        "- `validator.quote_in_source=true` 表示 `raw_quote` 能在原文逐字找到；\n"
        "- `flags` 可能含 `quote_not_found`（需要人工/LLM 对齐）；\n"
        "- 视频来源：`locator.video + seconds`；文档：`page/slide/chunk_id`。\n\n"
        "## 使用建议\n\n"
        "1. 只用 `quote_in_source=true` + `confidence=high` 的条目做规则书；\n"
        "2. `quote_not_found` 与 `items_noise` 不进下游；\n"
        "3. 复核层通过后才交给下游使用。\n" % (n, noise, ocr_lines),
        encoding="utf-8")
    print("rules", n, "noise", noise, "ocr", ocr_lines)


if __name__ == "__main__":
    main()
