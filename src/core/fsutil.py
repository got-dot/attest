# -*- coding: utf-8 -*-
"""文件与进程的小工具：原子写、JSONL 追加、阶段锁。

为什么需要：
- 直接 write_text 时被打断，会留下半截 JSON，下游读到要么崩要么静默丢数据；
- 同一阶段跑两份会互相覆盖，且临时文件互相踩。
"""
import json
import os
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

from src.core.paths import app_root as _app_root  # noqa: E402
ROOT = _app_root()
LOCK_DIR = ROOT / "out" / ".lock"


def atomic_write_text(path, text, encoding="utf-8"):
    """写临时文件再 os.replace，保证读到的要么是旧文件、要么是完整新文件。"""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix="." + path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding=encoding, newline="\n") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def atomic_write_json(path, obj, **kw):
    kw.setdefault("ensure_ascii", False)
    atomic_write_text(path, json.dumps(obj, **kw))


def append_jsonl(path, rows):
    """追加 JSONL（单进程内使用；跨进程请先拿阶段锁）。"""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="\n") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def read_jsonl(path):
    path = Path(path)
    if not path.exists():
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                continue  # 跳过被截断的历史行，不让整批失败
    return out


def _pid_alive(pid):
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


@contextmanager
def stage_lock(name, wait=0.0, poll=0.5):
    """同一阶段互斥；拿不到锁且 wait=0 时抛 RuntimeError（带持有者 PID）。"""
    LOCK_DIR.mkdir(parents=True, exist_ok=True)
    lock = LOCK_DIR / (name + ".lock")
    deadline = time.time() + max(0.0, wait)
    while True:
        try:
            fd = os.open(str(lock), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, str(os.getpid()).encode())
            os.close(fd)
            break
        except FileExistsError:
            try:
                holder = int(lock.read_text(encoding="utf-8").strip() or 0)
            except Exception:
                holder = 0
            if holder and not _pid_alive(holder):
                try:
                    lock.unlink()  # 上一个进程崩了，回收僵尸锁
                except OSError:
                    pass
                continue
            if time.time() >= deadline:
                raise RuntimeError("阶段 %s 正在被 PID %s 执行（等锁超时）" % (name, holder or "?"))
            time.sleep(poll)
    try:
        yield lock
    finally:
        try:
            lock.unlink()
        except OSError:
            pass
