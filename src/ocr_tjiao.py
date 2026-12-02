#!/usr/bin/env python3
"""ocr_tjiao：T教画线.doc → docx media → 本地 OCR → .ocr.txt。

只用本地 RapidOCR，不调 API。
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]  # attest-dev
DEFAULT_DOCX = ROOT / "out" / "prepared" / "docx" / "T教画线.docx"
DEFAULT_OUT = ROOT / "out" / "ocr_tjiao"


def natural_key(p: Path):
    m = re.search(r"(\d+)", p.stem)
    return (int(m.group(1)) if m else 999999, p.name)


def extract_media(docx: Path, media_dir: Path):
    media_dir.mkdir(parents=True, exist_ok=True)
    out = []
    with zipfile.ZipFile(docx) as z:
        names = [
            n for n in z.namelist()
            if n.startswith("word/media/")
            and not n.endswith("/")
            and Path(n).suffix.lower() in {".png", ".jpg", ".jpeg"}
        ]
        for n in sorted(names, key=lambda s: natural_key(Path(s))):
            p = media_dir / Path(n).name
            if not p.exists():
                p.write_bytes(z.read(n))
            out.append(p)
    return sorted(out, key=natural_key)


def ocr_image(engine, path: Path):
    result, _ = engine(str(path))
    lines = []
    for row in result or []:
        try:
            box, text, score = row[0], row[1], float(row[2])
        except Exception:
            continue
        text = (text or "").strip()
        if not text:
            continue
        ys = [pt[1] for pt in box]
        xs = [pt[0] for pt in box]
        lines.append((min(ys), min(xs), text, score))
    lines.sort(key=lambda x: (round(x[0] / 8), x[1]))
    return lines


def main():
    ap = argparse.ArgumentParser(description="ocr_tjiao: T教画线 图片 → 本地 OCR 文本")
    ap.add_argument("--docx", default=str(DEFAULT_DOCX))
    ap.add_argument("--out", default=str(DEFAULT_OUT))
    args = ap.parse_args()

    docx = Path(args.docx)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    if not docx.exists():
        print(f"docx 不存在：{docx}", file=sys.stderr)
        return 1

    from rapidocr_onnxruntime import RapidOCR

    media = extract_media(docx, out / "media")
    engine = RapidOCR()
    records = []
    text_parts = []
    for i, img in enumerate(media, 1):
        lines = ocr_image(engine, img)
        texts = [x[2] for x in lines]
        score = sum(x[3] for x in lines) / len(lines) if lines else 0.0
        body = "\n".join(texts).strip()
        records.append(
            {
                "image": img.name,
                "n_lines": len(lines),
                "score": round(score, 4),
                "text": body,
            }
        )
        text_parts.append(f"## image{i}\n{body}")
        print(f"[ocr] {img.name} lines={len(lines)} score={score:.3f}", flush=True)

    with (out / "ocr.jsonl").open("w", encoding="utf-8", newline="\n") as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    text = "\n\n".join(text_parts).strip() + "\n"
    (out / "T教画线.ocr.txt").write_text(text, encoding="utf-8", newline="\n")

    report = [
        "# ocr_report — T教画线",
        "",
        f"- docx: `{docx}`",
        f"- 图片: {len(media)}",
        f"- OCR 行数: {sum(r['n_lines'] for r in records)}",
        f"- 字符数: {len(text)}",
        f"- 平均置信度: {sum(r['score'] for r in records)/len(records):.4f}" if records else "- 平均置信度: -",
        "",
        "| image | lines | score | chars |",
        "|---|---:|---:|---:|",
    ]
    for r in records:
        report.append(f"| {r['image']} | {r['n_lines']} | {r['score']:.3f} | {len(r['text'])} |")
    report += [
        "",
        "> 本地 RapidOCR；不调 API。文本是 OCR，不是原文手打；低置信度行未删除。",
        "",
    ]
    (out / "ocr_report.md").write_text("\n".join(report), encoding="utf-8", newline="\n")
    print(json.dumps({"images": len(media), "chars": len(text), "out": str(out)}, ensure_ascii=False, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
