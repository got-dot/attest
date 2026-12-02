# -*- coding: utf-8 -*-
"""逐条复核工作台（TUI）：把"疑似转述 / 数字对不上"变成可以键盘过完的清单。

数据来源：
  out/evidence/rules_final.jsonl   规则本体（rule / quote / locator）
  out/evidence/quotes_tight.jsonl  最小句窗 + coverage + verbatim
  out/review/risk_triage.jsonl     数字/术语核对结论（mismatch 优先）

输出：
  out/review/decisions.jsonl     追加式决策（rule_hash / 决定 / 时间）
  已决策的条目默认跳过（断点续跑）。

用法：
  python -m scripts.review               # 交互复核
  python -m scripts.review --stats       # 看还剩多少
  python -m scripts.review --once        # 打印下一条（脚本/测试用）
  python -m scripts.review --gold 100    # 把前 N 条决策导出成金标
"""
import argparse
import hashlib
import json
import os
import shutil
import sys
import time
import unicodedata
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

from src.core.paths import app_root as _app_root  # noqa: E402
ROOT = _app_root()
EVID = ROOT / "out" / "evidence"
REVIEW = ROOT / "out" / "review"
DECISIONS = REVIEW / "decisions.jsonl"
GOLD = ROOT / "tests" / "fixtures" / "gold.jsonl"

ESC = chr(27)
CSI = ESC + "["
RESET = CSI + "0m"
DIM = CSI + "2m"
BOLD = CSI + "1m"
CYAN = CSI + "36m"
GREEN = CSI + "32m"
YELLOW = CSI + "33m"
RED = CSI + "31m"
ALT_ON = CSI + "?1049h"
ALT_OFF = CSI + "?1049l"
CLEAR = CSI + "2J" + CSI + "H"
HIDE_CURSOR = CSI + "?25l"
SHOW_CURSOR = CSI + "?25h"

DECISIONS_LEGEND = {"a": "通过（引文成立）", "x": "不成立（转述/无出处）",
                    "e": "待补原文", "s": "跳过"}


def h(text):
    return hashlib.sha1((text or "").encode("utf-8")).hexdigest()[:16]


def norm(t):
    return "".join((t or "").split())


def width(s):
    return sum(2 if ord(c) > 0x2E7F else 1 for c in s)


def cut(s, limit):
    """按显示宽度截断；含省略号在内不超过 limit。"""
    if limit <= 0:
        return ""
    if width(s) <= limit:
        return s
    budget = max(1, limit - 1)
    out, n = "", 0
    for ch in s:
        w = 2 if ord(ch) > 0x2E7F else 1
        if n + w > budget:
            break
        out += ch
        n += w
    return out + "…"


def wrap(text, limit, max_lines=6):
    lines, cur = [], ""
    for ch in text:
        if width(cur + ch) > limit:
            lines.append(cur)
            cur = ch
            if len(lines) >= max_lines:
                return lines
        else:
            cur += ch
    if cur:
        lines.append(cur)
    return lines[:max_lines]


def load_jsonl(path):
    p = Path(path)
    if not p.exists():
        return []
    out = []
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return out


def load_decisions():
    d = {}
    for row in load_jsonl(DECISIONS):
        if row.get("rule_hash"):
            d[row["rule_hash"]] = row
    return d


def build_queue(include_all=False):
    rules = load_jsonl(EVID / "rules_final.jsonl")
    tight = {h(r.get("rule")): r for r in load_jsonl(EVID / "quotes_tight.jsonl")}
    risk = {}
    for r in load_jsonl(REVIEW / "risk_triage.jsonl"):
        key = h(r.get("rule"))
        if r.get("verdict") == "mismatch" or r.get("mismatch"):
            risk[key] = "数字对不上"
        elif r.get("verdict") == "no_quote":
            risk[key] = "无原文"
    done = load_decisions()

    items = []
    for r in rules:
        key = h(r.get("rule"))
        if key in done:
            continue
        t = tight.get(key) or {}
        cov = t.get("coverage")
        flag = risk.get(key)
        if not flag and not t.get("verbatim") and (cov or 0) < 0.5:
            flag = "疑似转述"
        if not include_all and not flag:
            continue
        items.append({
            "key": key,
            "rule": r.get("rule") or "",
            "span": t.get("span"),
            "coverage": cov,
            "verbatim": bool(t.get("verbatim")),
            "source": t.get("source") or (r.get("locator") or {}).get("source"),
            "file": t.get("file") or (r.get("locator") or {}).get("file"),
            "label": t.get("label") or (r.get("locator") or {}).get("loc"),
            "flag": flag or "",
            "topic": r.get("topic") or "",
        })
    order = {"数字对不上": 0, "无原文": 1, "疑似转述": 2, "": 3}
    items.sort(key=lambda x: (order.get(x["flag"], 9), x["coverage"] if x["coverage"] is not None else 9))
    return items


