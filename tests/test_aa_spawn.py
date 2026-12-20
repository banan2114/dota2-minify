"""Temporary: how a detached process behaves on this runner."""

import os
import subprocess
import sys

import pytest

WINDOWS_ONLY = pytest.mark.skipif(not sys.platform.startswith("win"), reason="detaching is a Windows flag")


@WINDOWS_ONLY
def test_experiment_spawn(tmp_path):
    notes = []
    for name, flags in {
        "detached_group": getattr(subprocess, "DETACHED_PROCESS", 0)
        | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
        "no_window": getattr(subprocess, "CREATE_NO_WINDOW", 0),
        "plain": 0,
    }.items():
        marker = tmp_path / f"{name}.txt"
        script = tmp_path / f"{name}.cmd"
        script.write_text(
            f'@echo off\r\n>"{marker}" echo variant={name}\r\nexit /b 7\r\n', encoding="ascii", newline=""
        )
        try:
            process = subprocess.Popen(
                [os.environ.get("COMSPEC", "cmd.exe"), "/d", "/c", str(script)],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                close_fds=True,
                creationflags=flags,
            )
            code = process.wait(timeout=60)
            notes.append(f"{name}=code={code} marker={'YES' if marker.exists() else 'NO'}")
        except OSError as error:
            notes.append(f"{name}=raised {error}")
        except subprocess.TimeoutExpired:
            notes.append(f"{name}=hung")
            process.kill()
    assert "marker=NO" not in " ".join(notes) and "raised" not in " ".join(notes), " | ".join(notes)
