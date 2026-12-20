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

# `/FORCECLOSEAPPLICATIONS` is the one that matters. A silent setup that meets a file it
# cannot replace does not ask, and does not retry: it gives up, without a window, and the
# update is over before it started. The files it cannot replace here are ours - a second
# copy of the app, or a Source2Viewer left behind by a patch - so the setup is told to
# close them itself. `/DIR` points the install at the copy that is running, instead of at
# whatever the registry happens to remember.
INSTALLER_SWITCHES = (
    "/VERYSILENT",
    "/SUPPRESSMSGBOXES",
    "/NORESTART",
    "/CLOSEAPPLICATIONS",
    "/FORCECLOSEAPPLICATIONS",
)


def _switches(visible: bool) -> tuple[str, ...]:
    """`/SILENT` keeps the progress window and lets errors show: that is the retry, where
    the dialog the user needs is precisely the one the setup shows when it gives up."""
    if visible:
        return ("/SILENT", "/NORESTART", "/CLOSEAPPLICATIONS", "/FORCECLOSEAPPLICATIONS")
    return INSTALLER_SWITCHES


# How long the setup is held back while the app closes. Two seconds per try.
WAIT_SECONDS = 30
# How long it waits after the last `Minify.exe` is gone, for the files to be released.
SETTLE_SECONDS = 3

_ENV_INSTALLER = "MINIFY_UPDATE_INSTALLER"
_ENV_DIR = "MINIFY_UPDATE_DIR"
_ENV_APP = "MINIFY_UPDATE_APP"
_ENV_LOG = "MINIFY_UPDATE_LOG"
_ENV_RESULT = "MINIFY_UPDATE_RESULT"
# Where the wait loop puts `tasklist` output: a file, because a pipe here can deadlock.
_PROBE = "%TEMP%\\minify-update-probe.txt"


def restart_script(
    wait_seconds: int = WAIT_SECONDS,
    settle_seconds: int = SETTLE_SECONDS,
    visible: bool = False,
) -> str:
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
        # Through a file, not through a pipe. `tasklist | find` is the obvious spelling and
        # it hangs forever when this script runs without a console - which is exactly how
        # the app starts it - so the first line of the update became its last: no setup, no
        # exit code, no window. Two commands and a file in %TEMP% cost nothing and cannot
        # deadlock.
        f'>"{_PROBE}" tasklist /FI "IMAGENAME eq Minify.exe" 2>nul',
        f'find /I "Minify.exe" "{_PROBE}" >nul',
        "if errorlevel 1 goto settle",
        f"if %tries% GEQ {tries} goto settle",
        # `timeout` refuses to run when stdin is redirected, which it is here.
        "ping -n 2 127.0.0.1 >nul",
        "goto wait",
        # The process is gone, but the files it had open are not released at the same
        # instant, and the setup has to be able to replace them the moment it looks.
        ":settle",
        f"ping -n {max(1, settle_seconds) + 1} 127.0.0.1 >nul",
        ":install",
        f'if not exist "%{_ENV_INSTALLER}%" goto noinstaller',
        # `call`, so that a setup that is not an executable - a wrapper a packager made,
        # or the batch file the tests use in its place - comes back here instead of
        # taking the rest of this script with it when it ends.
        f'call "%{_ENV_INSTALLER}%" ' + " ".join(_switches(visible)) + f' /DIR="%{_ENV_DIR}%" /LOG="%{_ENV_LOG}%"',
        "set result=%ERRORLEVEL%",
        # The redirect comes first, and this is not a style choice: `echo exit=%result%>file`
        # ends the text with a digit, cmd reads `0>`/`5>` as a redirect of *handle* 0 or 5,
        # and the file is created empty while the exit code goes to a console nobody sees.
        # That is why the recorded code was never there to read.
        f'>"%{_ENV_RESULT}%" echo exit=%result%',
        "goto relaunch",
        ":noinstaller",
        # Deleting the download between the two is what a temp cleaner does, and then
        # there is nothing to install - a fact worth recording rather than a silent exit.
        f'>"%{_ENV_RESULT}%" echo exit=missing',
        "set result=1",
        ":relaunch",
        # The setup is told not to start the app in silent mode, so this is the only
        # place the window comes back - whether the install worked or not.
        f'if exist "%{_ENV_APP}%" start "" "%{_ENV_APP}%"',
        "exit /b %result%",
    ]
    return "\r\n".join(lines) + "\r\n"


