# -*- coding: utf-8 -*-
"""任务面板（TUI）：终端里的实时监控，两个平台一份代码。

用法：
  python -m scripts.panel              # 全屏 TUI，q 退出 / r 刷新 / 空格 暂停 / j k 选择
  python -m scripts.panel --once       # 打一次就退出（脚本/CI 用）
  python -m scripts.panel --json       # 输出 JSON（等同于 scripts.jobs --json）
  python -m scripts.panel --interval 2 # 刷新间隔秒

数据源是同进程直接调用 scripts.jobs.discover()，不起 HTTP、不开浏览器、不监听端口。
"""
import argparse
import json
import os
import shutil
import sys
import time
from datetime import datetime

from scripts import jobs

ESC = chr(27)
CSI = ESC + "["
RESET = CSI + "0m"
DIM = CSI + "2m"
BOLD = CSI + "1m"
CYAN = CSI + "36m"
GREEN = CSI + "32m"
YELLOW = CSI + "33m"
RED = CSI + "31m"
INVERT = CSI + "7m"
ALT_ON = CSI + "?1049h"
ALT_OFF = CSI + "?1049l"
HIDE_CURSOR = CSI + "?25l"
SHOW_CURSOR = CSI + "?25h"
CLEAR = CSI + "2J" + CSI + "H"


def _utf8_console():
    """Windows 控制台切 UTF-8 + 打开 VT 转义（不改全局代码页之外的东西）。"""
    if os.name != "nt":
        return True
    try:
        import ctypes
        k = ctypes.windll.kernel32
        k.SetConsoleOutputCP(65001)
        k.SetConsoleCP(65001)
        h = k.GetStdHandle(-11)
        mode = ctypes.c_uint32()
        if not k.GetConsoleMode(h, ctypes.byref(mode)):
            return False
        k.SetConsoleMode(h, mode.value | 0x0004 | 0x0008)
        return True
    except Exception:
        return False


def _width(s):
    """粗略显示宽度：CJK / 全角算 2。"""
    n = 0
    for ch in s:
        n += 2 if ord(ch) > 0x2E7F else 1
    return n


def _cut(s, limit):
    """按显示宽度截断，超长补省略号（含省略号在内不超 limit）。"""
    if limit <= 0:
        return ""
    if _width(s) <= limit:
        return s
    budget = max(1, limit - 1)
    out = ""
    n = 0
    for ch in s:
        w = 2 if ord(ch) > 0x2E7F else 1
        if n + w > budget:
            break
        out += ch
        n += w
    return out + "…"


def _pad(s, limit):
    s = _cut(s, limit)
    return s + " " * max(0, limit - _width(s))


def _dur(sec):
    if sec is None:
        return "-"
    sec = int(sec)
    h, m = divmod(sec, 3600)
    m, s = divmod(m, 60)
    if h:
        return "%dh%02dm" % (h, m)
    if m:
        return "%dm%02ds" % (m, s)
    return "%ds" % s


def _bar(done, total, width=18):
    if not total:
        return "·" * width
    filled = max(0, min(width, int(width * done / total)))
    return "█" * filled + "·" * (width - filled)


