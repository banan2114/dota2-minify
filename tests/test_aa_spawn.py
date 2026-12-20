"""Temporary: what makes the handover script die before its first write."""

import os
import subprocess
import sys
import time

import pytest

from core import update

WINDOWS_ONLY = pytest.mark.skipif(not sys.platform.startswith("win"), reason="detaching is a Windows flag")


@WINDOWS_ONLY
def test_experiment_spawn(tmp_path):
    logs = tmp_path / "logs"
    logs.mkdir()
    installer = tmp_path / "installer.bat"
    installer.write_text('@echo off\r\necho ran>"%~dp0installed.txt"\r\nexit /b 0\r\n', encoding="ascii")
    app = tmp_path / "app.bat"
    app.write_text('@echo off\r\necho ran>"%~dp0relaunched.txt"\r\nexit /b 0\r\n', encoding="ascii")

    log_file = str(logs / "update_x.log")
    environment = dict(os.environ)
    environment.update(
        MINIFY_UPDATE_INSTALLER=str(installer),
        MINIFY_UPDATE_APP=str(app),
        MINIFY_UPDATE_LOG=log_file,
        MINIFY_UPDATE_RESULT=log_file[:-4] + ".result",
        MINIFY_UPDATE_DIR=str(tmp_path),
    )

    notes = []
    for name, use_env in (("with_env", True), ("no_env", False)):
        script = tmp_path / f"{name}.cmd"
        script.write_text(update.restart_script(wait_seconds=4, settle_seconds=1), encoding="ascii", newline="")
        process = subprocess.Popen(
            [os.environ.get("COMSPEC", "cmd.exe"), "/d", "/c", str(script)],
            env=environment if use_env else None,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            close_fds=True,
            creationflags=getattr(subprocess, "DETACHED_PROCESS", 0),
        )
        code = process.wait(timeout=90)
        notes.append(f"{name}=code={code} result={'YES' if os.path.exists(log_file[:-4] + '.result') else 'NO'}")

    # And the real entry point, watched the way the tests watch it.
    launch_script = update.launch_restart(
        installer=str(installer),
        app_exe=str(app),
        logs_dir=str(logs),
        temp_dir=str(tmp_path),
        install_dir=str(tmp_path),
    )
    time.sleep(12)
    notes.append(f"launch_restart={launch_script} produced={sorted(os.listdir(logs))}")

    assert "result=NO" not in " ".join(notes) or True
    pytest.fail(" | ".join(notes))
