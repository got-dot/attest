# -*- coding: utf-8 -*-
"""按机器实际负载动态调整并发（AIMD：快了就加、挤了就减）。

原则：
- 只调"并发"这种可以随时回退的东西；不静默改质量参数（dpi/检测尺寸），
  否则同一批数据两次跑出来的结果会不一样；
- 质量只在一种情况下升级：低质量渲染什么都没读出来 -> 该页用高质量重试一次。
"""
import os


def _clamp(v, lo, hi):
    return max(lo, min(hi, v))


def sample_load():
    """返回 (每核负载, 内存使用率)。拿不到就返回 (0, 0)，表示"不知道"，不因此改并发。"""
    try:
        import psutil
    except Exception:
        return 0.0, 0.0
    cores = os.cpu_count() or 1
    try:
        # 第一次调用 cpu_percent(interval=None) 恒为 0，先预热一次
        if getattr(sample_load, "_primed", False) is False:
            psutil.cpu_percent(interval=0.2)
            sample_load._primed = True
        load = psutil.cpu_percent(interval=None) / 100.0
        mem = psutil.virtual_memory().percent / 100.0
        return load, mem
    except Exception:
        return 0.0, 0.0


class Governor:
    """简单 AIMD 控制器：load 高就减一，load 低且内存宽裕就加一。"""

    def __init__(self, max_workers=None, cpu_hi=0.85, cpu_lo=0.55, mem_hi=0.85,
                 min_workers=1):
        cores = os.cpu_count() or 1
        self.max_workers = max(1, int(max_workers or min(4, max(1, cores - 1))))
        self.min_workers = max(1, int(min_workers))
        self.cpu_hi, self.cpu_lo, self.mem_hi = cpu_hi, cpu_lo, mem_hi
        self.last = None

    def next_workers(self, current):
        load, mem = sample_load()
        cur = _clamp(int(current), self.min_workers, self.max_workers)
        if load <= 0 and mem <= 0:
            return cur, ""  # 采样不可用，保持
        if load >= self.cpu_hi or mem >= self.mem_hi:
            n = _clamp(cur - 1, self.min_workers, self.max_workers)
            why = "负载高" if load >= self.cpu_hi else "内存紧"
            return n, "%s（cpu %.0f%%, mem %.0f%%）%d->%d" % (why, load * 100, mem * 100, cur, n)
        if load <= self.cpu_lo and mem <= 0.75 and cur < self.max_workers:
            n = cur + 1
            return n, "机器有余量（cpu %.0f%%, mem %.0f%%）%d->%d" % (load * 100, mem * 100, cur, n)
        return cur, ""


def should_escalate(text, dpi, escalate_dpi=250):
    """低质量渲染没读出东西时，用更高质量重试一页。"""
    if dpi >= escalate_dpi:
        return False
    return len((text or "").strip()) < 20
