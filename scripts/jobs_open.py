# -*- coding: utf-8 -*-
"""确保任务面板在跑，并弹出浏览器。后台任务启动时调用。

用法：python -m scripts.jobs_open [--no-browser]
环境变量 EXTRACT_NO_PANEL=1 可跳过（例如 CI / 一次性小脚本）。
"""
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = __import__('pathlib').Path(__file__).resolve().parents[1]
IS_WIN = os.name == "nt"
NO_WINDOW = 0x08000000 if IS_WIN else 0
PORT = 8765
URL = "http://127.0.0.1:%d" % PORT


def _alive():
    try:
        urllib.request.urlopen(URL + "/api/jobs", timeout=1.5).read()
        return True
    except Exception:
        return False


EDGE = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
]
CHROME = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
]


def open_window(url):
    """优先用 Edge/Chrome 的 app 模式（独立窗口）；找不到就用系统默认浏览器。"""
    for exe in EDGE + CHROME:
        if os.path.exists(exe):
            subprocess.Popen([exe, "--app=" + url, "--window-size=560,760"],
                             creationflags=NO_WINDOW, close_fds=True)
            return
    if not IS_WIN:
        for opener in ("xdg-open", "open"):
            if shutil.which(opener):
                subprocess.Popen([opener, url], stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL, start_new_session=True)
                return
        return
    os.startfile(url)  # noqa: 只在 Windows 上有


def panel_python():
    """跑面板服务的解释器：Windows 用 pythonw（无控制台），Linux 用当前解释器。"""
    if IS_WIN:
        pyw = ROOT / ".venv" / "Scripts" / "pythonw.exe"
        if pyw.exists():
            return str(pyw)
        pyw = Path(sys.executable).with_name("pythonw.exe")
        if pyw.exists():
            return str(pyw)
    return sys.executable


def ensure_panel(open_browser=True):
    # 用户已有独立面板程序（2026-11-03），默认不再自动弹窗；需要时设 EXTRACT_PANEL_AUTO=1
    if os.environ.get("EXTRACT_PANEL_AUTO", "0") != "1":
        return False
    if os.environ.get("EXTRACT_NO_PANEL") == "1":
        return False
    if not _alive():
        subprocess.Popen(
            [panel_python(), "-m", "scripts.jobs_server"],
            cwd=str(ROOT),
            creationflags=NO_WINDOW,
            close_fds=True,
            start_new_session=not IS_WIN,
        )
        for _ in range(20):
            time.sleep(0.25)
            if _alive():
                break
    if open_browser:
        open_window(URL)
    return True


if __name__ == "__main__":
    ensure_panel(open_browser="--no-browser" not in sys.argv)