def launch_restart(
    installer: str,
    app_exe: str,
    logs_dir: str,
    temp_dir: str | None = None,
    install_dir: str | None = None,
    visible: bool = False,
) -> str:
    """Writes the script and starts it detached. Returns the log the setup will write."""
    stamp = time.strftime("%Y%m%d_%H%M%S")
    log_file = os.path.join(logs_dir, f"update_{stamp}.log")
    result_file = os.path.join(logs_dir, f"update_{stamp}.result")
    os.makedirs(logs_dir, exist_ok=True)

    script_path = os.path.join(temp_dir or os.path.dirname(installer), "minify-update.cmd")
    with open(script_path, "w", encoding="ascii", newline="") as handle:
        handle.write(restart_script(visible=visible))

    environment = dict(os.environ)
    environment[_ENV_INSTALLER] = installer
    environment[_ENV_APP] = app_exe
    environment[_ENV_LOG] = log_file
    environment[_ENV_RESULT] = result_file
    environment[_ENV_DIR] = install_dir or os.path.dirname(app_exe)

    command = [os.environ.get("COMSPEC", "cmd.exe"), "/d", "/c", script_path]
    # Valid handles on NUL, not the ones this process happens to own: a detached `cmd`
    # with a console it does not have and handles borrowed from a parent that is about to
    # exit is a process that can fail before its first line, and there is nobody to see it.
    devnull = subprocess.DEVNULL
    # A hidden console rather than none at all. `DETACHED_PROCESS` gives the script no
    # console, and console utilities started from such a process - a pipe, `find`, `ping` -
    # are where this script stopped without a word. `CREATE_NO_WINDOW` gives it a console
    # nobody can see, which is what a batch file expects to have.
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    subprocess.Popen(
        command,
        env=environment,
        close_fds=True,
        stdin=devnull,
        stdout=devnull,
        stderr=devnull,
        creationflags=flags,
    )
    return log_file


def update_marker(url: str, log_file: str, installer: str = "") -> dict | None:
    """What the next start needs to tell whether this attempt worked.

    The version comes from the asset name, which is the only place the updater knows it;
    a URL it cannot read simply leaves no marker rather than a wrong one. The installer is
    kept too: when the silent attempt fails, that file is the one thing that can still do
    the job, with a window this time.
    """
    name = url.split("?")[0].rstrip("/").split("/")[-1]
    match = re.search(r"[vV]?(\d+\.\d+\.\d+(?:-[0-9A-Za-z.]+)?)\.exe$", name)
    if not match:
        return None
    marker = {"version": match.group(1), "log": log_file}
    if installer:
        marker["installer"] = installer
    return marker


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


def setup_exit_code(log_file: str) -> int | str | None:
    """What the batch file recorded for the setup: an exit code, "missing", or nothing."""
    if not log_file.lower().endswith(".log"):
        return None
    result_file = log_file[: -len(".log")] + ".result"
    try:
        with open(result_file, encoding="ascii", errors="replace") as handle:
            text = handle.read()
    except OSError:
        return None
    if "exit=missing" in text:
        return "missing"
    match = re.search(r"exit=(-?\d+)", text)
    return int(match.group(1)) if match else None


def log_tail(log_file: str, lines: int = 12) -> list[str]:
    """The end of the setup's own log, which is where it says what went wrong.

    Inno writes the reason right before it stops - "Unable to close applications",
    "Cannot create the file", "Access is denied" - and it is the only place that knows.
    """
    try:
        with open(log_file, encoding="utf-8", errors="replace") as handle:
            text = handle.read()
    except OSError:
        return []
    tail = [line.rstrip() for line in text.splitlines() if line.strip()]
    return tail[-lines:]


def update_failure(states: dict, current: str, logs_dir: str) -> dict | None:
    """Everything the window needs to say about an update that did not take.

    The marker is written before the app closes and cleared once the new version runs, so
    finding it here means the setup did not get there - and the log next to it says why.
    """
    marker = states.get("pending_update") if isinstance(states, dict) else None
    if not isinstance(marker, dict) or update_arrived(marker, current):
        return None

    target = str(marker.get("version") or "")
    if not target:
        return None

    log_name = os.path.basename(str(marker.get("log") or ""))
    log_file = os.path.join(logs_dir, log_name) if log_name else ""
    code = setup_exit_code(log_file) if log_file else None
    installer = str(marker.get("installer") or "")

    if code is None:
        summary = f"The setup never ran: nothing recorded its exit code."
    elif code == "missing":
        summary = "The downloaded setup was gone by the time it was needed."
    elif code == 0:
        summary = f"The setup reported success, but Minify is still {current}."
    else:
        summary = f"The setup stopped with exit code {code}."

    heading = f"The update to {target} did not install."
    return {
        "version": target,
        "current": current,
        "summary": f"{heading} {summary}",
        "exit_code": code,
        "log": log_name,
        "tail": log_tail(log_file) if log_file else [],
        "installer": installer,
        "can_retry": bool(installer) and os.path.exists(installer),
    }


def pending_update_failure(states: dict, current: str, logs_dir: str) -> str | None:
    """The one-line version of `update_failure`, for the terminal."""
    report = update_failure(states, current, logs_dir)
    if report is None:
        return None
    where = f" See logs/{report['log']}." if report["log"] else ""
    return f"{report['summary']}{where} The setup can also be run by hand from the releases page."


def current_app_executable() -> str:
    """The file to start again: the frozen exe, or this interpreter in a source checkout."""
    return os.path.abspath(sys.executable)
