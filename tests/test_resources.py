# -*- coding: utf-8 -*-
"""自适应调度（Governor / 升质重试）测试。"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import resources as rs  # noqa: E402


def test_governor_shrinks_on_high_load(monkeypatch):
    monkeypatch.setattr(rs, "sample_load", lambda: (0.95, 0.40))
    g = rs.Governor(max_workers=4)
    n, why = g.next_workers(3)
    assert n == 2 and "负载高" in why


def test_governor_shrinks_on_memory_pressure(monkeypatch):
    monkeypatch.setattr(rs, "sample_load", lambda: (0.30, 0.92))
    g = rs.Governor(max_workers=4)
    n, why = g.next_workers(3)
    assert n == 2 and "内存紧" in why


def test_governor_grows_when_idle(monkeypatch):
    monkeypatch.setattr(rs, "sample_load", lambda: (0.20, 0.30))
    g = rs.Governor(max_workers=4)
    n, why = g.next_workers(2)
    assert n == 3 and "余量" in why


def test_governor_clamps_to_bounds(monkeypatch):
    monkeypatch.setattr(rs, "sample_load", lambda: (0.99, 0.10))
    g = rs.Governor(max_workers=4, min_workers=1)
    assert g.next_workers(1)[0] == 1
    monkeypatch.setattr(rs, "sample_load", lambda: (0.10, 0.10))
    assert g.next_workers(4)[0] == 4


def test_governor_keeps_workers_when_sampling_unavailable(monkeypatch):
    monkeypatch.setattr(rs, "sample_load", lambda: (0.0, 0.0))
    g = rs.Governor(max_workers=4)
    n, why = g.next_workers(2)
    assert n == 2 and why == ""


def test_should_escalate_only_when_empty_and_low_dpi():
    assert rs.should_escalate("", 150) is True
    assert rs.should_escalate("短", 150) is True
    assert rs.should_escalate("这一页有足够多的文字内容可以正常识别，说明渲染质量够用", 150) is False
    assert rs.should_escalate("", 250) is False
