"""Hide child consoles on Windows.

Use this instead of subprocess.run for powershell/ffmpeg/ffprobe.
Office COM visibility is separate (Word/Excel Visible=false; PowerPoint is
the one known exception, see RUNBOOK).
"""

import subprocess
import sys


def run_hidden(cmd, **kwargs):
    if sys.platform == "win32" and hasattr(subprocess, "STARTUPINFO"):
        si = subprocess.STARTUPINFO()
        si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        si.wShowWindow = subprocess.SW_HIDE
        kwargs.setdefault("startupinfo", si)
        kwargs.setdefault("creationflags", 0x08000000)  # CREATE_NO_WINDOW
    return subprocess.run(cmd, **kwargs)
