# -*- coding: utf-8 -*-
"""后台任务面板：采集正在跑的进程 + 输出目录进度，算 ETA。

用法：
  python -m scripts.jobs            # 控制台表格
  python -m scripts.jobs --json     # JSON（给页面用）
"""
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

from src.core.paths import app_root as _app_root  # noqa: E402
ROOT = _app_root()
IS_WIN = os.name == "nt"
NO_WINDOW = 0x08000000 if IS_WIN else 0

# 已知任务：按命令行片段匹配用途
# 进程命令行里出现这些片段就认为与项目相关（改名后新旧都要认）
TRACK_HINTS = ("/attest", "attest\\", "attest", "downstream")


def tracked(blob):
    return any(h in blob for h in TRACK_HINTS)


PURPOSE = [
    ("scripts.asr_only", "批量转写（SenseVoice，不调 API）"),
    ("scripts.doc_extract", "文档提取（含扫描件 OCR）"),
    ("scripts.classify", "LLM 分类（花钱）"),
    ("scripts.merge_all", "证据层合并"),
    ("scripts.evidence_pack", "证据层打包"),
    ("scripts.backfill_quotes", "回填原文"),
    ("scripts.export_handoff", "导出交接层"),
    ("scripts.image_ocr", "插图 OCR"),
    ("scripts.tighten_quotes", "引文收紧（最小句窗）"),
    ("scripts.quote_index", "引文索引重建"),
    ("scripts.selftune", "OCR 自调优"),
    ("scripts.doc_extract", "文档提取（含扫描件 OCR）"),
    ("src.video", "视频转写 / 抽帧"),
    ("src.text", "文字稿 / 文档提取"),
    ("src.image", "图片/图表提取"),
    ("src.xls", "交易记录 xls 解析"),
    ("src.consume", "downstream 合并消费"),
    ("src.clean", "downstream 清洗"),
]


def _ps(cmd):
    r = subprocess.run(
        ["powershell", "-NoProfile", "-Command", cmd],
        capture_output=True, text=True, creationflags=NO_WINDOW,
    )
    return r.stdout.strip()


def _win_processes():
    out = _ps(
        "Get-CimInstance Win32_Process -Filter \"Name='python.exe' OR Name='pythonw.exe'\" | "
        "Select-Object ProcessId,ParentProcessId,CommandLine,CreationDate | ConvertTo-Json -Compress"
    )
    if not out:
        return []
    try:
        data = json.loads(out)
    except Exception:
        return []
    if isinstance(data, dict):
        data = [data]
    procs = []
    for p in data:
        cmd = p.get("CommandLine") or ""
        if not tracked(cmd):
            continue
        procs.append({"pid": p.get("ProcessId"), "cmd": cmd})
    return procs


def _posix_processes():
    """Linux/macOS：直接读 /proc（macOS 退化成 ps）。"""
    procs = []
    proc = Path("/proc")
    if proc.is_dir():
        for d in proc.iterdir():
            if not d.name.isdigit():
                continue
            try:
                cmd = (d / "cmdline").read_bytes().replace(b"\0", b" ").decode("utf-8", "replace")
            except Exception:
                continue
            cmd = cmd.strip()
            if not cmd or "python" not in cmd:
                continue
            # 用 --src 相对路径跑时 cmdline 里没有项目名，再看工作目录
            try:
                cwd = os.readlink(str(d / "cwd"))
            except Exception:
                cwd = ""
            blob = cmd + " " + cwd
            if not tracked(blob):
                continue
            procs.append({"pid": int(d.name), "cmd": cmd})
        return procs
    try:
        out = subprocess.run(["ps", "-axo", "pid=,command="], capture_output=True, text=True).stdout
    except Exception:
        return []
    for line in out.splitlines():
        line = line.strip()
        if not line:
            continue
        if not tracked(line):
            continue
        if "python" not in line:
            continue
        pid, _, cmd = line.partition(" ")
        try:
            procs.append({"pid": int(pid), "cmd": cmd.strip()})
        except ValueError:
            continue
    return procs


def list_python_processes():
    return _win_processes() if IS_WIN else _posix_processes()


def _start_ts(pid):
    if not IS_WIN:
        try:
            tck = os.sysconf("SC_CLK_TCK")
            btime = 0
            for line in Path("/proc/stat").read_text().splitlines():
                if line.startswith("btime "):
                    btime = int(line.split()[1])
                    break
            fields = Path("/proc/%d/stat" % pid).read_text().rsplit(")", 1)[1].split()
            return btime + int(fields[19]) / tck
        except Exception:
            return None
    out = _ps("(Get-Process -Id %s -ErrorAction SilentlyContinue).StartTime.ToString('o')" % pid)
    try:
        from datetime import datetime as _dt
        return _dt.fromisoformat(out).timestamp()
    except Exception:
        return None


