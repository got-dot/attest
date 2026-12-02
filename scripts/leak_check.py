# -*- coding: utf-8 -*-
"""发布前泄露检查：扫指定目录，命中禁用词就失败。

用法：python -m scripts.leak_check [目录]
默认扫 ../_publish/attest（即发布产物）。
"""
import argparse
import re
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

# 每条：(正则, 说明)。注意 got-dot 是公开的 GitHub 账号，不能误伤，所以只禁 gotdot。
DENY = [
    (r"gotdot", "本机用户名"),
    (r"/home/user[a-z0-9_-]+", "绝对家目录"),
    (r"[A-Z]:\\\\AI_Workspace", "旧工作区路径"),
    (r"AI_Workspace", "旧工作区路径"),
    (r"常辉", "私有课程/人名"),
    (r"[Rr]obin", "私有课程/人名"),
    (r"罗宾|罗bin", "私有课程/人名"),
    (r"随风|THT|沙沙|峰底", "私有课程/人名"),
    (r"T教", "私有模块"),
    (r"skype", "私有素材名"),
    (r"银行线|支点|PB信号|资金管理", "私有领域术语"),
    (r"止损|止盈|平仓|移动止损", "私有领域术语"),
    (r"MT4|mt4|\bEA\b", "私有下游术语"),
    (r"回测|扫描器|交易", "私有下游术语"),
    (r"01_Robin课程|02_常辉课程|05_QQ群corpus|06_工具与说明", "私有素材目录"),
    (r"extract-tools", "旧项目名"),
    (r"AGENTS\.md|HANDOFF|MORNING|PITFALLS|CONTRACT\.md|BLUEPRINT|COST\.md", "内部治理文档"),
]

SKIP_DIRS = {".git", "__pycache__", ".pytest_cache", "node_modules", ".venv", ".venv-linux"}
SKIP_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".onnx", ".zip", ".exe", ".pyc", ".db"}
# 这些文件里允许出现公开账号名
ALLOW_LINE = re.compile(r"github\.com/got-dot|raw\.githubusercontent\.com/got-dot|img\.shields\.io/github/(stars|forks)/got-dot")


def main():
    ap = argparse.ArgumentParser(description="发布产物泄露检查")
    ap.add_argument("root", nargs="?", default="")
    args = ap.parse_args()
    root = Path(args.root).expanduser() if args.root else Path(__file__).resolve().parents[1] / ".." / "_publish" / "attest"
    root = root.resolve()
    if not root.is_dir():
        print("目录不存在：%s" % root)
        return 2

    hits = []
    for p in root.rglob("*"):
        if not p.is_file() or any(part in SKIP_DIRS for part in p.parts):
            continue
        if p.name == "leak_check.py":
            continue
        if p.suffix.lower() in SKIP_EXT:
            continue
        try:
            text = p.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for i, line in enumerate(text.splitlines(), 1):
            if ALLOW_LINE.search(line):
                continue
            for pat, why in DENY:
                if re.search(pat, line):
                    hits.append((str(p.relative_to(root)), i, why, line.strip()[:110]))
                    break

    if not hits:
        print("干净：%d 个文件无命中" % len(list(root.rglob("*"))))
        return 0
    print("发现 %d 处疑似未脱敏：" % len(hits))
    for f, i, why, line in hits[:80]:
        print("  %-42s:%-4d [%s] %s" % (f, i, why, line))
    if len(hits) > 80:
        print("  ...（共 %d 处）" % len(hits))
    return 1


if __name__ == "__main__":
    sys.exit(main())