def stats():
    q = build_queue()
    done = load_decisions()
    by = {}
    for d in done.values():
        by[d.get("decision")] = by.get(d.get("decision"), 0) + 1
    return {"queue": len(q), "decided": len(done), "by_decision": by}


def _seg_con():
    global _CON
    try:
        return _CON
    except NameError:
        pass
    import sqlite3
    db = ROOT / "out" / "index" / "quotes.db"
    if not db.exists():
        _CON = None
        return None
    _CON = sqlite3.connect(str(db))
    _CON.text_factory = str
    return _CON


def context(item, n=1):
    """取同文件里目标分段前后的原文，给人判断用（不给结论）。"""
    con = _seg_con()
    if not con or not item.get("label"):
        return {"prev": [], "next": []}
    try:
        rows = con.execute(
            "SELECT label, text FROM seg WHERE source=? AND file=? ORDER BY rowid",
            (item.get("source") or "", item.get("file") or ""),
        ).fetchall()
    except Exception:
        return {"prev": [], "next": []}
    for i, (label, _text) in enumerate(rows):
        if label == item["label"]:
            prev = [r[1] for r in rows[max(0, i - n):i]]
            nxt = [r[1] for r in rows[i + 1:i + 1 + n]]
            return {"prev": prev, "next": nxt}
    return {"prev": [], "next": []}


def render(item, idx, total, cols):
    lines = []
    head = "%s复核%s  第 %d/%d 条" % (BOLD, RESET, idx, total)
    lines.append(cut(head, cols))
    bar = int(30 * idx / max(1, total))
    lines.append(DIM + "#" * bar + "." * (30 - bar) + RESET)
    tag = item["flag"] or "普通"
    color = RED if tag == "数字对不上" else (YELLOW if tag in ("无原文", "疑似转述") else DIM)
    lines.append("%s[%s]%s %s" % (color, tag, RESET, DIM + item["topic"] + RESET))
    lines.append("")
    lines.append(BOLD + "规则" + RESET)
    for l in wrap(item["rule"], cols - 4, 5):
        lines.append("  " + l)
    lines.append("")
    low = (item["coverage"] is None) or (item["coverage"] < 0.5)
    lines.append(BOLD + ("最接近的一段（可能不是出处）" if low else "原文（最小句窗）") + RESET)
    if item["span"]:
        for l in wrap(item["span"], cols - 4, 5):
            lines.append("  " + l)
        cov = item["coverage"]
        extra = "逐字" if item["verbatim"] else ("覆盖 %.2f" % cov if cov is not None else "")
        lines.append(DIM + "  %s/%s %s  %s" % (item["source"], item["file"], item["label"] or "", extra) + RESET)
    else:
        lines.append("  " + RED + "（没有找到逐字出处，大概率是转述）" + RESET)
        lines.append(DIM + "  来源：%s/%s" % (item["source"], item["file"]) + RESET)
    ctx = context(item)
    if ctx["prev"] or ctx["next"]:
        lines.append("")
        lines.append(DIM + "原文上下文（前后各一段，不加判断）" + RESET)
        for s_ in ctx["prev"]:
            for l in wrap(DIM + "↑ " + RESET + DIM + s_ + RESET, cols - 2, 2):
                lines.append("  " + l)
        for s_ in ctx["next"]:
            for l in wrap(DIM + "↓ " + RESET + DIM + s_ + RESET, cols - 2, 2):
                lines.append("  " + l)
    lines.append("")
    lines.append(DIM + "a 通过   x 不成立   e 待补原文   s 跳过   A 跳过同类   u 撤销上一条   q 退出" + RESET)
    return lines


def record(item, decision):
    REVIEW.mkdir(parents=True, exist_ok=True)
    row = {"rule_hash": item["key"], "decision": decision, "flag": item["flag"],
           "rule": item["rule"], "span": item["span"], "coverage": item["coverage"],
           "verbatim": item["verbatim"], "source": item["source"], "file": item["file"],
           "label": item["label"], "at": time.strftime("%Y-%m-%d %H:%M:%S")}
    with DECISIONS.open("a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")
    return row


