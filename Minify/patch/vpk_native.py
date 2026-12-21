"""Optional Rust helper for VPK work.

The helper is built from `rust/minify-vpk`. When its binary is installed it takes over
the heavy parts and every caller keeps the pure Python code as a fallback: a missing,
older or broken binary must never stop a patch, it just makes it slower.
"""

import atexit
import os
import queue
import subprocess
import threading
import time

from core import base, fs, log, timing, utils

HELPER_NAME = "minify-vpk.exe" if os.name == "nt" else "minify-vpk"
HELPER_TIMEOUT = 1800
EXTRACT_TIMING = "rust helper"
PACK_TIMING = "rust helper"
EXTRACT_PARENT = "vpk extract"
PACK_PARENT = "vpk pack"
# A job the helper has not answered within this is treated as lost, and the rest of the run
# goes back to a process per job, which is what it did before there was a daemon.
ANSWER_TIMEOUT = 1800


def binary_path():
    """Path of the helper binary, or None when it is not installed."""
    override = os.environ.get("MINIFY_VPK_BIN")
    if override:
        return override if os.path.isfile(override) else None
    packaged = os.path.join(base.bin_dir, HELPER_NAME)
    return packaged if os.path.isfile(packaged) else None


def _run(*args):
    binary = binary_path()
    if binary is None:
        return None
    try:
        result = subprocess.run(
            [binary, *args],
            capture_output=True,
            text=True,
            check=False,
            timeout=HELPER_TIMEOUT,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.SubprocessError) as error:
        log.write_warning(f"minify-vpk could not run ({error}), using the Python VPK code instead")
        return None
    if result.returncode != 0:
        reason = (result.stderr or "").strip() or f"exit code {result.returncode}"
        log.write_warning(f"minify-vpk refused the job ({reason}), using the Python VPK code instead")
        return None
    return result


