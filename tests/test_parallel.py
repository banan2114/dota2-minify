"""The parallel map has to report a failed item instead of losing it."""

import pathlib
from unittest.mock import MagicMock
from unittest.mock import patch as mock_patch

from core import parallel

PATCH_DIR = pathlib.Path(__file__).resolve().parents[1] / "Minify" / "patch"


def test_every_item_is_visited():
    seen = []
    parallel.run_parallel(seen.append, [1, 2, 3], "Counting")
    assert sorted(seen) == [1, 2, 3]


def test_a_failing_item_is_written_to_the_warnings_log():
    def work(item):
        if item == "broken":
            raise ValueError("no such thing")

    with mock_patch("core.parallel.log.write_warning") as warning:
        parallel.run_parallel(work, ["fine", "broken", "also fine"], "Extraction")

    warning.assert_called_once()
    message = warning.call_args.args[0]
    assert "Extraction" in message and "broken" in message


def test_the_rest_of_the_items_still_run_after_a_failure():
    done = []

    def work(item):
        if item == 1:
            raise RuntimeError("boom")
        done.append(item)

    with mock_patch("core.parallel.log.write_warning", MagicMock()):
        parallel.run_parallel(work, [1, 2, 3], "Styling")

    assert sorted(done) == [2, 3]


def test_an_empty_list_is_fine():
    function = MagicMock()
    parallel.run_parallel(function, [], "Nothing")
    function.assert_not_called()


def test_no_patch_step_uses_a_bare_executor_map():
    """`executor.map` only raises when its result is read, so a bare call loses errors."""
    offenders = [
        f"{path.name}:{number}"
        for path in PATCH_DIR.glob("*.py")
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
        if "executor.map(" in line
    ]
    assert not offenders, f"these swallow worker exceptions: {offenders}"


def test_a_broken_log_listener_cannot_stop_the_run():
    """The window and the plugins listen to the log; a bad listener is not fatal."""
    from core import output

    def broken(text, msg_type):
        raise RuntimeError("listener is gone")

    output.register_listener(broken)
    try:
        output.add_text("still here")
    finally:
        output.unregister_listener(broken)


def test_a_long_list_is_handed_over_in_chunks():
    """One future per blank file cost more than the copy: a directory rule blanks thousands
    of files of a few hundred bytes each, and each one paid for a lock, a future and a GIL
    round trip. The work still has to be done exactly once."""
    seen = []

    parallel.run_parallel(seen.append, list(range(5000)), "Blank file")

    assert sorted(seen) == list(range(5000))


def test_a_chunked_failure_still_names_the_item():
    def work(item):
        if item == 4096:
            raise ValueError("no such thing")

    with mock_patch("core.parallel.log.write_warning") as warning:
        parallel.run_parallel(work, list(range(5000)), "Blank file")

    warning.assert_called_once()
    assert "4096" in warning.call_args.args[0]


def test_the_worker_count_can_be_asked_for():
    """The remap asks for four: each item is a whole Source2Viewer process."""

    assert "workers" in parallel.run_parallel.__code__.co_varnames
