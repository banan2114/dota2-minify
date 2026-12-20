"""The handover itself: wait for the app, install, come back.

Every build so far compiled the installer and tested the strings it is built from, and the
one part nobody ran was the thing that actually does the update - a batch file waiting for
a process to die, starting the setup, recording what it said and putting the window back.
That is where "cmd starts and nothing happens" lives, so it runs for real here: on Windows
in CI, with an installer that is a stand-in and an app that is a real process named
Minify.exe.

It goes in through `launch_restart`, the function the app itself calls, and it watches the
files that come out. Nothing here shares a pipe with the batch file or with the processes
it starts: a test that holds a handle to a detached console is a step that never finishes.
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

DETACHED = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)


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
    decoy = tmp_path / "Minify.exe"
    shutil.copyfile(Path(os.environ["SystemRoot"]) / "System32" / "ping.exe", decoy)

    return {"installer": installer, "app": app, "decoy": decoy, "dir": tmp_path, "logs": tmp_path / "logs"}


def detached(*command):
    return subprocess.Popen(
        [str(part) for part in command],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=DETACHED,
    )


def hand_over(stage, visible=False):
    """What the app does before it closes: write the script, start it, forget about it."""
    return update.launch_restart(
        installer=str(stage["installer"]),
        app_exe=str(stage["app"]),
        logs_dir=str(stage["logs"]),
        temp_dir=str(stage["dir"]),
        install_dir=str(stage["dir"]),
        visible=visible,
    )


def wait_for(path: Path, seconds: float = 30.0) -> bool:
    deadline = time.perf_counter() + seconds
    while time.perf_counter() < deadline:
        if path.exists():
            return True
        time.sleep(0.1)
    return False


def result_of(log_file: str) -> Path:
    return Path(log_file).with_suffix(".result")


def state(stage) -> str:
    """Everything a failing detached run should say about itself."""
    logs = stage["logs"]
    script = logs.parent / "minify-update.cmd"
    return " | ".join(
        [
            f"script_exists={script.exists()} size={script.stat().st_size if script.exists() else 0}",
            f"logs={sorted(os.listdir(logs)) if logs.exists() else 'NO LOGS DIR'}",
            f"dir={sorted(os.listdir(stage['dir']))}",
        ]
    )


@WINDOWS_ONLY
def test_the_setup_does_not_start_while_the_app_is_still_running(stage):
    """The bug this replaces: the setup was started over a live copy of the app."""
    running = detached(stage["decoy"], "-n", "6", "127.0.0.1")
    try:
        log_file = hand_over(stage)
        # Two seconds in, the app is still up, so the setup must not have looked yet.
        time.sleep(2.0)
        assert running.poll() is None, "the decoy was supposed to still be running"
        assert not (stage["dir"] / "installed.txt").exists(), "the setup ran over a live copy of the app"

        assert wait_for(result_of(log_file)), f"the setup never recorded anything: {state(stage)}"
    finally:
        running.wait(timeout=60)

    assert "exit=0" in result_of(log_file).read_text(encoding="ascii")
    assert (stage["dir"] / "installed.txt").exists(), "the setup never ran"
    assert wait_for(stage["dir"] / "relaunched.txt"), "the app was not started again"


@WINDOWS_ONLY
def test_a_missing_installer_is_recorded_and_the_window_still_comes_back(stage):
    stage["installer"].unlink()

    log_file = hand_over(stage)

    assert wait_for(result_of(log_file)), f"nothing was recorded for a setup that could not run: {state(stage)}"
    assert update.setup_exit_code(log_file) == "missing"
    assert wait_for(stage["dir"] / "relaunched.txt"), "a failed update must not leave the user without a window"


@WINDOWS_ONLY
def test_a_failing_setup_keeps_its_exit_code(stage):
    stage["installer"].write_text("@echo off\r\nexit /b 5\r\n", encoding="ascii")

    log_file = hand_over(stage)

    assert wait_for(result_of(log_file))
    assert update.setup_exit_code(log_file) == 5, state(stage)
    # And that number is what the window shows afterwards.
    failure = update.update_failure(
        {"pending_update": {"version": "9.9.9", "log": log_file}}, "3.3.0", str(stage["logs"])
    )
    assert failure and failure["exit_code"] == 5, failure
    assert "9.9.9" in failure["summary"]
    assert wait_for(stage["dir"] / "relaunched.txt")


@WINDOWS_ONLY
def test_the_retry_runs_a_visible_setup(stage):
    """The retry is the same handover with `/SILENT`: the user has to be able to see the
    dialog the setup shows when it gives up."""

    log_file = hand_over(stage, visible=True)

    assert wait_for(result_of(log_file))
    assert update.setup_exit_code(log_file) == 0, state(stage)


@WINDOWS_ONLY
def test_run_in_front_of_the_test_the_script_installs_and_records(stage):
    """The same script without the detaching, so a failure here is the script and not the
    hand-off. Also the only place the script's own return value is visible."""

    run_directly(stage, expected=0)

    assert (stage["dir"] / "installed.txt").exists()
    assert wait_for(stage["dir"] / "relaunched.txt")


