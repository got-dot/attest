# -*- coding: utf-8 -*-
"""领域配置（profile）测试：默认值、环境变量、自定义文件。"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.core import profile  # noqa: E402


def _reset():
    profile.load.cache_clear()


def test_default_profile_has_topics_and_no_crash(tmp_path, monkeypatch):
    monkeypatch.setenv("EXTRACT_CONFIG_DIR", str(tmp_path))
    monkeypatch.delenv("EXTRACT_PROFILE", raising=False)
    _reset()
    p = profile.load()
    assert p["name"] == "generic"
    assert len(p["topics"]) >= 3
    assert profile.glossary() == []


def test_env_profile_selects_file(tmp_path, monkeypatch):
    (tmp_path / "custom.json").write_text(json.dumps({
        "name": "custom", "topics": ["甲", "乙"], "glossary": [["错", "对"]]
    }, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setenv("EXTRACT_CONFIG_DIR", str(tmp_path))
    monkeypatch.setenv("EXTRACT_PROFILE", "custom")
    _reset()
    assert profile.topics() == ["甲", "乙"]
    assert profile.glossary() == [("错", "对")]


def test_missing_profile_falls_back(tmp_path, monkeypatch):
    monkeypatch.setenv("EXTRACT_CONFIG_DIR", str(tmp_path))
    monkeypatch.setenv("EXTRACT_PROFILE", "nope")
    _reset()
    assert profile.load()["name"] in ("nope", "generic")
    assert profile.topics()


def test_bad_json_is_ignored(tmp_path, monkeypatch):
    (tmp_path / "broken.json").write_text("{not json", encoding="utf-8")
    monkeypatch.setenv("EXTRACT_CONFIG_DIR", str(tmp_path))
    monkeypatch.setenv("EXTRACT_PROFILE", "broken")
    _reset()
    assert profile.topics()


def test_available_lists_json_files(tmp_path, monkeypatch):
    (tmp_path / "a.json").write_text("{}", encoding="utf-8")
    (tmp_path / "b.json").write_text("{}", encoding="utf-8")
    monkeypatch.setenv("EXTRACT_CONFIG_DIR", str(tmp_path))
    _reset()
    assert profile.available() == ["a", "b"]


def test_shipped_profiles_exist():
    _reset()
    names = profile.available()
    assert "generic" in names
