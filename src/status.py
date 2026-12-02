"""查看提取进度（只读，不调 API）。

用法：python -m src.status

按产物层级统计：转写 → 文档 → 分类 → 证据 → 交接；
数字全部来自磁盘实际文件，不做估算。
"""
import json
import os
from pathlib import Path

from src.core.paths import app_root as _app_root  # noqa: E402
ROOT = _app_root()
OUT = ROOT / "out"
RAW = Path(os.getenv("EXTRACT_RAW", str(ROOT.parents[1] / "raw"))).expanduser()

MEDIA_EXT = {".mp4", ".ts", ".wmv", ".avi", ".mkv", ".flv", ".f4v", ".mov", ".rmvb", ".rm", ".mpg", ".m4v"}
DOC_EXT = {".doc", ".docx", ".pdf", ".ppt", ".pptx", ".txt", ".csv", ".md", ".htm", ".html"}


def files(root, exts):
    if not root.is_dir():
        return []
    return [p for p in root.rglob("*") if p.suffix.lower() in exts]


def stems(root):
    return {p.stem for p in root.rglob("*.json") if "_classified" not in p.parts}


def count_lines(p):
    if not p.is_file():
        return 0
    with p.open("r", encoding="utf-8", errors="ignore") as f:
        return sum(1 for line in f if line.strip())


def bar(done, total, width=18):
    if not total:
        return "-"
    n = int(round(width * done / total))
    return "[" + "#" * n + "." * (width - n) + "]"


def line(name, done, total, extra=""):
    pct = (100.0 * done / total) if total else 0.0
    print("%-12s %5d/%-5d %5.1f%% %s %s" % (name, done, total, pct, bar(done, total), extra))


def main():
    print("attest 进度  %s" % OUT.name)
    if not RAW.is_dir():
        print("  ! raw 目录不可读：%s" % RAW)
        print("    设置 EXTRACT_RAW 指向素材根目录，例如 %EXTRACT_RAW%=D:\\corpus\\raw（Windows）")
        print("    或 EXTRACT_RAW=/mnt/d/corpus/raw（WSL 原生解释器）")
    else:
        media, docs = files(RAW, MEDIA_EXT), files(RAW, DOC_EXT)
        asr = {p.stem for p in (OUT / "asr_sv").rglob("*.jsonl")}
        dt = stems(OUT / "doc_text")
        line("转写", sum(1 for m in media if m.stem in asr), len(media))
        line("文档", sum(1 for d in docs if d.stem in dt), len(docs),
             "（含 00_索引 等非课程文件）" if docs else "")
        miss = [d.name for d in docs if d.stem not in dt and d.suffix.lower() in {".doc", ".ppt", ".pdf"}]
        if miss:
            print("             待补：%d 个 doc/ppt/pdf（需 Word/PowerPoint 或 PDF-OCR）" % len(miss))

    cls = 0
    for d in list((OUT / "asr_sv").glob("*/_classified")) + list((OUT / "doc_text").glob("*/_classified")):
        cls += len(list(d.glob("*.json")))
    print("%-12s %5d 个分类结果" % ("分类", cls))

    ev = OUT / "evidence"
    for name in ("rules_unreviewed.jsonl", "rules_semantic.jsonl", "rules_final.jsonl", "rules_aligned.jsonl"):
        n = count_lines(ev / name)
        if n:
            print("%-12s %5d 条  %s" % ("证据", n, name))

    ho = OUT / "handoff"
    total = 0
    for name in ("items_rules_v1.jsonl", "items_noise.jsonl", "items_image_ocr.jsonl"):
        n = count_lines(ho / name)
        total += n
        if n:
            print("%-12s %5d 条  %s" % ("交接", n, name))
    if total:
        print("\n合计交接 %d 条；下一步跑 attest review 过人工复核。" % total)


if __name__ == "__main__":
    main()
