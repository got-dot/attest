# -*- coding: utf-8 -*-
"""attest init 测试：非交互生成、字段完整、主题补齐。"""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def run(*args):
    return subprocess.run(
        [sys.executable, "-m", "scripts.init_config", *args],
        cwd=str(ROOT), capture_output=True, text=True, encoding="utf-8",
    )


def test_init_generates_config(tmp_path):
    r = run("--name", "demo_x", "--topics", "甲,乙", "--role", "测试助手",
            "--glossary", "错=对", "-y", "--out", str(tmp_path))
    assert r.returncode == 0, r.stderr
    f = tmp_path / "demo_x.json"
    assert f.exists()
    data = json.loads(f.read_text(encoding="utf-8"))
    assert data["name"] == "demo_x"
    assert data["topics"] == ["甲", "乙", "其他"]
    assert data["glossary"] == [["错", "对"]]
    assert data["prompt_role"] == "测试助手"


def test_init_defaults_when_no_topics(tmp_path):
    r = run("--name", "demo_y", "-y", "--out", str(tmp_path))
    assert r.returncode == 0
    data = json.loads((tmp_path / "demo_y.json").read_text(encoding="utf-8"))
    assert len(data["topics"]) >= 4
    assert "其他" in data["topics"]


def test_generated_config_is_loadable(tmp_path, monkeypatch):
    r = run("--name", "demo_z", "--topics", "一,二", "-y", "--out", str(tmp_path))
    assert r.returncode == 0
    monkeypatch.setenv("EXTRACT_CONFIG_DIR", str(tmp_path))
    monkeypatch.setenv("EXTRACT_PROFILE", "demo_z")
    from src.core import profile
    profile.load.cache_clear()
    assert profile.topics() == ["一", "二", "其他"]
