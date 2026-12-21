"""Wall-clock timings of the patch pipeline.

The numbers decide what is worth moving off Python: the VPK layer, file copies or
the external resource compiler. Keep the hooks cheap and few.
"""

import functools
import os
import time

_totals: dict[str, float] = {}
_counts: dict[str, int] = {}
# Children are keyed by the path of their parent (`("mods", "mod remap")`), not by its name:
# "vpk dump" runs under both plugin hooks, and a name-keyed tree showed the same summed
# children twice - once per occurrence - which is how a 0.1s phase came to report a child
# worth 1067% of it.
_children: dict[tuple[str, ...], dict[str, float]] = {}
_child_counts: dict[tuple[str, ...], dict[str, int]] = {}
# Where a phase last recorded itself, so a later `record(..., parent=...)` from outside its
# `with` block still lands under the right ancestors.
_paths: dict[str, tuple[str, ...]] = {}
_active: list[str] = []
_started: float | None = None


def reset() -> None:
    """Starts a new measurement window."""
    global _started
    _totals.clear()
    _counts.clear()
    _children.clear()
    _child_counts.clear()
    _paths.clear()
    _active.clear()
    _started = time.perf_counter()


def record(name: str, seconds: float, parent: str | None = None) -> None:
    """Adds a phase to the report.

    A phase that is already inside another measured phase passes `parent` (or simply runs
    inside a `with phase(...)` block): the time is then reported as a breakdown of that
    phase instead of being added to the total a second time (the Rust helper runs inside
    "vpk pack", for instance).
    """
    seconds = max(seconds, 0.0)
    path = _parent_path(parent)
    if path and path[-1] == name:
        # A phase that is still open while it reports itself: it is not its own parent.
        path = path[:-1]
    _paths[name] = path + (name,)
    if path:
        bucket = _children.setdefault(path, {})
        bucket[name] = bucket.get(name, 0.0) + seconds
        counts = _child_counts.setdefault(path, {})
        counts[name] = counts.get(name, 0) + 1
        return
    _totals[name] = _totals.get(name, 0.0) + seconds
    _counts[name] = _counts.get(name, 0) + 1


def _parent_path(parent: str | None) -> tuple[str, ...]:
    """The open phases a phase belongs under, as a path from the top of the report."""
    if parent is None:
        return tuple(_active)
    for index in range(len(_active) - 1, -1, -1):
        if _active[index] == parent:
            return tuple(_active[: index + 1])
    # Reported from outside its own block (`vpk_native` hands in the phase it belongs to),
    # so use where that phase last measured itself instead of the current stack.
    return _paths.get(parent, (parent,))


class _Phase:
    def __init__(self, name: str) -> None:
        self.name = name
        self.started = 0.0

    def __enter__(self):
        self.started = time.perf_counter()
        _active.append(self.name)
        return self

    def __exit__(self, exc_type, exc_value, traceback) -> bool:
        seconds = time.perf_counter() - self.started
        if _active and _active[-1] == self.name:
            _active.pop()
        record(self.name, seconds)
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
    if not _totals and not _children:
        return []

    # Each phase is rendered once, nested beneath the phase it ran in, and its own children
    # are looked up by its path - so the two "vpk dump" occurrences report their own
    # helper time instead of the same summed figure twice.
    totals = dict(_totals)
    counts = dict(_counts)

    # A phase that never recorded its own duration (it raised before its block closed, or a
    # helper reports into a name nobody timed) would swallow its children: show those at the
    # top level so their seconds are not lost.
    for path, children in _children.items():
        if path[-1] in _paths:
            continue
        path_counts = _child_counts.get(path, {})
        for name, seconds in children.items():
            if name in _totals:
                continue
            totals[name] = totals.get(name, 0.0) + seconds
            counts[name] = counts.get(name, 0) + path_counts.get(name, 1)

    total = sum(totals.values())
    lines = []

    def append_phase(
        name: str,
        seconds: float,
        share: float,
        count: int,
        depth: int,
        path: tuple[str, ...],
        ancestry: frozenset[str],
        parent_name: str | None = None,
    ) -> None:
        indent = "  " * depth
        if parent_name:
            lines.append(f"{indent}-> {name}: {seconds:.1f}s ({share:.0f}% of {parent_name}, {count}x)")
        else:
            lines.append(f"{name}: {seconds:.1f}s ({share:.0f}%, {count}x)")

        if name in ancestry:
            return
        ancestry = ancestry | {name}
        children = _children.get(path, {})
        child_counts = _child_counts.get(path, {})
        for child_name, child_seconds in sorted(children.items(), key=lambda item: item[1], reverse=True):
            child_share = (child_seconds / seconds * 100) if seconds else 0.0
            child_count = child_counts.get(child_name, 1)
            append_phase(
                child_name,
                child_seconds,
                child_share,
                child_count,
                depth + 1,
                path + (child_name,),
                ancestry,
                name,
            )

    for name, seconds in sorted(totals.items(), key=lambda item: item[1], reverse=True):
        share = (seconds / total * 100) if total else 0.0
        append_phase(name, seconds, share, counts.get(name, 1), 0, (name,), frozenset())

    if total:
        lines.append(f"total measured: {total:.1f}s")
    wall = wall_clock()
    if wall:
        lines.append(f"patch wall clock: {wall:.1f}s")
        missing = wall - total
        if missing > 0.05:
            lines.append(f"not measured: {missing:.1f}s ({missing / wall * 100:.0f}%)")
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
