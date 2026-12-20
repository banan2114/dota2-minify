"""The step list the interface draws while a patch runs.

The point of these tests is that the list never lies: a step cannot finish twice, a stage
that was cut in half is not reported as done, and nothing is left "running" after the run
is over - that would leave the window spinning on a step forever.
"""

import json
import re
from pathlib import Path

import pytest

from core import output, steps

ROOT = Path(__file__).resolve().parents[1]
LOCALES = ROOT / "Minify" / "locales"


@pytest.fixture(autouse=True)
def clean_steps():
    steps.reset()
    yield
    steps.reset()


@pytest.fixture
def seen():
    collected = []
    output.register_step_listener(collected.append)
    try:
        yield collected
    finally:
        output.unregister_step_listener(collected.append)


def state_of(snapshot, name):
    return next(step for step in snapshot if step["id"] == name)


def test_the_order_is_the_order_the_pipeline_runs():
    assert steps.STEPS == ("prepare", "mods", "decompile", "compile", "pack", "verify")


def test_a_fresh_run_starts_with_nothing_done():
    snapshot = steps.snapshot()

    assert [step["state"] for step in snapshot] == [steps.PENDING] * len(steps.STEPS)
    assert [step["index"] for step in snapshot] == list(range(len(steps.STEPS)))
    assert all(step["total"] == len(steps.STEPS) for step in snapshot)


def test_a_step_goes_running_then_done_with_its_duration(seen):
    steps.begin("mods")

    assert state_of(steps.snapshot(), "mods")["state"] == steps.RUNNING
    assert state_of(seen[-1], "mods")["state"] == steps.RUNNING

    steps.end("mods")

    done = state_of(steps.snapshot(), "mods")
    assert done["state"] == steps.DONE
    assert done["elapsed"] >= 0.0
    assert state_of(seen[-1], "mods")["state"] == steps.DONE


def test_a_stage_that_does_not_run_this_time_stays_silent():
    """Without the workshop tools there is no decompile or resourcecompile, and the
    pipeline simply never opens those stages."""
    steps.end("decompile")

    assert state_of(steps.snapshot(), "decompile")["state"] == steps.PENDING

    steps.finish()

    assert state_of(steps.snapshot(), "decompile")["state"] == steps.SKIPPED


def test_finishing_reports_a_half_done_step_as_stopped():
    steps.begin("pack")
    steps.finish()

    snapshot = steps.snapshot()
    assert state_of(snapshot, "pack")["state"] == steps.STOPPED
    # Everything after a stopped step never happened either.
    assert state_of(snapshot, "verify")["state"] == steps.SKIPPED


def test_a_finished_step_cannot_be_started_again():
    steps.begin("mods")
    steps.end("mods")

    with pytest.raises(ValueError):
        steps.begin("mods")


def test_an_unknown_step_is_a_programming_error():
    with pytest.raises(ValueError):
        steps.begin("installing")


def test_listeners_cannot_break_the_run(monkeypatch):
    def explode(_):
        raise RuntimeError("the window is gone")

    output.register_step_listener(explode)
    try:
        steps.begin("mods")
        steps.end("mods")
    finally:
        output.unregister_step_listener(explode)

    assert state_of(steps.snapshot(), "mods")["state"] == steps.DONE


def test_a_listener_cannot_corrupt_the_list(seen):
    steps.begin("prepare")
    seen[-1][0]["state"] = "finished-in-the-window"

    assert state_of(steps.snapshot(), "prepare")["state"] == steps.RUNNING


@pytest.mark.parametrize("locale", ["en", "ru", "uk", "es", "tr"])
def test_every_step_has_a_label_in_every_locale(locale):
    strings = json.loads((LOCALES / f"{locale}.json").read_text(encoding="utf-8"))

    missing = [f"step_{name}" for name in steps.STEPS if f"step_{name}" not in strings]
    assert not missing, f"{locale}: {missing}"
    assert "steps_progress" in strings


def test_the_window_times_a_running_step_itself():
    """The backend speaks when a step begins and when it ends, and not in between, so the
    time under a running step has to move on its own.

    It did not: the component kept a clock, but the template called `clock(step)` - a
    function that reads the clock inside itself - and Svelte re-renders an expression only
    when a variable the expression mentions changes. The timer updated a value nothing in
    the template named, so the step sat on 0.0s for its whole fifteen seconds and jumped to
    the real number when the snapshot for its end arrived.
    """

    component = ROOT / "Minify" / "ui" / "web" / "src" / "lib" / "components" / "StepProgress.svelte"
    source = component.read_text(encoding="utf-8")
    template = source[source.index("</script>") :]

    assert "setInterval" in source, "nothing ticks between the two snapshots"
    assert re.search(r"clock\(step, now\)", template), "the ticking value has to be named in the template"
    assert not re.search(r"clock\(step\)", template)