def _mem(pid):
    if not IS_WIN:
        try:
            for line in Path("/proc/%d/status" % pid).read_text().splitlines():
                if line.startswith("VmRSS:"):
                    return int(line.split()[1]) * 1024
        except Exception:
            pass
        return 0
    out = _ps("(Get-Process -Id %s -ErrorAction SilentlyContinue).WorkingSet64" % pid)
    try:
        return int(out)
    except Exception:
        return 0


def _arg(cmd, name):
    m = re.search(r"--%s\s+(?:\"([^\"]+)\"|(\S+))" % re.escape(name), cmd)
    if not m:
        return None
    return m.group(1) or m.group(2)


VIDEO_EXT = {".mp4", ".ts", ".wmv", ".f4v", ".avi", ".mkv", ".mov"}
DOC_EXT = {".doc", ".docx", ".pdf", ".ppt", ".pptx", ".txt", ".csv", ".md", ".htm", ".html"}


def _progress_from_dir(inp, outdir, started, exts=VIDEO_EXT, unit="视频"):
    """按输出 jsonl 数量 / 输入文件数量算进度。"""
    if not inp or not outdir:
        return None
    inp = Path(inp) if Path(inp).is_absolute() else ROOT / inp
    outdir = Path(outdir) if Path(outdir).is_absolute() else ROOT / outdir
    if not inp.is_dir() or not outdir.is_dir():
        return None
    total = sum(1 for p in inp.rglob("*") if p.is_file() and p.suffix.lower() in exts)
    if not total:
        return None
    done = 0
    recent = 0
    now = time.time()
    produced = list(outdir.glob("*.jsonl")) + list(outdir.glob("*.json"))
    for p in produced:
        if p.stat().st_size > 0:
            done += 1
            if now - p.stat().st_mtime < 900:
                recent += 1
    rate = None
    if started and done:
        elapsed = max(1.0, now - started)
        rate = done / elapsed
    eta = None
    if rate and rate > 0:
        eta = max(0, (total - done) / rate)
    return {"done": done, "total": total, "unit": unit, "eta_seconds": eta}


def discover():
    now = time.time()
    jobs = []
    for p in list_python_processes():
        cmd = p["cmd"]
        if "scripts.jobs" in cmd or "scripts.jobs_server" in cmd or "scripts.panel" in cmd:
            continue
        title = None
        for key, purpose in PURPOSE:
            if key in cmd:
                title = purpose
                break
        title = title or "未知 Python 任务"
        started = _start_ts(p["pid"])
        inp = _arg(cmd, "in")
        outdir = _arg(cmd, "out") or _arg(cmd, "asr-out")
        if "scripts.doc_extract" in cmd:
            prog = _progress_from_dir(inp, outdir, started, DOC_EXT, "文档")
        else:
            prog = _progress_from_dir(inp, outdir, started)
        jobs.append({
            "pid": p["pid"],
            "title": title,
            "cmd": cmd[:300],
            "started": datetime.fromtimestamp(started).strftime("%H:%M:%S") if started else "-",
            "elapsed": int(now - started) if started else None,
            "progress": prog,
            "memory_mb": round(_mem(p["pid"]) / 1048576, 0),
        })
    return {"generated": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "jobs": jobs}


def _fmt_dur(sec):
    if sec is None:
        return "-"
    sec = int(sec)
    h, m = divmod(sec, 3600)
    m, s = divmod(m, 60)
    return ("%dh%02dm" % (h, m)) if h else ("%dm%02ds" % (m, s))


def main():
    data = discover()
    if "--json" in sys.argv:
        print(json.dumps(data, ensure_ascii=False, indent=2))
        return
    print("任务面板  %s" % data["generated"])
    if not data["jobs"]:
        print("（没有正在运行的 attest / downstream 任务）")
        return
    for j in data["jobs"]:
        prog = j["progress"]
        if prog:
            bar_len = 20
            filled = int(bar_len * prog["done"] / max(1, prog["total"]))
            bar = "█" * filled + "·" * (bar_len - filled)
            line = "%s %d/%d %s  剩余 %s" % (
                bar, prog["done"], prog["total"], prog["unit"], _fmt_dur(prog["eta_seconds"]))
        else:
            line = "（进度未知）"
        print("\n● %s" % j["title"])
        print("  PID %s  已跑 %s  内存 %.0fMB" % (j["pid"], _fmt_dur(j["elapsed"]), j["memory_mb"]))
        print("  %s" % line)
        print("  %s" % j["cmd"])


if __name__ == "__main__":
    main()
