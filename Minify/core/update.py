"""Handing the running app over to the installer that replaces it.

The setup cannot replace files of a copy that is still open, and it cannot ask anyone
anything: the app starts it with `/VERYSILENT` and then disappears. Timing that handover
from inside the app is how a silent update ends up doing nothing at all - the setup is
started, finds something it does not like, gives up without a window because the message
boxes are suppressed, and nobody is left to notice.

So the app no longer starts the setup itself. It writes a small batch file that

* waits until no `Minify.exe` is running,
* runs the setup silently, with the log going to `logs/`,
* records the setup's exit code next to that log,
* and starts the app again - the new one on success, the old one when the setup failed,
  because ending up with no window at all is the worse of the two.

The batch file stays pure ASCII and reads every path from the environment. A user name in
Cyrillic lives in `%LOCALAPPDATA%` and in `%TEMP%`, and a `.cmd` file is read with the
console code page: writing those paths into the file is how an update breaks for exactly
the people who need it fixed.
"""

import os
import re
import subprocess
import sys
import time

# `/CLOSEAPPLICATIONS` stays: on a machine where a second copy is still open, the setup
# can shut it down instead of failing on a locked file.
INSTALLER_SWITCHES = ("/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CLOSEAPPLICATIONS")

# How long the setup is held back while the app closes. Two seconds per try.
WAIT_SECONDS = 30

_ENV_INSTALLER = "MINIFY_UPDATE_INSTALLER"
_ENV_APP = "MINIFY_UPDATE_APP"
_ENV_LOG = "MINIFY_UPDATE_LOG"
_ENV_RESULT = "MINIFY_UPDATE_RESULT"


def restart_script(wait_seconds: int = WAIT_SECONDS) -> str:
    """The batch file that waits, installs and relaunches.

    Kept apart from writing it so a test can read the thing that will actually run: this
    is the one piece of the update that cannot be exercised on anything but Windows.
    """
    tries = max(1, wait_seconds // 2)
    lines = [
        "@echo off",
        "setlocal",
        "set tries=0",
        ":wait",
        "set /a tries=tries+1",
        'tasklist /FI "IMAGENAME eq Minify.exe" 2>nul | find /I "Minify.exe" >nul',
        "if errorlevel 1 goto install",
        f"if %tries% GEQ {tries} goto install",
        # `timeout` refuses to run when stdin is redirected, which it is here.
        "ping -n 2 127.0.0.1 >nul",
        "goto wait",
        ":install",
        f'"%{_ENV_INSTALLER}%" ' + " ".join(INSTALLER_SWITCHES) + f' /LOG="%{_ENV_LOG}%"',
        "set result=%ERRORLEVEL%",
        f'echo exit=%result%>"%{_ENV_RESULT}%"',
        # The setup is told not to start the app in silent mode, so this is the only
        # place the window comes back - whether the install worked or not.
        f'if exist "%{_ENV_APP}%" start "" "%{_ENV_APP}%"',
        "exit /b %result%",
    ]
    return "\r\n".join(lines) + "\r\n"


def launch_restart(installer: str, app_exe: str, logs_dir: str, temp_dir: str | None = None) -> str:
    """Writes the script and starts it detached. Returns the log the setup will write."""
    stamp = time.strftime("%Y%m%d_%H%M%S")
    log_file = os.path.join(logs_dir, f"update_{stamp}.log")
    result_file = os.path.join(logs_dir, f"update_{stamp}.result")
    os.makedirs(logs_dir, exist_ok=True)

    script_path = os.path.join(temp_dir or os.path.dirname(installer), "minify-update.cmd")
    with open(script_path, "w", encoding="ascii", newline="") as handle:
        handle.write(restart_script())

    environment = dict(os.environ)
    environment[_ENV_INSTALLER] = installer
    environment[_ENV_APP] = app_exe
    environment[_ENV_LOG] = log_file
    environment[_ENV_RESULT] = result_file

    command = [os.environ.get("COMSPEC", "cmd.exe"), "/d", "/c", script_path]
    subprocess.Popen(
        command,
        env=environment,
        close_fds=True,
        creationflags=getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
    )
    return log_file


def update_marker(url: str, log_file: str) -> dict | None:
    """What the next start needs to tell whether this attempt worked.

    The version comes from the asset name, which is the only place the updater knows it;
    a URL it cannot read simply leaves no marker rather than a wrong one.
    """
    name = url.split("?")[0].rstrip("/").split("/")[-1]
    match = re.search(r"[vV]?(\d+\.\d+\.\d+(?:-[0-9A-Za-z.]+)?)\.exe$", name)
    if not match:
        return None
    return {"version": match.group(1), "log": log_file}


def version_tuple(version: str) -> tuple:
    """`3.2.1` and `3.2.1-rc.2` compare by their numbers; a suffix sorts before the release."""
    match = re.match(r"^\s*(\d+(?:\.\d+)*)(.*)$", version or "")
    if not match:
        return ((), 0)
    numbers = tuple(int(part) for part in match.group(1).split("."))
    return (numbers, 0 if match.group(2) else 1)


def update_arrived(marker: dict, current: str) -> bool:
    """Whether the version that was being installed is the one now running."""
    target = str(marker.get("version") or "")
    if not target:
        return False
    return version_tuple(current)[0] >= version_tuple(target)[0]


def setup_exit_code(log_file: str) -> int | None:
    """The exit code the batch file recorded for the setup, if it got that far."""
    if not log_file.lower().endswith(".log"):
        return None
    result_file = log_file[: -len(".log")] + ".result"
    try:
        with open(result_file, encoding="ascii", errors="replace") as handle:
            text = handle.read()
    except OSError:
        return None
    match = re.search(r"exit=(-?\d+)", text)
    return int(match.group(1)) if match else None


def pending_update_failure(states: dict, current: str, logs_dir: str) -> str | None:
    """A line for the start that follows an update which did not take place.

    The marker is written before the app closes and cleared by the caller once the new
    version runs, so seeing it here means the setup did not get there.
    """
    marker = states.get("pending_update") if isinstance(states, dict) else None
    if not isinstance(marker, dict) or update_arrived(marker, current):
        return None

    target = str(marker.get("version") or "")
    if not target:
        return None

    log_name = os.path.basename(str(marker.get("log") or ""))
    code = setup_exit_code(os.path.join(logs_dir, log_name)) if log_name else None
    if code is None:
        detail = f" The setup does not seem to have run at all ({log_name or 'no log'})."
    elif code == 0:
        detail = f" The setup reported success, but this is still version {current}."
    else:
        detail = f" The setup exited with code {code}."
    where = f" See logs/{log_name}." if log_name else ""
    return f"The update to {target} did not install.{detail}{where} The setup can also be run by hand from the releases page."


def current_app_executable() -> str:
    """The file to start again: the frozen exe, or this interpreter in a source checkout."""
    return os.path.abspath(sys.executable)
