"""Temporary: how the wait loop has to be written and started."""

import os
import subprocess
import sys

import pytest

from core import update

WINDOWS_ONLY = pytest.mark.skipif(not sys.platform.startswith("win"), reason="detaching is a Windows flag")

PIPELINE = [
    "@echo off",
    'tasklist /FI "IMAGENAME eq Minify.exe" 2>nul | find /I "Minify.exe" >nul',
    ">MARKER echo r=%ERRORLEVEL%",
]
NO_PIPE = [
    "@echo off",
    'tasklist /FI "IMAGENAME eq Minify.exe" >"%TEMP%\\minify-probe.txt" 2>nul',
    'find /I "Minify.exe" "%TEMP%\\minify-probe.txt" >nul',
    ">MARKER echo r=%ERRORLEVEL%",
]


@WINDOWS_ONLY
def test_experiment_spawn(tmp_path):
    notes = []
    variants = [
        ("detached_pipe", getattr(subprocess, "DETACHED_PROCESS", 0), PIPELINE),
        ("no_window_pipe", getattr(subprocess, "CREATE_NO_WINDOW", 0), PIPELINE),
        ("detached_nopipe", getattr(subprocess, "DETACHED_PROCESS", 0), NO_PIPE),
        ("no_window_nopipe", getattr(subprocess, "CREATE_NO_WINDOW", 0), NO_PIPE),
        ("full_no_window", getattr(subprocess, "CREATE_NO_WINDOW", 0), update.restart_script(4, 1).splitlines()),
    ]
    environment = dict(os.environ)
    logs = tmp_path / "logs"
    logs.mkdir()
    installer = tmp_path / "installer.bat"
    installer.write_text('@echo off\r\necho ran>"%~dp0installed.txt"\r\nexit /b 0\r\n', encoding="ascii")
    environment.update(
        MINIFY_UPDATE_INSTALLER=str(installer),
        MINIFY_UPDATE_APP=str(installer),
        MINIFY_UPDATE_LOG=str(logs / "update_y.log"),
        MINIFY_UPDATE_RESULT=str(logs / "update_y.result"),
        MINIFY_UPDATE_DIR=str(tmp_path),
    )
    for name, flags, lines in variants:
        marker = tmp_path / f"{name}.txt"
        script = tmp_path / f"{name}.cmd"
        body = [line.replace("MARKER", str(marker)) for line in lines if line.strip()]
        script.write_text("\r\n".join(body) + "\r\n", encoding="ascii", newline="")
        process = subprocess.Popen(
            [os.environ.get("COMSPEC", "cmd.exe"), "/d", "/c", str(script)],
            env=environment,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            close_fds=True,
            creationflags=flags,
        )
        try:
            process.wait(timeout=30)
            outcome = "ran"
        except subprocess.TimeoutExpired:
            process.kill()
            outcome = "HUNG"
        if name.startswith("full"):
            notes.append(f"{name}={outcome} logs={sorted(os.listdir(logs))}")
        else:
            notes.append(f"{name}={outcome} marker={'YES' if marker.exists() else 'NO'}")
    pytest.fail(" | ".join(notes))
