"""Cooperative cancellation for the patch run.

Patching is a straight line of expensive steps: extract, decompile, resourcecompile,
pack. There is no safe way to stop in the middle of one of them, so cancellation is
cooperative: the interface raises a flag, the patcher checks it between steps and
kills the subprocess it is waiting on. Everything written to the build folders is
thrown away, and the game keeps the files it had.
"""

import subprocess
import threading
from dataclasses import dataclass


class PatchCancelled(Exception):
    """The user asked to stop; whoever raised it owns the cleanup."""


_cancelled = threading.Event()


def reset() -> None:
    """Start a fresh run. A stale flag would stop the next patch before it begins."""
    _cancelled.clear()


def request() -> None:
    _cancelled.set()


def is_requested() -> bool:
    return _cancelled.is_set()


def checkpoint() -> None:
    """Called between steps: raise as soon as the flag is up."""
    if _cancelled.is_set():
        raise PatchCancelled()


@dataclass
class _Result:
    returncode: int
    stdout: bytes


def run(command: list, **kwargs) -> _Result:
    """``subprocess.run`` that dies with the run instead of finishing the step.

    ``communicate`` with a short timeout keeps the pipes drained, so a chatty
    compiler cannot fill its buffer and deadlock while we poll.
    """
    process = subprocess.Popen(command, **kwargs)
    while True:
        try:
            stdout, _ = process.communicate(timeout=0.25)
            return _Result(process.returncode, stdout or b"")
        except subprocess.TimeoutExpired:
            if _cancelled.is_set():
                process.kill()
                process.communicate()
                raise PatchCancelled() from None
