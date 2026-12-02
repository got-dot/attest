# -*- coding: utf-8 -*-
"""发布前泄露检查：扫指定目录，命中禁用词就失败。

规则分两层：
- 通用规则（本文件）：家目录、邮箱、旧项目名、内部治理文档名；
- 私有规则（publish/leak_terms.txt，只在私有仓存在）：人名、课程名、领域术语。

用法：python -m scripts.leak_check [目录]
"""
import argparse
import re
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

ROOT = Path(__file__).resolve().parents[1]
TERMS_FILE = ROOT / "publish" / "leak_terms.txt"

GENERIC = [
    (r"/home/user[a-z0-9_-]+", "绝对家目录"),
    (r"[A-Za-z]:\\\\AI_Workspace", "旧工作区路径"),
    (r"AI_Workspace", "旧工作区路径"),
    (r"[A-Za-z0-9._%+-]+@(?!example\.)[A-Za-z0-9.-]+\.[A-Za-z]{2,}", "真实邮箱"),
    (r"extract-tools", "旧项目名"),
    (r"AGENTS\.md|MORNING\.md|PITFALLS\.md|CONTRACT\.md|BLUEPRINT\.md|COST\.md", "内部治理文档"),
]


def load_terms():
    """读私有禁用词；公开仓里没有这个文件，就只用通用规则。"""
    if not TERMS_FILE.exists():
        return []
    out = []
    for line in TERMS_FILE.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        word, _, why = line.partition("|")
        if word:
            out.append((re.escape(word), why or "私有词"))
    return out


SKIP_DIRS = {".git", "__pycache__", ".pytest_cache", "node_modules", ".venv", ".venv-linux"}
SKIP_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".onnx", ".zip", ".exe", ".pyc", ".db"}
ALLOW_LINE = re.compile(r"github\.com/got-dot|raw\.githubusercontent\.com/got-dot|img\.shields\.io/github/(stars|forks)/got-dot")


def main():
    ap = argparse.ArgumentParser(description="发布产物泄露检查")
    ap.add_argument("root", nargs="?", default="")
    args = ap.parse_args()
    root = Path(args.root).expanduser() if args.root else ROOT / ".." / "_publish" / "attest"
    root = root.resolve()
    if not root.is_dir():
        print("目录不存在：%s" % root)
        return 2

    deny = GENERIC + load_terms()
    hits = []
    for p in root.rglob("*"):
        if not p.is_file() or any(part in SKIP_DIRS for part in p.parts):
            continue
        if p.suffix.lower() in SKIP_EXT or p.name == "leak_check.py":
            continue
        try:
            text = p.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for i, line in enumerate(text.splitlines(), 1):
            if ALLOW_LINE.search(line):
                continue
            for pat, why in deny:
                if re.search(pat, line):
                    hits.append((str(p.relative_to(root)), i, why, line.strip()[:110]))
                    break

    if not hits:
        print("干净：%d 个文件无命中（规则 %d 条）" % (len(list(root.rglob("*"))), len(deny)))
        return 0
    print("发现 %d 处疑似未脱敏：" % len(hits))
    for f, i, why, line in hits[:80]:
        print("  %-42s:%-4d [%s] %s" % (f, i, why, line))
    if len(hits) > 80:
        print("  ...（共 %d 处）" % len(hits))
    return 1


if __name__ == "__main__":
    sys.exit(main())
