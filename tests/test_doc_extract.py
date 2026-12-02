# -*- coding: utf-8 -*-
"""doc_extract 的纯函数测试（不碰 raw、不联网、不调 COM）。"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import doc_extract as de  # noqa: E402


def test_chunk_text_splits_by_900():
    text = "字" * 2000
    segs = de.chunk_text(text, "p")
    assert [s["start"] for s in segs] == ["p1", "p2", "p3"]
    assert sum(len(s["text"]) for s in segs) == 2000
    assert segs[0]["end"] == "p1"


def test_chunk_text_strips_trailing_spaces():
    segs = de.chunk_text("第一行   " + de.NL + "第二行", "c")
    assert segs[0]["text"] == "第一行" + de.NL + "第二行"


def test_chunk_text_empty():
    assert de.chunk_text("   ", "c") == []


def test_win_to_wsl():
    p = Path("D:/corpus/raw/a.doc")
    assert de.win_to_wsl(p) == "/mnt/d/corpus/raw/a.doc"


def test_q_quotes_spaces():
    assert de.q("/mnt/d/a b.doc") == "'/mnt/d/a b.doc'"


def test_source_of_finds_raw_ancestor(tmp_path):
    raw = tmp_path / "raw"
    f = raw / "05_QQ群corpus" / "a.doc"
    f.parent.mkdir(parents=True)
    f.write_text("x")
    assert de.source_of(f, [raw]) == "05_QQ群corpus"


def test_source_of_falls_back_to_bases(tmp_path):
    base = tmp_path / "素材"
    f = base / "03_T" / "文档" / "a.doc"
    f.parent.mkdir(parents=True)
    f.write_text("x")
    assert de.source_of(f, [base]) == "03_T"


def test_source_of_misc(tmp_path):
    f = tmp_path / "loose.doc"
    f.write_text("x")
    assert de.source_of(f, [tmp_path / "nope"]) == "misc"


def test_soffice_cmd_env_override(monkeypatch):
    monkeypatch.setattr(de, "_SOFFICE", "unset")
    monkeypatch.setenv("EXTRACT_SOFFICE", "/opt/lo/soffice")
    assert de.soffice_cmd() == ["/opt/lo/soffice"]
    assert de.is_remote(de.soffice_cmd()) is False
    monkeypatch.setattr(de, "_SOFFICE", "unset")


def test_soffice_args_remote_quotes_paths():
    s = de.soffice_args(True, "/tmp/out dir", ["/mnt/d/a b.doc"], ".docx")
    assert "--convert-to" in s and "'/mnt/d/a b.doc'" in s and "'/tmp/out dir'" in s


def test_soffice_args_local_is_list():
    a = de.soffice_args(False, "/tmp/o", ["/tmp/a.doc"], ".docx")
    assert isinstance(a, list) and a[-1] == "/tmp/a.doc"

def test_soffice_cmd_explicit_ssh_host(monkeypatch):
    monkeypatch.setattr(de, "_SOFFICE", "unset")
    monkeypatch.delenv("EXTRACT_SOFFICE", raising=False)
    monkeypatch.setenv("EXTRACT_SSH_HOST", "buildbox")
    monkeypatch.setattr(de.shutil, "which", lambda name: None)
    cmd = de.soffice_cmd()
    assert cmd[0] == "ssh" and cmd[-1] == "soffice" and cmd[-2] == "buildbox"
    assert de.is_remote(cmd) is True
    monkeypatch.setattr(de, "_SOFFICE", "unset")


def test_soffice_cmd_none_when_nothing_found(monkeypatch):
    monkeypatch.setattr(de, "_SOFFICE", "unset")
    monkeypatch.delenv("EXTRACT_SOFFICE", raising=False)
    monkeypatch.delenv("EXTRACT_SSH_HOST", raising=False)
    monkeypatch.setattr(de.shutil, "which", lambda name: None)
    monkeypatch.setattr(de.os, "name", "posix")
    monkeypatch.setattr(de, "_WIN_SOFFICE", ())
    assert de.soffice_cmd() is None
    monkeypatch.setattr(de, "_SOFFICE", "unset")


def test_to_remote_path_translates_drive():
    assert de.to_remote_path("D:/corpus/raw/a b.doc") == "/mnt/d/corpus/raw/a b.doc"


def test_to_remote_path_keeps_posix_paths(tmp_path):
    if de.os.name == "nt":
        return  # Windows 上 resolve 会带回盘符，这条只对 POSIX 有意义
    p = tmp_path / "a b.doc"
    p.write_text("x")
    assert de.to_remote_path(p) == str(p)