def render(data, selected=0, paused=False, interval=1.0):
    cols = shutil.get_terminal_size((100, 30)).columns
    lines = []
    head = "%s任务面板%s  attest" % (BOLD, RESET)
    meta = "%s 个任务 · %s · 每 %.0fs · q 退出  r 刷新  空格 %s" % (
        len(data["jobs"]), data["generated"], interval, "继续" if paused else "暂停")
    lines.append(_pad(head + "  " + DIM + meta + RESET, cols))
    lines.append(DIM + "─" * max(10, cols) + RESET)

    if not data["jobs"]:
        lines.append("")
        lines.append(DIM + "  没有正在运行的 attest / downstream 任务" + RESET)
        lines.append(DIM + "  提示：跑任务时用 -m scripts.xxx，本面板按进程 + 工作目录识别" + RESET)
        return lines

    idx = max(0, min(selected, len(data["jobs"]) - 1))
    for i, j in enumerate(data["jobs"]):
        mark = "▸" if i == idx else " "
        title = "%s%s %s" % (mark, j["title"], "" if not paused else "")
        lines.append(_cut(CYAN + title + RESET if i == idx else title, cols))
        sub = "   PID %-7s 已跑 %-8s 内存 %5.0fMB" % (j.get("pid"), _dur(j.get("elapsed")), j.get("memory_mb") or 0)
        lines.append(DIM + _cut(sub, cols) + RESET)
        p = j.get("progress")
        if p:
            eta = _dur(p.get("eta_seconds"))
            line = "   " + _bar(p["done"], p["total"]) + " %d/%d %s  剩余 %s" % (
                p["done"], p["total"], p.get("unit", ""), eta)
            lines.append(GREEN + _cut(line, cols) + RESET)
        lines.append(DIM + _cut("   " + (j.get("cmd") or ""), cols) + RESET)
        lines.append("")

    if data["jobs"]:
        cur = data["jobs"][idx]
        lines.append(DIM + "─" * max(10, cols) + RESET)
        lines.append(BOLD + _cut("详情  " + cur["title"], cols) + RESET)
        cmd = cur.get("cmd") or ""
        width = max(20, cols - 4)
        while cmd:
            lines.append("  " + _cut(cmd, width))
            cmd = cmd[width:]
        p = cur.get("progress")
        if p:
            lines.append("  " + GREEN + _cut("进度 %d/%d %s，预计剩余 %s" % (
                p["done"], p["total"], p.get("unit", ""), _dur(p.get("eta_seconds"))), cols) + RESET)
        else:
            lines.append("  " + DIM + "这个任务没带 --in/--out，算不出进度" + RESET)
    return lines


def _read_key(timeout):
    """非阻塞取一个键；返回 None 表示超时。"""
    if os.name == "nt":
        import msvcrt
        end = time.time() + timeout
        while time.time() < end:
            if msvcrt.kbhit():
                ch = msvcrt.getwch()
                if ch in ("\x00", "\xe0"):
                    ch2 = msvcrt.getwch()
                    return {"H": "k", "P": "j"}.get(ch2, ch2)
                return ch
            time.sleep(0.05)
        return None
    import select
    import termios
    import tty
    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)
    try:
        tty.setcbreak(fd)
        r, _, _ = select.select([sys.stdin], [], [], timeout)
        if not r:
            return None
        ch = sys.stdin.read(1)
        if ch == ESC:
            r, _, _ = select.select([sys.stdin], [], [], 0.01)
            if r:
                seq = sys.stdin.read(2)
                return {"[A": "k", "[B": "j"}.get(seq, seq)
            return "q"
        return ch
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old)


def run_tui(interval):
    if not sys.stdout.isatty():
        print(render(jobs.discover()))
        return 0
    _utf8_console()
    sys.stdout.write(ALT_ON + HIDE_CURSOR)
    sys.stdout.flush()
    selected = 0
    paused = False
    data = jobs.discover()
    try:
        while True:
            sys.stdout.write(CLEAR + "\n".join(render(data, selected, paused, interval)) + "\n")
            sys.stdout.flush()
            key = _read_key(0.2 if paused else interval)
            if key in ("q", "Q", ESC):
                break
            if key in ("r", "R"):
                data = jobs.discover()
                paused = False
                continue
            if key == " ":
                paused = not paused
                continue
            if key in ("j", "J", "\t"):
                if data["jobs"]:
                    selected = (selected + 1) % len(data["jobs"])
                continue
            if key in ("k", "K"):
                if data["jobs"]:
                    selected = (selected - 1) % len(data["jobs"])
                continue
            data = jobs.discover()
    except KeyboardInterrupt:
        pass
    finally:
        sys.stdout.write(SHOW_CURSOR + ALT_OFF)
        sys.stdout.flush()
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="任务面板（TUI）")
    ap.add_argument("--once", action="store_true", help="打一次就退出")
    ap.add_argument("--json", action="store_true", help="输出 JSON")
    ap.add_argument("--interval", type=float, default=1.0, help="刷新间隔秒")
    args = ap.parse_args(argv)

    if args.json:
        print(json.dumps(jobs.discover(), ensure_ascii=False, indent=2))
        return 0
    if args.once:
        for line in render(jobs.discover()):
            print(line)
        return 0
    return run_tui(max(0.3, args.interval))


if __name__ == "__main__":
    sys.exit(main())
