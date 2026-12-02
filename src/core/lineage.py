# -*- coding: utf-8 -*-
"""产物血缘：给每个阶段的输出目录写一份 _meta.json。

回答三个问题：这批产物是什么时候、用什么代码、由哪次运行生成的；
以及每个文件多少行、内容 sha1（换机器后可以核对是否同一份）。
"""
import hashlib
import json
import os
import platform
import subprocess
import sys
import time
import uuid
from pathlib import Path

from src.core.paths import app_root as _app_root  # noqa: E402
ROOT = _app_root()


def sha1_file(p, chunk=1 << 20):
    h = hashlib.sha1()
    with open(p, "rb") as f:
        while True:
            b = f.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def git_commit():
    try:
        r = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--short", "HEAD"],
                           capture_output=True, text=True, timeout=5)
        return (r.stdout or "").strip() or None
    except Exception:
        return None


def _dirty():
    try:
        r = subprocess.run(["git", "-C", str(ROOT), "status", "--porcelain"],
                           capture_output=True, text=True, timeout=10)
        return bool((r.stdout or "").strip())
    except Exception:
        return None


def describe_dir(folder, patterns=("*.jsonl", "*.json")):
    folder = Path(folder)
    files = {}
    for pat in patterns:
        for p in sorted(folder.glob(pat)):
            if p.name.startswith("_"):
                continue
            entry = {"bytes": p.stat().st_size, "sha1": sha1_file(p), "mtime": int(p.stat().st_mtime)}
            if p.suffix == ".jsonl":
                entry["lines"] = sum(1 for line in p.open("r", encoding="utf-8", errors="ignore")
                                     if line.strip())
            files[p.name] = entry
    return files


def record(stage, target_dir, extra=None):
    target = Path(target_dir)
    target.mkdir(parents=True, exist_ok=True)
    meta = {
        "stage": stage,
        "run_id": time.strftime("%Y%m%dT%H%M%S") + "-" + uuid.uuid4().hex[:6],
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "git_commit": git_commit(),
        "git_dirty": _dirty(),
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "inputs": {},
        "outputs": describe_dir(target),
    }
    if extra:
        meta.update(extra)
    path = target / "_meta.json"
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)
    return path


def load(target_dir):
    p = Path(target_dir) / "_meta.json"
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("stage")
    ap.add_argument("--dir", required=True)
    ap.add_argument("--model", default=None)
    args = ap.parse_args()
    extra = {"model": args.model} if args.model else None
    print(record(args.stage, args.dir, extra))
