"""The handover itself: wait for the app, install, come back.

Every build so far compiled the installer and tested the strings it is built from, and the
one part nobody ran was the thing that actually does the update - a batch file waiting for
a process to die, starting the setup, recording what it said and putting the window back.
That is where "cmd starts and nothing happens" lives, so it runs for real here: on Windows
in CI, with an installer that is a stand-in and an app that is a real process named
Minify.exe.
"""

import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

from core import update

WINDOWS_ONLY = pytest.mark.skipif(not sys.platform.startswith("win"), reason="the handover is a batch file")


@pytest.fixture
def stage(tmp_path):
    """An installer that records that it ran, an app to come back to, and a process named
    Minify.exe for the script to wait for."""
    installer = tmp_path / "installer.bat"
    installer.write_text('@echo off\r\necho installed>"%~dp0installed.txt"\r\nexit /b 0\r\n', encoding="ascii")

    app = tmp_path / "app.bat"
    app.write_text('@echo off\r\necho started>"%~dp0relaunched.txt"\r\nexit /b 0\r\n', encoding="ascii")

    # ping.exe copies itself into a process whose image name is Minify.exe: exactly what
    # `tasklist /FI "IMAGENAME eq Minify.exe"` is looking for.
    source = Path(os.environ["SystemRoot"]) / "System32" / "ping.exe"
    decoy = tmp_path / "Minify.exe"
    shutil.copyfile(source, decoy)

    return {
        "installer": installer,
        "app": app,
        "decoy": decoy,
        "dir": tmp_path,
        "log": str(tmp_path / "update.log"),
        "result": str(tmp_path / "update.result"),
        "script": tmp_path / "minify-update.cmd",
    }


def run_script(stage, visible=False):
    stage["script"].write_text(
        update.restart_script(wait_seconds=10, settle_seconds=1, visible=visible), encoding="ascii", newline=""
    )
    environment = dict(os.environ)
    environment["MINIFY_UPDATE_INSTALLER"] = str(stage["installer"])
    environment["MINIFY_UPDATE_APP"] = str(stage["app"])
    environment["MINIFY_UPDATE_LOG"] = stage["log"]
    environment["MINIFY_UPDATE_RESULT"] = stage["result"]
    environment["MINIFY_UPDATE_DIR"] = str(stage["dir"])
    started = time.perf_counter()
    completed = subprocess.run(
        [os.environ.get("COMSPEC", "cmd.exe"), "/d", "/c", str(stage["script"])],
        env=environment,
        capture_output=True,
        text=True,
        timeout=120,
    )
    return completed, time.perf_counter() - started


def wait_for(file: Path, seconds: float = 10.0) -> bool:
    deadline = time.perf_counter() + seconds
    while time.perf_counter() < deadline:
        if file.exists():
            return True
        time.sleep(0.1)
    return False


@WINDOWS_ONLY
def test_the_script_waits_for_the_app_then_installs_and_comes_back(stage):
    running = subprocess.Popen([str(stage["decoy"]), "-n", "5", "127.0.0.1"], stdout=subprocess.DEVNULL)
    try:
        completed, elapsed = run_script(stage)
    finally:
        running.wait(timeout=30)

    assert completed.returncode == 0, completed.stdout
    # It did not start the setup over a live copy: five pings are about four seconds.
    assert elapsed >= 3.5, f"the script did not wait for the app ({elapsed:.1f}s)"
    assert (stage["dir"] / "installed.txt").exists(), "the setup never ran"
    assert "exit=0" in Path(stage["result"]).read_text(encoding="ascii")
    assert wait_for(stage["dir"] / "relaunched.txt"), "the app was not started again"


@WINDOWS_ONLY
def test_a_missing_installer_is_recorded_and_the_window_still_comes_back(stage):
    stage["installer"].unlink()

    completed, _ = run_script(stage)

    assert completed.returncode == 1
    assert "exit=missing" in Path(stage["result"]).read_text(encoding="ascii")
    assert wait_for(stage["dir"] / "relaunched.txt"), "a failed update must not leave the user without a window"


@WINDOWS_ONLY
def test_a_failing_installer_keeps_its_exit_code(stage):
    stage["installer"].write_text("@echo off\r\nexit /b 5\r\n", encoding="ascii")

    completed, _ = run_script(stage)

    assert completed.returncode == 5
    assert "exit=5" in Path(stage["result"]).read_text(encoding="ascii")
    assert update.setup_exit_code(stage["log"]) == 5
    assert wait_for(stage["dir"] / "relaunched.txt")


@WINDOWS_ONLY
def test_the_retry_runs_a_visible_setup(stage):
    """The retry is the same handover with `/SILENT`: the user has to be able to see the
    dialog the setup shows when it gives up."""

    completed, _ = run_script(stage, visible=True)

    assert completed.returncode == 0
    assert "exit=0" in Path(stage["result"]).read_text(encoding="ascii")
