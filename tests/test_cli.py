# -*- coding: utf-8 -*-
"""et 入口的纯逻辑测试（不真跑子进程）。"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import cli  # noqa: E402


def test_unknown_command_returns_2(capsys):
    assert cli.main(["nope"]) == 2
    out = capsys.readouterr().out
    assert "未知子命令" in out


def test_help_and_version(capsys):
    assert cli.main(["help"]) == 0
    assert "attest status" in capsys.readouterr().out
    assert cli.main(["--version"]) == 0


def test_status_json_shape(monkeypatch, capsys):
    monkeypatch.setattr(cli, "_counts", lambda: {"raw_ok": False, "raw": "/x"})
    monkeypatch.setattr(cli, "_fresh", lambda: [{"stage": "docs", "state": "fresh", "why": "", "inputs": 1, "cmd": "x"}])
    assert cli.main(["status", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert "counts" in data and "stages" in data
    assert data["stages"][0]["stage"] == "docs"


def test_status_suggests_next_stage(monkeypatch, capsys):
    monkeypatch.setattr(cli, "_counts", lambda: {"raw_ok": False, "raw": "/x"})
    monkeypatch.setattr(cli, "_fresh", lambda: [
        {"stage": "docs", "state": "stale", "why": "输入/代码变了", "inputs": 1, "cmd": "x"},
        {"stage": "evidence", "state": "fresh", "why": "", "inputs": 1, "cmd": "y"},
    ])
    cli.main(["status"])
    out = capsys.readouterr().out
    assert "下一步：attest docs" in out


def test_docs_passes_defaults(monkeypatch):
    seen = {}

    def fake_run(mod, *args, **kw):
        seen["mod"] = mod
        seen["args"] = list(args)
        return 0

    monkeypatch.setattr(cli, "_run", fake_run)
    cli.main(["docs"])
    assert seen["mod"] == "scripts.doc_extract"
    assert "--in" in seen["args"] and "--out" in seen["args"]


def test_docs_keeps_user_args(monkeypatch):
    seen = {}

    def fake_run(mod, *args, **kw):
        seen["args"] = list(args)
        return 0

    monkeypatch.setattr(cli, "_run", fake_run)
    cli.main(["docs", "--limit", "3", "--in", "/tmp/x"])
    assert seen["args"].count("--in") == 1
    assert "--limit" in seen["args"]
