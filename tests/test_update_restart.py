"""The handover from the running app to the installer that replaces it.

The old way - start the setup, wait a second and a half, exit - left the outcome to a
race the app could not see: the setup was free to find a Minify it could not replace,
say nothing because its message boxes are suppressed, and disappear. Half of these tests
are about the order of that handover; the other half about the app finding out next time
that it did not happen.
"""

import os
from pathlib import Path
import re
import subprocess

import pytest

from core import base, update
from ui import Api
from ui import app as ui_app


def test_the_setup_waits_for_the_app_to_be_gone():
    script = update.restart_script()

    wait = script.index(":wait")
    install = script.index(":install")
    assert wait < install
    # The wait cannot be about the installer itself: it has to look at the app.
    assert script[wait:install].count("Minify.exe") >= 1
    assert "GEQ" in script[wait:install], "the wait needs an end, or a second copy hangs it forever"


def test_the_setup_runs_silently():
    script = update.restart_script()

    for switch in ("/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CLOSEAPPLICATIONS"):
        assert switch in script


def test_the_script_carries_no_paths_of_its_own():
    """A `.cmd` file is read with the console code page, so a Cyrillic user name written
    into it turns into mojibake and the update silently targets the wrong path."""

    script = update.restart_script()

    script.encode("ascii")
    for name in ("MINIFY_UPDATE_INSTALLER", "MINIFY_UPDATE_APP", "MINIFY_UPDATE_LOG", "MINIFY_UPDATE_RESULT"):
        assert f"%{name}%" in script
    assert "C:\\" not in script


def test_the_window_always_comes_back():
    """Whether the setup worked or not: an update that leaves no window is a worse
    outcome than an update that did nothing."""

    script = update.restart_script()
    install = script[script.index(":install") :]

    assert 'start "" "%MINIFY_UPDATE_APP%"' in install
    # Unconditional: no branch, no "only if it failed" test around it.
    lines = install.splitlines()
    relaunch = next(index for index, line in enumerate(lines) if 'start "" "%MINIFY_UPDATE_APP%"' in line)
    assert not lines[relaunch - 1].startswith("if ")


def test_the_app_is_started_after_the_setup_finished():
    install = update.restart_script()[len(":install") :]

    assert install.index("MINIFY_UPDATE_INSTALLER") < install.index("MINIFY_UPDATE_APP")


def test_the_setup_is_called_so_the_script_gets_control_back():
    """`cmd` running a batch file from a batch file does not return: the rest of the script
    goes with it. The setup is an executable today, but the step that records its exit code
    and puts the window back is worth being certain about rather than dependent on the
    extension of a download."""

    script = update.restart_script()
    install = script[script.index(":install") :]

    assert 'call "%MINIFY_UPDATE_INSTALLER%"' in install


def test_the_setup_exit_code_is_recorded():
    script = update.restart_script()

    assert "MINIFY_UPDATE_RESULT" in script


def test_the_wait_loop_uses_a_file_and_not_a_pipe():
    """`tasklist | find` is the obvious spelling and it hangs forever when the script runs
    without a console, which is how the app starts it: the update stopped on its first
    line, every time, and no window ever came back. A pipe in this script is a hang."""

    script = update.restart_script()

    assert "|" not in script
    assert "tasklist" in script and "find " in script


def test_the_script_is_started_with_a_hidden_console():
    """`DETACHED_PROCESS` is the flag that looks right for a fire-and-forget script and is
    the one that leaves console utilities with nothing to write to."""

    source = Path(update.__file__).read_text(encoding="utf-8")

    assert 'getattr(subprocess, "CREATE_NO_WINDOW", 0)' in source
    assert 'getattr(subprocess, "DETACHED_PROCESS", 0)' not in source


def test_the_exit_code_is_not_redirected_into_a_handle():
    """`echo exit=%result%>file` puts a digit right before `>`: cmd reads `0>` or `5>` as a
    redirect of handle 0 or 5, creates the file empty, and sends the text to the console.
    The recorded exit code was never written - which is why every failure looked like a
    setup that never ran."""

    script = update.restart_script()

    assert '>"%MINIFY_UPDATE_RESULT%" echo exit=%result%' in script
    assert not re.search(r"%result%>", script)
    assert not re.search(r"exit=[^\s]*>", script)


def test_the_script_uses_crlf():
    """`cmd.exe` tolerates bare newlines in most places, but not everywhere."""

    script = update.restart_script()

    assert "\r\n" in script
    assert script.replace("\r\n", "").count("\n") == 0


def test_launching_writes_the_script_and_hands_over_the_paths(tmp_path, monkeypatch):
    calls = {}
    monkeypatch.setattr(subprocess, "Popen", lambda cmd, **kwargs: calls.update(command=cmd, kwargs=kwargs))
    installer = tmp_path / "Minify-Setup-v3.3.0.exe"
    installer.write_bytes(b"setup")
    logs = tmp_path / "logs"

    log_file = update.launch_restart(str(installer), str(tmp_path / "Minify.exe"), str(logs))

    script_path = tmp_path / "minify-update.cmd"
    # Read without newline translation: the CRLF endings are part of what gets checked.
    with open(script_path, encoding="ascii", newline="") as handle:
        assert handle.read() == update.restart_script()
    assert log_file.startswith(str(logs)) and log_file.endswith(".log")

    environment = calls["kwargs"]["env"]
    assert environment["MINIFY_UPDATE_INSTALLER"] == str(installer)
    assert environment["MINIFY_UPDATE_APP"] == str(tmp_path / "Minify.exe")
    assert environment["MINIFY_UPDATE_LOG"] == log_file
    assert environment["MINIFY_UPDATE_RESULT"] == log_file[: -len(".log")] + ".result"

    assert calls["command"][-1] == str(script_path)
    assert calls["command"][1:3] == ["/d", "/c"], "a batch file needs cmd, and /d keeps AutoRun out of it"