@WINDOWS_ONLY
def test_the_script_hands_back_the_setup_exit_code(stage):
    stage["installer"].write_text("@echo off\r\nexit /b 5\r\n", encoding="ascii")

    run_directly(stage, expected=5)


def run_directly(stage, expected=0):
    """Runs the script in front of the test with no pipes of its own: `cmd` waiting on a
    pipe that a detached console still holds is a step that never ends."""
    script = stage["dir"] / "direct.cmd"
    script.write_text(update.restart_script(wait_seconds=4, settle_seconds=1), encoding="ascii", newline="")
    stage["logs"].mkdir(exist_ok=True)
    log_file = str(stage["logs"] / "update_direct.log")
    environment = dict(os.environ)
    environment.update(
        MINIFY_UPDATE_INSTALLER=str(stage["installer"]),
        MINIFY_UPDATE_APP=str(stage["app"]),
        MINIFY_UPDATE_LOG=log_file,
        MINIFY_UPDATE_RESULT=log_file[:-4] + ".result",
        MINIFY_UPDATE_DIR=str(stage["dir"]),
    )
    errors = stage["dir"] / "stderr.txt"
    with open(errors, "w", encoding="utf-8") as sink:
        completed = subprocess.run(
            [os.environ.get("COMSPEC", "cmd.exe"), "/d", "/c", str(script)],
            env=environment,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=sink,
            timeout=120,
        )
    result = Path(log_file[:-4] + ".result")
    state = " | ".join(
        [
            f"returncode={completed.returncode} (expected {expected})",
            f"stderr={errors.read_text(encoding='utf-8', errors='replace')!r}",
            f"result={result.read_text(encoding='ascii', errors='replace') if result.exists() else 'MISSING'}",
            f"logs={sorted(os.listdir(stage['logs']))}",
            f"dir={sorted(os.listdir(stage['dir']))}",
        ]
    )
    assert completed.returncode == expected, state
    assert result.exists(), state
    assert update.setup_exit_code(log_file) == expected, state
    return log_file


@WINDOWS_ONLY
def test_experiment_spawn(stage):
    """Temporary: did the detached cmd run, and with what exit code."""
    notes = []
    for name, flags in {
        "detached_group": getattr(subprocess, "DETACHED_PROCESS", 0)
        | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
        "no_window": getattr(subprocess, "CREATE_NO_WINDOW", 0),
        "plain": 0,
    }.items():
        marker = stage["dir"] / f"{name}.txt"
        script = stage["dir"] / f"{name}.cmd"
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
            notes.append(f"{name}=ran code={code} marker={'YES' if marker.exists() else 'NO'}")
        except OSError as error:
            notes.append(f"{name}=raised {error}")
        except subprocess.TimeoutExpired:
            notes.append(f"{name}=hung")
            process.kill()
    assert "marker=NO" not in " ".join(notes), " | ".join(notes)
