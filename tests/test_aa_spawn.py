"""Temporary: which line of the handover script blocks on this runner."""

import os
import subprocess
import sys

import pytest

from core import update

WINDOWS_ONLY = pytest.mark.skipif(not sys.platform.startswith("win"), reason="detaching is a Windows flag")

CASES = {
    "write": ["@echo off", ">MARKER echo ok"],
    "tasklist_pipe": [
        "@echo off",
        'tasklist /FI "IMAGENAME eq Minify.exe" 2>nul | find /I "Minify.exe" >nul',
        ">MARKER echo piped=%ERRORLEVEL%",
    ],
    "tasklist_only": ["@echo off", "tasklist >nul 2>nul", ">MARKER echo tl=%ERRORLEVEL%"],
    "ping": ["@echo off", "ping -n 2 127.0.0.1 >nul", ">MARKER echo pinged"],
    "setlocal_ping": ["@echo off", "setlocal", "set tries=0", "ping -n 2 127.0.0.1 >nul", ">MARKER echo local"],
}


@WINDOWS_ONLY
def test_experiment_spawn(tmp_path):
    logs = tmp_path / "logs"
    logs.mkdir()
    installer = tmp_path / "installer.bat"
    installer.write_text('@echo off\r\necho ran>"%~dp0installed.txt"\r\nexit /b 0\r\n', encoding="ascii")
    environment = dict(os.environ)
    environment.update(
        MINIFY_UPDATE_INSTALLER=str(installer),
        MINIFY_UPDATE_APP=str(installer),
        MINIFY_UPDATE_LOG=str(logs / "update_x.log"),
        MINIFY_UPDATE_RESULT=str(logs / "update_x.result"),
        MINIFY_UPDATE_DIR=str(tmp_path),
    )
    notes = []
    cases = dict(CASES)
    cases["full"] = update.restart_script(wait_seconds=4, settle_seconds=1).splitlines()

    for name, lines in cases.items():
        marker = tmp_path / f"{name}.txt"
        body = [line.replace("MARKER", str(marker)) for line in lines if line.strip()]
        script = tmp_path / f"{name}.cmd"
        script.write_text("\r\n".join(body) + "\r\n", encoding="ascii", newline="")
        process = subprocess.Popen(
            [os.environ.get("COMSPEC", "cmd.exe"), "/d", "/c", str(script)],
            env=environment,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            close_fds=True,
            creationflags=getattr(subprocess, "DETACHED_PROCESS", 0),
        )
        try:
            code = process.wait(timeout=25)
            outcome = f"code={code}"
        except subprocess.TimeoutExpired:
            process.kill()
            outcome = "HUNG"
        if name == "full":
            produced = sorted(os.listdir(logs))
            notes.append(f"{name}={outcome} logs={produced}")
        else:
            notes.append(f"{name}={outcome} marker={'YES' if marker.exists() else 'NO'}")
    pytest.fail(" | ".join(notes))
