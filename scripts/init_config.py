# -*- coding: utf-8 -*-
"""交互式生成领域配置：attest init。

不写死任何行业词汇，全部来自回答或参数；生成的文件可直接用
EXTRACT_PROFILE=<name> 生效。
"""
import argparse
import json
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

from src.core.paths import app_root  # noqa: E402

ROOT = app_root()
CONFIG_DIR = ROOT / "config"

DEFAULT_TOPICS = ["概念", "方法/步骤", "流程/规则", "案例", "工具/平台", "风险/注意", "复盘/评估", "其他"]


def ask(prompt, default=""):
    """非交互环境（管道/CI）直接返回默认值。"""
    try:
        if not sys.stdin.isatty():
            return default
        raw = input("%s%s: " % (prompt, (" [%s]" % default) if default else "")).strip()
    except (EOFError, KeyboardInterrupt):
        print()
        return default
    return raw or default


def split_list(s):
    return [x.strip() for x in (s or "").replace("，", ",").split(",") if x.strip()]


def build(args):
    name = args.name or ask("配置名（英文，文件名）", "mydomain")
    role = args.role or ask("提示词里的角色，如「课程内容整理助手」", "课程内容整理助手")
    topics = split_list(args.topics) if args.topics else None
    if not topics:
        raw = ask("主题列表（逗号分隔，留空用通用模板）", "")
        topics = split_list(raw) or list(DEFAULT_TOPICS)
    if "其他" not in topics:
        topics.append("其他")

    glossary = []
    if args.glossary:
        for pair in args.glossary.split(";"):
            k, _, v = pair.partition("=")
            if k.strip() and v.strip():
                glossary.append([k.strip(), v.strip()])
    elif not args.yes:
        raw = ask("术语纠错（格式 错词=对词;错词2=对词2，可留空）", "")
        for pair in (raw or "").split(";"):
            k, _, v = pair.partition("=")
            if k.strip() and v.strip():
                glossary.append([k.strip(), v.strip()])

    return {
        "name": name,
        "description": args.description or "自定义领域",
        "topics": topics,
        "glossary": glossary,
        "course_keywords": split_list(args.keywords) if args.keywords else [],
        "skip_patterns": split_list(args.skip) if args.skip else ["README"],
        "prompt_role": role,
        "noise_topic": "其他",
    }


def main():
    ap = argparse.ArgumentParser(description="生成一个领域配置（config/<name>.json）")
    ap.add_argument("--name", default="", help="配置名，决定文件名")
    ap.add_argument("--topics", default="", help="主题列表，逗号分隔")
    ap.add_argument("--role", default="", help="提示词角色")
    ap.add_argument("--glossary", default="", help="术语纠错，格式 错=对;错2=对2")
    ap.add_argument("--keywords", default="", help="判断噪音用的关键词，逗号分隔")
    ap.add_argument("--skip", default="", help="分类时跳过的文件名片段，逗号分隔")
    ap.add_argument("--description", default="")
    ap.add_argument("--out", default="", help="输出目录（默认 config/）")
    ap.add_argument("-y", "--yes", action="store_true", help="全部用默认值，不提问")
    args = ap.parse_args()

    data = build(args)
    outdir = Path(args.out).expanduser() if args.out else CONFIG_DIR
    outdir.mkdir(parents=True, exist_ok=True)
    target = outdir / ("%s.json" % data["name"])
    if target.exists() and not args.yes:
        if ask("%s 已存在，覆盖？(y/N)" % target, "n").lower() not in ("y", "yes"):
            print("已取消")
            return 1
    target.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print("已生成：%s" % target)
    print("主题 %d 个：%s" % (len(data["topics"]), "、".join(data["topics"])))
    print()
    print("启用方式：")
    print("  export EXTRACT_PROFILE=%s        # Linux / WSL / macOS" % data["name"])
    print("  $env:EXTRACT_PROFILE=\"%s\"       # Windows PowerShell" % data["name"])
    print("  或写进 .env：EXTRACT_PROFILE=%s" % data["name"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
