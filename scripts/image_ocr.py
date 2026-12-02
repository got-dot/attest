# -*- coding: utf-8 -*-
"""插图 OCR（本地 RapidOCR，免费）：输出 out/image_ocr.jsonl"""
import argparse
import json
import sys
from pathlib import Path

from rapidocr_onnxruntime import RapidOCR

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

from src.core.paths import app_root as _app_root  # noqa: E402
ROOT = _app_root()


def raw_root():
    """raw 素材根目录：优先环境变量 EXTRACT_RAW，其次仓库上一级/raw。"""
    import os
    return Path(os.getenv("EXTRACT_RAW", str(ROOT.parents[1] / "raw"))).expanduser()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--in", dest="inp", default=str(raw_root()))
    ap.add_argument("--out", default=str(ROOT / "out" / "image_ocr.jsonl"))
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()

    root = Path(args.inp)
    files = sorted(p for p in root.rglob("*") if p.suffix.lower() in {".png", ".jpg", ".jpeg"})
    if args.limit:
        files = files[:args.limit]
    engine = RapidOCR()
    out = Path(args.out)
    done = 0
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        for p in files:
            try:
                res, _ = engine(str(p))
                texts = [r[1] for r in (res or [])]
            except Exception as e:
                texts = []
            f.write(json.dumps({"file": str(p.relative_to(root)), "texts": texts}, ensure_ascii=False) + "\n")
            done += 1
            if done % 50 == 0:
                print("ocr", done, flush=True)
    print("done", done, "->", out)


if __name__ == "__main__":
    main()
