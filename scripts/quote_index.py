# -*- coding: utf-8 -*-
"""引文索引：把 asr_sv / doc_text 的分段灌进 SQLite FTS5（trigram），给"这条规则到底出在哪"一个可查询的答案。

为什么用 trigram：FTS5 默认分词器不切中文，整句会变成一个 token；trigram 才能做中文子串检索。
代价：查询短语必须 >= 3 个字符，更短的（如"止损"）走 LIKE 回退。

用法：
  python -m scripts.quote_index --build                 # 建 out/index/quotes.db
  python -m scripts.quote_index --search "移动止损"       # 查出处
  python -m scripts.quote_index --bench 200              # 用现有规则量召回率
  python -m scripts.quote_index --bench 0 --all          # 全量对账
"""
import argparse
import json
import re
import sqlite3
import sys
import unicodedata
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

from src.core.paths import app_root as _app_root  # noqa: E402
ROOT = _app_root()
DB = ROOT / "out" / "index" / "quotes.db"
PUNCT = re.compile(r"[\s，。？！、；：,.;:!?（）()\[\]【】\"'·…—\-]+")


def norm(t):
    """规范化：全角转半角、去标点空白。用于比对，不用于展示。"""
    return PUNCT.sub("", unicodedata.normalize("NFKC", t or ""))


def hhmmss(sec):
    try:
        sec = int(float(sec))
    except Exception:
        return str(sec)
    h, m = divmod(sec, 3600)
    m, s = divmod(m, 60)
    return ("%d:%02d:%02d" % (h, m, s)) if h else ("%02d:%02d" % (m, s))


def iter_segments():
    """产出 (source, file, label, text)。source 命名与 evidence 层一致：video:09 / doc:05_QQ群corpus。"""
    for base, prefix in ((ROOT / "out" / "asr_sv", "video"), (ROOT / "out" / "doc_text", "doc"),
                         (ROOT / "out" / "doc_text_txt", "doctxt")):
        if not base.is_dir():
            continue
        for d in sorted(p for p in base.iterdir() if p.is_dir() and not p.name.startswith("_")):
            for f in sorted(d.glob("*.jsonl")):
                for line in f.read_text(encoding="utf-8").splitlines():
                    if not line.strip():
                        continue
                    try:
                        s = json.loads(line)
                    except Exception:
                        continue
                    text = (s.get("text") or "").strip()
                    if text:
                        label = "%s-%s" % (hhmmss(s.get("start")), hhmmss(s.get("end")))
                        yield "%s:%s" % (prefix, d.name), f.stem, label, text
            for f in sorted(d.glob("*.json")):
                try:
                    data = json.loads(f.read_text(encoding="utf-8"))
                except Exception:
                    continue
                segs = data if isinstance(data, list) else (data.get("segments") or [])
                for s in segs:
                    text = (s.get("text") or "").strip()
                    if text:
                        yield "%s:%s" % (prefix, d.name), f.stem, str(s.get("start") or ""), text


def connect(db=DB):
    db = Path(db)
    db.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(db))
    con.execute("PRAGMA journal_mode=WAL")
    return con


def build(db=DB, quiet=False):
    db = Path(db)
    if db.exists():
        db.unlink()
    con = connect(db)
    con.execute("""CREATE TABLE seg(id INTEGER PRIMARY KEY, source TEXT, file TEXT, label TEXT, text TEXT)""")
    con.execute("""CREATE VIRTUAL TABLE seg_fts USING fts5(source, file, label, text, tokenize='trigram')""")
    rows = []
    n = 0
    for source, file, label, text in iter_segments():
        rows.append((source, file, label, text))
        n += 1
        if len(rows) >= 5000:
            _flush(con, rows)
            rows = []
    if rows:
        _flush(con, rows)
    con.commit()
    total = con.execute("SELECT count(*) FROM seg_fts").fetchone()[0]
    if not quiet:
        print("indexed %d segments -> %s" % (total, db))
    con.close()
    return total


