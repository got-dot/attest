# -*- coding: utf-8 -*-
"""把 _classified/*.json 汇总成 md + jsonl，并统计主题时长。"""
import argparse
import json
import re
from collections import Counter, defaultdict
from pathlib import Path


def to_sec(s):
    m = re.match(r"(\d+):(\d+)", s or "")
    return int(m.group(1)) * 60 + int(m.group(2)) if m else 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--in", dest="inp", required=True)
    args = ap.parse_args()

    d = Path(args.inp)
    files = sorted(p for p in d.glob("*.json"))
    vids = [json.loads(p.read_text(encoding="utf-8")) for p in files]
    vids.sort(key=lambda v: v.get("file", ""))

    topic_min = Counter()
    topic_videos = defaultdict(set)
    for v in vids:
        for s in v.get("segments", []):
            t = s.get("topic") or "其他"
            topic_min[t] += max(0, to_sec(s.get("end")) - to_sec(s.get("start"))) / 60
            topic_videos[t].add(v["file"])

    md = ["# 精细分类结果", "",
          "| 主题 | 视频数 | 累计时长(分) |", "|---|---:|---:|"]
    for t, m in topic_min.most_common():
        md.append("| %s | %d | %.0f |" % (t, len(topic_videos[t]), m))
    md.append("")

    for v in vids:
        md.append("## %s" % v.get("file"))
        md.append("**总结**：%s" % (v.get("summary") or ""))
        md.append("")
        md.append("| 时间 | 主题 | 摘要 | 规则/要点 |")
        md.append("|---|---|---|---|")
        for s in v.get("segments", []):
            rules = "；".join(s.get("rules") or [])
            md.append("| %s–%s | %s | %s | %s |" % (
                s.get("start"), s.get("end"), s.get("topic"),
                (s.get("summary") or "").replace("|", "／"),
                rules.replace("|", "／")))
        md.append("")

    (d / "_classified.md").write_text("\n".join(md), encoding="utf-8")
    with open(d / "_classified.jsonl", "w", encoding="utf-8", newline="\n") as f:
        for v in vids:
            for s in v.get("segments", []):
                f.write(json.dumps({"file": v["file"], **s}, ensure_ascii=False) + "\n")
    print("videos", len(vids), "segments", sum(len(v.get("segments", [])) for v in vids))


if __name__ == "__main__":
    main()
