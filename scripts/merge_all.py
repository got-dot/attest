# -*- coding: utf-8 -*-
"""合并视频分类 + 文档分类 → out/_all/all_segments.jsonl"""
import json
from pathlib import Path

from src.core.paths import app_root as _app_root  # noqa: E402
ROOT = _app_root()
ASR = ROOT / "out" / "asr_sv"
DOC = ROOT / "out" / "doc_text"
OUT = ROOT / "out" / "_all" / "all_segments.jsonl"

VIDEO_SRC = {"09": "video:09", "18": "video:18", "ch": "video:ch",
             "qq722": "video:qq722", "t": "video:t"}


def main():
    OUT.parent.mkdir(parents=True, exist_ok=True)
    rows = []
    for d, label in VIDEO_SRC.items():
        for p in sorted((ASR / d / "_classified").glob("*.json")):
            v = json.loads(p.read_text(encoding="utf-8"))
            for s in v.get("segments", []):
                rows.append({"source": label, "file": v.get("file", p.stem), **s})
    DOC_TXT = ROOT / "out" / "doc_text_txt"

    def add_docs(root, prefix):
        for d in sorted(p for p in root.iterdir() if p.is_dir()):
            cd = d / "_classified"
            if not cd.is_dir():
                continue
            for p in sorted(cd.glob("*.json")):
                v = json.loads(p.read_text(encoding="utf-8"))
                for s in v.get("segments", []):
                    rows.append({"source": prefix + d.name, "file": v.get("file", p.stem), **s})

    for d in sorted(p for p in DOC.iterdir() if p.is_dir()):
        cd = d / "_classified"
        if not cd.is_dir():
            continue
        for p in sorted(cd.glob("*.json")):
            v = json.loads(p.read_text(encoding="utf-8"))
            for s in v.get("segments", []):
                rows.append({"source": "doc:" + d.name, "file": v.get("file", p.stem), **s})
    if DOC_TXT.is_dir():
        add_docs(DOC_TXT, "doctxt:")

    with open(OUT, "w", encoding="utf-8", newline="\n") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print("segments", len(rows), "->", OUT)


if __name__ == "__main__":
    main()
