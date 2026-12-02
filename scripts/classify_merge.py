# -*- coding: utf-8 -*-
"""合并各来源的 _classified/*.json → 一个总表（jsonl + md + 主题统计）。"""
import argparse
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

SOURCES = ["09", "18", "ch", "qq722"]


def to_sec(s):
    m = re.match(r"(\d+):(\d+)", s or "")
    return int(m.group(1)) * 60 + int(m.group(2)) if m else 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=r"out/asr_sv")
    ap.add_argument("--out", default=r"out/asr_sv/_all")
    args = ap.parse_args()

    root = Path(args.root)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    rows = []
    vids = set()
    topic_min = Counter()
    topic_videos = defaultdict(set)
    for src in SOURCES:
        for p in sorted((root / src / "_classified").glob("*.json")):
            v = json.loads(p.read_text(encoding="utf-8"))
            vids.add((src, v["file"]))
            for s in v.get("segments", []):
                t = s.get("topic") or "其他"
                mins = max(0, to_sec(s.get("end")) - to_sec(s.get("start"))) / 60
                topic_min[t] += mins
                topic_videos[t].add((src, v["file"]))
                rows.append({"source": src, "file": v["file"], **s})

    with open(out / "_all.jsonl", "w", encoding="utf-8", newline="\n") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    md = ["# 全量课程分类汇总", "",
          "| 主题 | 视频数 | 累计时长(分) |", "|---|---:|---:|"]
    for t, m in topic_min.most_common():
        md.append("| %s | %d | %.0f |" % (t, len(topic_videos[t]), m))
    md.append("")
    (out / "_all.md").write_text("\n".join(md), encoding="utf-8")

    print("segments", len(rows), "videos", len(vids))
    for t, m in topic_min.most_common():
        print("  %-12s %5.0f min  videos %d" % (t, m, len(topic_videos[t])))


if __name__ == "__main__":
    main()