def undo_last():
    rows = load_jsonl(DECISIONS)
    if not rows:
        return None
    rows.pop()
    tmp = DECISIONS.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8", newline="\n") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    tmp.replace(DECISIONS)
    return rows[-1] if rows else None


def _read_key(timeout=0.25):
    from scripts.panel import _read_key as panel_read
    return panel_read(timeout)


def run_tui():
    queue = build_queue()
    if not queue:
        print("没有待复核的条目（都处理完了，或用 --stats 看统计）")
        return 0
    if not sys.stdout.isatty():
        return show_once(queue)
    cols = shutil.get_terminal_size((100, 30)).columns
    sys.stdout.write(ALT_ON + HIDE_CURSOR)
    sys.stdout.flush()
    idx, total = 0, len(queue)
    try:
        while idx < total:
            item = queue[idx]
            sys.stdout.write(CLEAR + "\n".join(render(item, idx + 1, total, cols)) + "\n")
            sys.stdout.flush()
            k = _read_key(5.0)
            if k in ("q", "Q", ESC):
                break
            if k == "u":
                prev = undo_last()
                if prev:
                    idx = max(0, idx - 1)
                continue
            if k in DECISIONS_LEGEND:
                record(item, k)
                idx += 1
                continue
            if k == "A":
                same = [x for x in queue[idx:] if x["flag"] == item["flag"]]
                if len(same) > 1:
                    sys.stdout.write(CLEAR + "跳过同类【%s】共 %d 条？(y/N) " % (item["flag"] or "普通", len(same)))
                    sys.stdout.flush()
                    if _read_key(5.0) in ("y", "Y"):
                        for x in same:
                            record(x, "s")
                        queue = [x for x in queue if x["flag"] != item["flag"]]
                        total = len(queue)
                        idx = min(max(0, total - 1), idx)
                continue
            if k in ("j", "J", " "):
                idx += 1
                continue
            if k in ("k", "K"):
                idx = max(0, idx - 1)
                continue
    except KeyboardInterrupt:
        pass
    finally:
        sys.stdout.write(SHOW_CURSOR + ALT_OFF)
        sys.stdout.flush()
    st = stats()
    print("本次退出。剩余 %d 条，已决策 %d 条 %s" % (st["queue"], st["decided"], st["by_decision"]))
    return 0


def show_once(queue=None):
    queue = queue if queue is not None else build_queue()
    if not queue:
        print("没有待复核的条目")
        return 0
    item = queue[0]
    print("待复核 %d 条；下一条：" % len(queue))
    print("  标记：%s" % (item["flag"] or "普通"))
    print("  规则：%s" % item["rule"][:120])
    print("  出处：%s/%s %s" % (item["source"], item["file"], item["label"] or ""))
    print("  引文：%s" % ((item["span"] or "（无逐字出处）")[:120]))
    print("  覆盖：%s%s" % (item["coverage"], "（逐字）" if item["verbatim"] else ""))
    ctx = context(item)
    for s_ in ctx["prev"]:
        print("  ↑ %s" % s_[:100])
    for s_ in ctx["next"]:
        print("  ↓ %s" % s_[:100])
    return 0


def export_gold(n=100):
    rows = load_jsonl(DECISIONS)[:n]
    if not rows:
        print("还没有决策，先跑 python -m scripts.review")
        return 2
    GOLD.parent.mkdir(parents=True, exist_ok=True)
    with GOLD.open("w", encoding="utf-8", newline="\n") as f:
        for r in rows:
            f.write(json.dumps({"rule": r["rule"], "span": r.get("span"),
                                "decision": r["decision"], "flag": r.get("flag"),
                                "coverage": r.get("coverage")}, ensure_ascii=False) + "\n")
    print("已导出 %d 条金标 -> %s" % (len(rows), GOLD))
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stats", action="store_true")
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--all", action="store_true", help="连没有风险的条目也过（全量）")
    ap.add_argument("--gold", type=int, default=0, help="导出前 N 条决策为金标")
    args = ap.parse_args()

    if args.stats:
        print(json.dumps(stats(), ensure_ascii=False, indent=2))
        return 0
    if args.gold:
        return export_gold(args.gold)
    if args.once:
        return show_once()
    return run_tui()


if __name__ == "__main__":
    sys.exit(main())
