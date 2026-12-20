"""The step list the interface draws while a patch runs.

The point of these tests is that the list never lies: a step cannot finish twice, a stage
that was cut in half is not reported as done, and nothing is left "running" after the run
is over - that would leave the window spinning on a step forever.
"""

import json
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
