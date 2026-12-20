"""Wall-clock timings of the patch pipeline.

The numbers decide what is worth moving off Python: the VPK layer, file copies or
the external resource compiler. Keep the hooks cheap and few.
"""

import functools
import os
import time

_totals: dict[str, float] = {}
_counts: dict[str, int] = {}
_started: float | None = None


def reset() -> None:
    """Starts a new measurement window."""
    global _started
    _totals.clear()
    _counts.clear()
    _started = time.perf_counter()


def record(name: str, seconds: float) -> None:
    _totals[name] = _totals.get(name, 0.0) + max(seconds, 0.0)
    _counts[name] = _counts.get(name, 0) + 1


class _Phase:
    def __init__(self, name: str) -> None:
        self.name = name
        self.started = 0.0

    def __enter__(self):
        self.started = time.perf_counter()
        return self

    def __exit__(self, exc_type, exc_value, traceback) -> bool:
        record(self.name, time.perf_counter() - self.started)
        return False


def phase(name: str) -> _Phase:
    """`with timing.phase("vpk pack"): ...` adds the block to the report."""
    return _Phase(name)


def timed(name: str):
    """Decorator form of `phase`."""

    def decorator(func):
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            with _Phase(name):
                return func(*args, **kwargs)

        return wrapper

    return decorator


def summary() -> list:
    """Phases ordered by the time they took, slowest first."""
    return sorted(_totals.items(), key=lambda item: item[1], reverse=True)


def wall_clock() -> float:
    return time.perf_counter() - _started if _started is not None else 0.0


def as_report() -> list:
    """Receives the lines the terminal and the log file show, without a header."""
    if not _totals:
        return []
    total = sum(_totals.values())
    lines = []
    for name, seconds in summary():
        share = (seconds / total * 100) if total else 0.0
        lines.append(f"{name}: {seconds:.1f}s ({share:.0f}%, {_counts.get(name, 1)}x)")
    if total:
        lines.append(f"total measured: {total:.1f}s")
    wall = wall_clock()
    if wall:
        lines.append(f"patch wall clock: {wall:.1f}s")
    return lines


def write_report(path: str) -> list:
    """Appends the latest window to `path` so a user can send the file over."""
    lines = as_report()
    if not lines:
        return lines

    directory = os.path.dirname(path)
    if directory:
        os.makedirs(directory, exist_ok=True)

    stamp = time.strftime("%Y-%m-%d %H:%M:%S")
    with open(path, "a", encoding="utf-8") as handle:
        handle.write(f"# {stamp}\n")
        for line in lines:
            handle.write(f"{line}\n")
        handle.write("\n")
    return lines
