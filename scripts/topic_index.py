# -*- coding: utf-8 -*-
"""按转写内容做主题索引：每个视频的主题时间线 + 全局主题分布。

用法：python -m scripts.topic_index --in out/asr_sv/09 [--out out/asr_sv/09]
"""
import argparse
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

TOPICS = {
    "PB信号": ["pinbar", "pin bar", "拼板", "拼把", "鼻子", "脸", "针", "信号", "反转", "k线", "蜡烛"],
    "银行线/支撑阻力": ["银行线", "银行位", "支撑", "阻力", "主力", "区域", "支点", "峰"],
    "资金管理": ["资金管理", "仓位", "手数", "风险", "复利", "盈利", "亏损", "爆仓", "2%", "百分"],
    "交易记录": ["交易记录", "记录表", "截图", "记录一下", "模板"],
    "趋势/空间": ["趋势", "空间", "回调", "盘整", "横向", "周期", "日图", "四小时", "周图", "月图"],
    "心理": ["心理", "情绪", "焦虑", "贪婪", "恐惧", "耐心", "纪律", "心态", "压力"],
    "评分": ["评分", "打分", "几分", "分数", "标准"],
    "止损/出场": ["止损", "止盈", "出场", "平仓", "目标位", "移动止损"],
    "工具/平台": ["mt4", "指标", "模板", "画线", "工具", "安装", "参数", "挂单", "平台"],
    "复盘/计划": ["复盘", "计划", "总结", "预习", "复习"],
}

ORDER = list(TOPICS)


def score(text):
    t = text.lower()
    c = Counter()
    for name, kws in TOPICS.items():
        for k in kws:
            c[name] += t.count(k)
    if not c:
        return None
    name, n = c.most_common(1)[0]
    return name if n > 0 else None


def fmt(sec):
    m, s = divmod(int(sec), 60)
    return "%02d:%02d" % (m, s)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--in", dest="inp", required=True)
    ap.add_argument("--out", default=None)
    ap.add_argument("--gap", type=float, default=90, help="同主题合并的最大间隔（秒）")
    args = ap.parse_args()

    inp = Path(args.inp)
    outdir = Path(args.out) if args.out else inp
    outdir.mkdir(parents=True, exist_ok=True)

    videos = []
    for p in sorted(inp.glob("*.jsonl")):
        if p.name.startswith("_"):
            continue
        segs = [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]
        if not segs:
            continue
        blocks = []
        for s in segs:
            topic = score(s["text"]) or "其他"
            if blocks and blocks[-1]["topic"] == topic and s["start"] - blocks[-1]["end"] <= args.gap:
                blocks[-1]["end"] = s["end"]
                blocks[-1]["text"] += s["text"]
            else:
                blocks.append({"topic": topic, "start": s["start"], "end": s["end"], "text": s["text"]})
        dur = max(s["end"] for s in segs)
        chars = sum(len(s["text"]) for s in segs)
        videos.append({"file": p.stem, "duration": dur, "chars": chars, "blocks": blocks})

    # 全局统计
    topic_min = Counter()
    topic_videos = defaultdict(set)
    for v in videos:
        for b in v["blocks"]:
            topic_min[b["topic"]] += (b["end"] - b["start"]) / 60
            topic_videos[b["topic"]].add(v["file"])

    md = ["# 09 年课程内容索引（按转写文本）", ""]
    md.append("| 主题 | 覆盖视频数 | 累计时长(分) |")
    md.append("|---|---:|---:|")
    for t, mins in topic_min.most_common():
        md.append("| %s | %d | %.0f |" % (t, len(topic_videos[t]), mins))
    md.append("")
    for v in videos:
        md.append("## %s" % v["file"])
        md.append("时长 %.1f 分钟 · 转写 %d 字" % (v["duration"] / 60, v["chars"]))
        md.append("")
        md.append("| 时间 | 主题 | 内容摘要 |")
        md.append("|---|---|---|")
        for b in v["blocks"]:
            if b["end"] - b["start"] < 20:
                continue
            snippet = re.sub(r"\s+", "", b["text"])[:60]
            md.append("| %s–%s | %s | %s… |" % (fmt(b["start"]), fmt(b["end"]), b["topic"], snippet))
        md.append("")

    (outdir / "_index.md").write_text("\n".join(md), encoding="utf-8")
    (outdir / "_index.json").write_text(json.dumps(videos, ensure_ascii=False, indent=1), encoding="utf-8")
    print("videos", len(videos), "topics", len(topic_min))
    for t, m in topic_min.most_common():
        print("  %-12s %5.0f min  in %d videos" % (t, m, len(topic_videos[t])))


if __name__ == "__main__":
    main()