@pytest.mark.parametrize(
    "url, expected",
    [
        ("https://github.com/o/r/releases/download/v3.2.0/Minify-Setup-v3.2.0.exe", "3.2.0"),
        ("https://github.com/o/r/releases/download/v3.3.0-rc.1/Minify-Setup-v3.3.0-rc.1.exe", "3.3.0-rc.1"),
        ("https://github.com/o/r/releases/download/v3.2.0/Minify-Setup.exe", None),
        ("https://github.com/o/r/releases/latest", None),
    ],
)
def test_the_marker_reads_the_version_out_of_the_asset(url, expected):
    marker = update.update_marker(url, "logs/update_1.log")

    assert (marker["version"] if marker else None) == expected


def test_versions_compare_by_their_numbers():
    assert update.version_tuple("3.2.0")[0] > update.version_tuple("3.1.9")[0]
    assert update.version_tuple("3.2.0")[0] >= update.version_tuple("3.2.0")[0]
    assert update.version_tuple("3.2.0-rc.1")[0] == update.version_tuple("3.2.0")[0]
    assert update.version_tuple("3.2.0-rc.1") < update.version_tuple("3.2.0")


def test_a_marker_for_the_running_version_is_an_old_update():
    assert update.update_arrived({"version": "3.1.0"}, "3.2.0")
    assert not update.update_arrived({"version": "3.2.0"}, "3.1.0")
    assert not update.update_arrived({}, "3.1.0")


def test_nothing_is_reported_when_there_was_no_update(tmp_path):
    assert update.pending_update_failure({}, "3.2.0", str(tmp_path)) is None
    assert update.pending_update_failure({"pending_update": None}, "3.2.0", str(tmp_path)) is None


def test_nothing_is_reported_when_the_update_took(tmp_path):
    states = {"pending_update": {"version": "3.2.0", "log": str(tmp_path / "update_1.log")}}

    assert update.pending_update_failure(states, "3.2.0", str(tmp_path)) is None


def test_a_setup_that_failed_is_reported_with_its_exit_code(tmp_path):
    log = tmp_path / "update_20261220_101010.log"
    log.write_text("stuff", encoding="utf-8")
    (tmp_path / "update_20261220_101010.result").write_text("exit=5\r\n", encoding="ascii")
    states = {"pending_update": {"version": "3.2.0", "log": str(log)}}

    message = update.pending_update_failure(states, "3.1.0", str(tmp_path))

    assert "3.2.0" in message
    assert "exit" in message and "5" in message
    assert "update_20261220_101010" in message


def test_a_setup_that_never_ran_is_reported_too(tmp_path):
    states = {"pending_update": {"version": "3.2.0", "log": str(tmp_path / "update_1.log")}}

    message = update.pending_update_failure(states, "3.1.0", str(tmp_path))

    assert "did not install" in message
    assert "did not install" and "update_1.log" in message


def test_a_setup_that_claimed_success_is_still_noticed(tmp_path):
    log = tmp_path / "update_1.log"
    (tmp_path / "update_1.result").write_text("exit=0\r\n", encoding="ascii")
    states = {"pending_update": {"version": "3.2.0", "log": str(log)}}

    message = update.pending_update_failure(states, "3.1.0", str(tmp_path))

    assert "still 3.1.0" in message


def test_the_running_file_is_the_one_to_start_again():
    executable = update.current_app_executable()

    assert os.path.isabs(executable)


def test_the_start_after_a_failed_update_says_so(tmp_path, monkeypatch):
    states = {"pending_update": {"version": "99.0.0", "log": str(tmp_path / "update_1.log")}}
    monkeypatch.setattr(ui_app.utils, "read_states", lambda: dict(states))

    api = Api()

    texts = [entry["text"] for entry in api.patch_service.get_logs()]
    assert any("did not install" in text for text in texts), texts
    assert any(entry["type"] == "warning" for entry in api.patch_service.get_logs())


def test_a_failed_update_is_reported_once(tmp_path, monkeypatch):
    marker = {"version": "99.0.0", "log": str(tmp_path / "update_1.log")}
    written = {}
    monkeypatch.setattr(ui_app.utils, "read_states", lambda: {"pending_update": dict(marker)})
    monkeypatch.setattr(ui_app.utils, "write_states", lambda key, value: written.update({key: value}))

    Api()

    assert written["pending_update"]["reported"] is True

    monkeypatch.setattr(
        ui_app.utils, "read_states", lambda: {"pending_update": {"version": "99.0.0", "log": "x", "reported": True}}
    )
    api = Api()
    assert not any("did not install" in entry["text"] for entry in api.patch_service.get_logs())


def test_the_start_of_an_update_that_worked_clears_the_marker(monkeypatch):
    written = {}
    monkeypatch.setattr(ui_app.utils, "read_states", lambda: {"pending_update": {"version": base.VERSION, "log": "x"}})
    monkeypatch.setattr(ui_app.utils, "write_states", lambda key, value: written.update({key: value}))

    api = Api()

    assert written == {"pending_update": None}
    assert not any("did not install" in entry["text"] for entry in api.patch_service.get_logs())