def _flush(con, rows):
    con.executemany("INSERT INTO seg(source, file, label, text) VALUES (?,?,?,?)", rows)
    last = con.execute("SELECT max(id) FROM seg").fetchone()[0] or 0
    first = last - len(rows) + 1
    con.executemany("INSERT INTO seg_fts(rowid, source, file, label, text) VALUES (?,?,?,?,?)",
                    [(first + i,) + r for i, r in enumerate(rows)])


def _quote_phrase(text, width=24):
    """挑一段用于 MATCH 的连续子串：越长越准，但被子串必须真实存在。"""
    t = norm(text)
    return t[:width] if len(t) >= 3 else t


def search(q, limit=5, db=DB, con=None):
    """返回 [{source,file,label,text,score}]，trigram 不足 3 字时回退 LIKE。"""
    own = con is None
    con = con or connect(db)
    try:
        nq = norm(q)
        out = []
        if len(nq) >= 3:
            phrase = nq.replace('"', '""')
            rows = con.execute(
                "SELECT source, file, label, text, bm25(seg_fts) AS s FROM seg_fts "
                "WHERE seg_fts MATCH ? ORDER BY s LIMIT ?", ('"' + phrase + '"', limit)).fetchall()
        else:
            rows = con.execute(
                "SELECT source, file, label, text, 0 FROM seg WHERE text LIKE ? LIMIT ?",
                ("%" + nq + "%", limit)).fetchall() if nq else []
        for source, file, label, text, score in rows:
            out.append({"source": source, "file": file, "label": label, "text": text, "score": score})
        return out
    finally:
        if own:
            con.close()


def locate(rule, limit=5, db=DB):
    """用规则里最长的可用片段去搜，再在候选里核对规则是否真的出现。"""
    nq = norm(rule)
    if not nq:
        return None
    window = nq if len(nq) <= 24 else _best_window(nq)
    hits = search(window, limit=limit, db=db)
    for h in hits:
        if nq in norm(h["text"]):
            return h
    return hits[0] if hits else None


def _best_window(s, width=24):
    """取中间一段（首尾常有口语填充词），避开纯标点。"""
    if len(s) <= width:
        return s
    mid = max(0, (len(s) - width) // 2)
    return s[mid:mid + width]


def _items(path):
    p = Path(path)
    if not p.exists():
        return []
    return [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]


def bench(n=200, path=None, use_all=False, quiet=False):
    path = Path(path) if path else ROOT / "out" / "evidence" / "rules_final.jsonl"
    rows = _items(path)
    if not use_all:
        pool = [r for r in rows if not r.get("quote_found")] + [r for r in rows if r.get("quote_found")]
    else:
        pool = rows
    if n:
        step = max(1, len(pool) // n)
        pool = pool[::step][:n]
    stats = {"total": 0, "found": 0, "found_unfound": 0, "unfound_total": 0, "examples": []}
    for r in pool:
        rule = r.get("rule") or ""
        hit = locate(rule, db=DB)
        ok = bool(hit) and norm(rule) in norm(hit["text"])
        stats["total"] += 1
        if not r.get("quote_found"):
            stats["unfound_total"] += 1
        if ok:
            stats["found"] += 1
            if not r.get("quote_found"):
                stats["found_unfound"] += 1
                if len(stats["examples"]) < 5:
                    stats["examples"].append({"rule": rule[:60], "hit": {k: hit[k] for k in ("source", "file", "label")}})
    stats["recall"] = round(stats["found"] / max(1, stats["total"]), 3)
    if not quiet:
        print(json.dumps(stats, ensure_ascii=False, indent=2))
    return stats


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--build", action="store_true")
    ap.add_argument("--search")
    ap.add_argument("--bench", type=int, default=None)
    ap.add_argument("--in", dest="inp", default=None)
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--db", default=str(DB))
    ap.add_argument("--limit", type=int, default=5)
    args = ap.parse_args()

    if args.build:
        build(args.db)
    if args.search:
        for h in search(args.search, limit=args.limit, db=args.db):
            print("[%s] %s / %s\n  %s" % (h["label"], h["source"], h["file"], h["text"][:160].replace(chr(10), " ")))
    if args.bench is not None:
        bench(args.bench, args.inp, args.all)
    if not (args.build or args.search or args.bench is not None):
        ap.print_help()


if __name__ == "__main__":
    main()
