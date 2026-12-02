# -*- coding: utf-8 -*-
"""OCR 参数解析层测试（纯逻辑，不加载模型）。"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import ocr_engine as oe  # noqa: E402


def _plan(tmp_path, **kw):
    p = tmp_path / "plan.json"
    p.write_text(json.dumps(kw), encoding="utf-8")
    return p


def test_cli_wins_over_everything(tmp_path, monkeypatch):
    plan = _plan(tmp_path, workers=3, device="cpu")
    monkeypatch.setenv("EXTRACT_OCR_WORKERS", "2")
    o = oe.resolve_opts(workers=1, plan_path=plan)
    assert o["workers"] == 1


def test_env_wins_over_plan(tmp_path, monkeypatch):
    plan = _plan(tmp_path, workers=3)
    monkeypatch.setenv("EXTRACT_OCR_WORKERS", "2")
    o = oe.resolve_opts(plan_path=plan)
    assert o["workers"] == 2


def test_plan_used_when_no_cli_no_env(tmp_path, monkeypatch):
    plan = _plan(tmp_path, workers=4, dpi=200, batch=32)
    monkeypatch.delenv("EXTRACT_OCR_WORKERS", raising=False)
    monkeypatch.delenv("EXTRACT_OCR_DPI", raising=False)
    o = oe.resolve_opts(plan_path=plan)
    assert o["workers"] == 4 and o["dpi"] == 200 and o["batch"] == 32


def test_auto_threads_single_process_equal_cores(tmp_path, monkeypatch):
    monkeypatch.delenv("EXTRACT_OCR_THREADS", raising=False)
    monkeypatch.setattr(oe.os, "cpu_count", lambda: 8)
    o = oe.resolve_opts(workers=1, threads="auto", plan_path=tmp_path / "none.json")
    assert o["threads"] == 8


def test_auto_threads_multi_process_is_one(tmp_path, monkeypatch):
    monkeypatch.delenv("EXTRACT_OCR_THREADS", raising=False)
    monkeypatch.setattr(oe.os, "cpu_count", lambda: 8)
    o = oe.resolve_opts(workers=3, threads="auto", plan_path=tmp_path / "none.json")
    assert o["threads"] == 1


def test_device_auto_falls_back_to_cpu(tmp_path, monkeypatch):
    monkeypatch.delenv("EXTRACT_OCR_DEVICE", raising=False)
    monkeypatch.setattr(oe, "available_providers", lambda: ["CPUExecutionProvider"])
    o = oe.resolve_opts(plan_path=tmp_path / "none.json")
    assert o["device"] == "cpu"
    assert "use_cuda" not in o["engine"] and "use_dml" not in o["engine"]


def test_device_auto_prefers_cuda(tmp_path, monkeypatch):
    monkeypatch.delenv("EXTRACT_OCR_DEVICE", raising=False)
    monkeypatch.setattr(oe, "available_providers",
                        lambda: ["CUDAExecutionProvider", "CPUExecutionProvider"])
    o = oe.resolve_opts(plan_path=tmp_path / "none.json")
    assert o["device"] == "cuda" and o["engine"]["use_cuda"] is True


def test_engine_opts_have_fast_defaults(tmp_path):
    o = oe.resolve_opts(plan_path=tmp_path / "none.json")
    e = o["engine"]
    assert e["use_cls"] is False
    assert e["limit_type"] == "max" and e["limit_side_len"] == 960
    assert e["rec_batch_num"] == 16


def test_workers_never_below_one(tmp_path):
    o = oe.resolve_opts(workers=0, plan_path=tmp_path / "none.json")
    assert o["workers"] == 1