class _Daemon:
    """A helper process kept alive between the jobs of one run.

    Starting the binary was most of what a small unpack cost on Windows, and a patch hands
    the helper a dozen jobs: one per archive it unpacks. One process answers all of them. A
    request is one line whose arguments are joined by tabs (a tab cannot be part of a path),
    and an answer is `ok` or `err<TAB>message`.

    The helper ends its loop when its standard input closes, which happens by itself if this
    process exits - a crash included - so a daemon never outlives the run that started it and
    never holds the binary a Minify update wants to replace.
    """

    def __init__(self, binary):
        self.binary = binary
        self.process = None
        self.answers = queue.Queue()
        self.broken = False
        self.error = ""

    def start(self) -> bool:
        command = server_command(self.binary)
        answers = queue.Queue()
        try:
            process = subprocess.Popen(
                command,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except (OSError, subprocess.SubprocessError):
            self.broken = True
            return False
        self.process = process
        self.answers = answers
        threading.Thread(target=self._collect, args=(process, answers), daemon=True).start()
        return True

    def _collect(self, process, answers):
        """Moves answers from the helper into a queue, one line each, until it stops."""
        try:
            for line in process.stdout:
                answers.put(line)
        except (OSError, ValueError):
            pass
        answers.put(None)

    def ask(self, args):
        """True: done. False: the helper refused the job. None: this daemon is no use.

        A refusal is the helper's own verdict - an entry that is not in the archive, a pak it
        cannot read - and the caller falls back to the Python code exactly as it did when
        every job was a process.
        """
        if self.broken or self.binary is None:
            return None
        if self.process is None and not self.start():
            return None
        if self.process.poll() is not None:
            self.broken = True
            return None
        answers = self.answers
        try:
            self.process.stdin.write("\t".join(str(arg) for arg in args) + "\n")
            self.process.stdin.flush()
        except (OSError, ValueError):
            self.stop()
            return None
        try:
            answer = answers.get(timeout=ANSWER_TIMEOUT)
        except queue.Empty:
            self.error = "the helper did not answer"
            self.stop()
            return None
        if answer is None:
            self.stop()
            return None
        answer = answer.rstrip("\r\n")
        if answer == "ok":
            return True
        if answer.startswith("err\t"):
            self.error = answer[len("err\t") :]
            return False
        self.stop()
        return None

    def stop(self):
        """Ends the process this daemon owns, if it is still running."""
        self.broken = True
        process, self.process = self.process, None
        if process is None:
            return
        try:
            if process.poll() is None:
                process.kill()
        except OSError:
            pass
        try:
            process.wait(timeout=5)
        except (OSError, subprocess.SubprocessError):
            pass


_daemon: _Daemon | None = None
_daemon_lock = threading.Lock()


def server_command(binary):
    """How a helper is started to serve jobs over its standard input."""
    return [binary, "--server"]


def daemon():
    """The daemon for the binary in use, started on the first job it is asked for."""
    global _daemon
    binary = binary_path()
    if binary is None:
        return None
    with _daemon_lock:
        if _daemon is None or _daemon.binary != binary:
            if _daemon is not None:
                _daemon.stop()
            _daemon = _Daemon(binary)
        return _daemon


def close_daemon():
    """Ends the helper process this run kept for its VPK jobs."""
    global _daemon
    with _daemon_lock:
        if _daemon is not None:
            _daemon.stop()
            _daemon = None


atexit.register(close_daemon)


def _job(args, timing_parent, timing_key):
    """Runs one job, through the daemon when it answers. False means "do it in Python"."""
    started = time.perf_counter()
    running = daemon()
    if running is not None:
        outcome = running.ask(args)
        if outcome is True:
            timing.record(timing_key, time.perf_counter() - started, parent=timing_parent)
            return True
        if outcome is False:
            reason = running.error.strip() or "no reason given"
            log.write_warning(f"minify-vpk refused the job ({reason}), using the Python VPK code instead")
            return False
    if _run(*args) is None:
        return False
    timing.record(timing_key, time.perf_counter() - started, parent=timing_parent)
    return True


def extract(pak_path, target_dir, paths, force=False, timing_parent=EXTRACT_PARENT):
    """Extract the listed entries with the helper. False means "do it in Python".

    Without `paths` the whole archive is unpacked, which is what a dump asks for. Existing
    files are skipped unless `force` is set.
    """
    if not pak_path:
        return False
    args = ["extract", str(pak_path), str(target_dir)]
    for path in paths or ():
        args += ["--only", str(path)]
    if force:
        args.append("--force")
    return _job(args, timing_parent, EXTRACT_TIMING)


def blank_list_path():
    """Where this run hands the helper the entries it has to build itself."""
    return os.path.join(base.cache_dir, "blank-list.txt")


def write_blank_list(blanks) -> str:
    """Writes `pak path<TAB>blank file` lines and returns the path of the list.

    The helper takes a blank entry from the file it names, so tens of thousands of tiny
    files never have to exist on disk at all.
    """
    path = blank_list_path()
    fs.create_dirs(os.path.dirname(path))
    with utils.open_utf8(path, "w") as file:
        # One write: a patch hides tens of thousands of files, and handing each line over on
        # its own costs more than the text it writes.
        file.write("\n".join(f"{pak_path}\t{template}" for pak_path, template in blanks.items()))
    return path


def pack(source_dir, output_vpk_dir_path, chunk_size, blanks=None):
    """Build the archive family with the helper. False means "do it in Python"."""
    args = ["create", str(source_dir), str(output_vpk_dir_path), "--force"]
    if chunk_size is not None:
        args += ["--chunk-size", str(chunk_size)]
    if blanks:
        try:
            args += ["--blank-list", write_blank_list(blanks)]
        except OSError as error:
            # The Python packer below builds the same entries and needs no list.
            log.write_warning(f"minify-vpk could not be handed the blank entries ({error}), using the Python VPK code")
            return False
    return _job(args, PACK_PARENT, PACK_TIMING)


def list_paths(pak_path):
    """Every entry name of an archive, or None to let the Python parser do it.

    The helper reads an index far faster than `vpk` does: the game's hundred thousand
    entries take about a second in Python and a fraction of that here, which is what a
    rebuilt file list costs.
    """
    if not pak_path:
        return None
    binary = binary_path()
    if binary is None:
        return None
    try:
        result = subprocess.run(
            [binary, "list", str(pak_path)],
            capture_output=True,
            check=False,
            timeout=HELPER_TIMEOUT,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.SubprocessError) as error:
        log.write_warning(f"minify-vpk could not list an archive ({error}), using the Python VPK code instead")
        return None
    if result.returncode != 0:
        reason = (result.stderr or b"").decode("utf-8", "replace").strip() or f"exit code {result.returncode}"
        log.write_warning(f"minify-vpk refused to list an archive ({reason}), using the Python VPK code instead")
        return None

    paths = []
    for line in result.stdout.decode("utf-8", "replace").splitlines():
        # Each line is `path size crc32`, and a path may contain spaces.
        name = line.rsplit(" ", 2)[0].strip()
        if name:
            paths.append(name)
    return paths or None
