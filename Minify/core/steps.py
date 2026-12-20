"""Where the patch run is, for the interface.

The terminal narrates the run line by line, but a wall of text does not answer the
question a user actually has while waiting: how far along is this, and what is left.
Every stage of `patch.patcher` announces itself here, and the window draws a stepper
from it.

This is not `core.timing`. Timings are a report written to a file when the run is over
and are allowed to be approximate; a step is a position in a list shown while it runs,
so it only knows its own state and how long it has been in it. The two are wired to the
same stages by hand, on purpose: a phase can be measured in several places, a step has
exactly one home in the pipeline.
"""

import time

from core import output

# The order the interface shows. Keep it identical to the order the pipeline runs:
# finish() uses it to decide what never happened.
STEPS: tuple[str, ...] = ("prepare", "mods", "decompile", "compile", "pack", "verify")

PENDING = "pending"
RUNNING = "running"
DONE = "done"
SKIPPED = "skipped"
STOPPED = "stopped"

_states: dict[str, dict] = {}
_started: dict[str, float] = {}


def reset() -> None:
    """A new run starts with nothing done."""
    _states.clear()
    _started.clear()
    output.emit_steps(snapshot())


def _payload(name: str) -> dict:
    entry = _states.get(name, {})
    elapsed = entry.get("elapsed", 0.0)
    if entry.get("state") == RUNNING and name in _started:
        elapsed = time.perf_counter() - _started[name]
    return {
        "id": name,
        "index": STEPS.index(name),
        "total": len(STEPS),
        "state": entry.get("state", PENDING),
        "elapsed": round(elapsed, 1),
    }


def snapshot() -> list[dict]:
    """The steps in display order, so a listener can redraw without keeping state."""
    return [_payload(name) for name in STEPS]


def _publish() -> None:
    output.emit_steps(snapshot())


def begin(name: str) -> None:
    """The pipeline entered this stage."""
    if name not in STEPS:
        raise ValueError(f"Unknown patch step: {name}")
    if _states.get(name, {}).get("state") in (DONE, SKIPPED):
        raise ValueError(f"Patch step {name} already finished")
    _states[name] = {"state": RUNNING, "elapsed": 0.0}
    _started[name] = time.perf_counter()
    _publish()


def end(name: str) -> None:
    """The stage finished. Ending one that never began is a no-op: some stages only
    run when the workshop tools are installed, and `finish` reports those as skipped."""
    if _states.get(name, {}).get("state") != RUNNING:
        return
    elapsed = time.perf_counter() - _started.pop(name, time.perf_counter())
    _states[name] = {"state": DONE, "elapsed": elapsed}
    _publish()


def skip(name: str) -> None:
    """The stage was not needed this time."""
    if name not in STEPS:
        raise ValueError(f"Unknown patch step: {name}")
    _started.pop(name, None)
    _states[name] = {"state": SKIPPED, "elapsed": 0.0}
    _publish()


def finish() -> None:
    """The run is over, however it ended: nothing can still be pending after this.

    A stage that was still running when the run stopped did not complete, so it is
    reported as stopped rather than done - the interface must not show a green tick on
    a step that was cut in half.
    """
    for name in STEPS:
        if _states.get(name, {}).get("state") == RUNNING:
            elapsed = time.perf_counter() - _started.pop(name, time.perf_counter())
            _states[name] = {"state": STOPPED, "elapsed": elapsed}
        elif name not in _states:
            _states[name] = {"state": SKIPPED, "elapsed": 0.0}
    _publish()
