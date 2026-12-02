# -*- coding: utf-8 -*-
"""判断每个阶段是不是过期了：改了输入/代码，就不用靠脑子记该重跑哪几步。

用法：
  python -m scripts.freshness plan          # 只看：哪些阶段 fresh / stale / missing
  python -m scripts.freshness plan --json   # 给脚本用
  python -m scripts.freshness mark docs     # 跑完后把当前输入指纹记下来
  python -m scripts.freshness mark all

指纹 = 输入文件的 (路径, 大小, mtime) + 相关代码文件的 sha1。只 stat 不读内容，40G 的 raw 也很快。
"""
import argparse
import hashlib
import json
import os
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

from src.core.paths import app_root as _app_root  # noqa: E402
ROOT = _app_root()
MANIFEST = ROOT / "out" / ".cache" / "manifest.json"

RAW = Path(os.getenv('EXTRACT_RAW') or (ROOT.parents[1] / 'raw'))

RAW_GLOBS = ["*.mp4", "*.ts", "*.wmv", "*.f4v", "*.avi", "*.mkv", "*.mov",
             "*.doc", "*.docx", "*.pdf", "*.ppt", "*.pptx", "*.txt", "*.csv", "*.md", "*.xls"]

STAGES = {
    "asr": {
        "inputs": [("raw", RAW_GLOBS)],
        "code": ["scripts/asr_only.py", "src/video/asr_sensevoice.py", "src/video/__init__.py"],
        "outputs": ["out/asr_sv"],
        "cmd": "python -m scripts.asr_only --in raw --out out/asr_sv --workers 3",
    },
    "docs": {
        "inputs": [("raw", [g for g in RAW_GLOBS if g not in ("*.mp4", "*.ts", "*.wmv", "*.f4v",
                                                              "*.avi", "*.mkv", "*.mov")])],
        "code": ["scripts/doc_extract.py", "scripts/ocr_engine.py"],
        "outputs": ["out/doc_text"],
        "cmd": "python -m scripts.doc_extract --src raw --out out/doc_text",
    },
    "evidence": {
        # 证据层吃的是"分类结果"，不是原始 doc_text：原始分段变了但没重新分类，
        # 证据层其实不会变。这里按真实依赖来算，避免永远显示 stale。
        "inputs": [("out/asr_sv", ["_classified/*.json"]),
                   ("out/doc_text", ["_classified/*.json"]),
                   ("out/doc_text_txt", ["_classified/*.json"]),
                   ("out", ["image_ocr.jsonl"])],
        "code": ["scripts/merge_all.py", "scripts/evidence_pack.py", "scripts/review_check.py",
                 "scripts/consistency_check.py", "scripts/backfill_quotes.py",
                 "scripts/align_quotes.py"],
        "outputs": ["out/_all/all_segments.jsonl", "out/evidence/rules_aligned.jsonl"],
        "cmd": "python -m scripts.merge_all && python -m scripts.evidence_pack "
               "&& python -m scripts.backfill_quotes",
    },
    "handoff": {
        "inputs": [("out/evidence", ["rules_aligned.jsonl"])],
        "code": ["scripts/export_handoff.py", "src/core/validate.py"],
        "outputs": ["out/handoff/items_rules_v1.jsonl"],
        "cmd": "python -m scripts.export_handoff --in out/evidence/rules_aligned.jsonl",
    },
}


def _files(base, globs):
    base = RAW if base == 'raw' else (ROOT / base)
    out = []
    if not base.exists():
        return out
    if base.is_file():
        return [base]
    for g in globs:
        out.extend(base.rglob(g))
    return sorted(set(out))


def fingerprint(stage):
    """输入 + 代码的指纹。只 stat，不读大文件。"""
    h = hashlib.sha1()
    n = 0
    spec = STAGES[stage]
    for base, globs in spec['inputs']:
        for f in _files(base, globs):
            try:
                st = f.stat()
            except OSError:
                continue
            try:
                rel = f.relative_to(ROOT)
            except ValueError:
                rel = f
            h.update(('%s|%d|%d\n' % (rel, st.st_size, int(st.st_mtime))).encode())
            n += 1
    for rel in spec['code']:
        q = ROOT / rel
        if q.exists():
            h.update(q.read_bytes())
            n += 1
    return h.hexdigest(), n


def outputs_ok(stage):
    missing = [o for o in STAGES[stage]["outputs"] if not (ROOT / o).exists()]
    return (not missing), missing


def load_manifest():
    try:
        return json.loads(MANIFEST.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_manifest(m):
    MANIFEST.parent.mkdir(parents=True, exist_ok=True)
    MANIFEST.write_text(json.dumps(m, ensure_ascii=False, indent=2), encoding="utf-8")


def plan():
    m = load_manifest()
    rows = []
    for name in STAGES:
        fp, n = fingerprint(name)
        ok, missing = outputs_ok(name)
        rec = m.get(name) or {}
        if not ok:
            state, why = "missing", "产物缺 %d 个" % len(missing)
        elif not rec:
            state, why = "unknown", "还没记过指纹（跑一次 mark）"
        elif rec.get("fingerprint") != fp:
            state, why = "stale", "输入/代码变了"
        else:
            state, why = "fresh", "无变化"
        rows.append({"stage": name, "state": state, "why": why, "inputs": n, "cmd": STAGES[name]["cmd"]})
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("action", choices=["plan", "mark"])
    ap.add_argument("stage", nargs="?", default="all")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    if args.action == "plan":
        rows = plan()
        if args.json:
            print(json.dumps(rows, ensure_ascii=False, indent=2))
            return
        icon = {"fresh": "✓", "stale": "!", "missing": "×", "unknown": "?"}
        for r in rows:
            print("%s %-9s %-8s %-18s 输入 %d 个" % (icon.get(r["state"], "?"), r["stage"],
                                                    r["state"], r["why"], r["inputs"]))
            if r["state"] in ("stale", "missing"):
                print("   -> %s" % r["cmd"])
        bad = [r for r in rows if r["state"] != "fresh"]
        print("\n%d/%d 个阶段需要处理" % (len(bad), len(rows)))
        return 0

    m = load_manifest()
    names = list(STAGES) if args.stage == "all" else [args.stage]
    for name in names:
        if name not in STAGES:
            print("未知阶段：%s（可选：%s）" % (name, ", ".join(STAGES)))
            return 2
        fp, n = fingerprint(name)
        m[name] = {"fingerprint": fp, "inputs": n}
        print("marked %s (%d inputs)" % (name, n))
    save_manifest(m)
    return 0


if __name__ == "__main__":
    sys.exit(main())
