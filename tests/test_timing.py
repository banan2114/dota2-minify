"""Tests for the patch timing collector that decides what is worth moving to Rust."""

import time

from core import timing


def test_repeated_phases_are_summed(tmp_path):
    timing.reset()
    timing.record("vpk dump", 1.5)
    timing.record("vpk dump", 0.5)
    timing.record("resourcecompiler", 3.0)

    report = timing.as_report()

    assert report[0].startswith("resourcecompiler: 3.0s (60%, 1x)")
    assert report[1].startswith("vpk dump: 2.0s (40%, 2x)")


def test_phase_measurement_lands_in_the_report():
    timing.reset()
    with timing.phase("vpk pack"):
        pass

    assert any(line.startswith("vpk pack:") for line in timing.as_report())


def test_decorator_keeps_the_return_value():
    timing.reset()

    @timing.timed("scripts")
    def add(a, b):
        return a + b

    assert add(2, 3) == 5
    assert any(line.startswith("scripts:") for line in timing.as_report())


def test_a_failed_phase_is_still_measured():
    timing.reset()
    try:
        with timing.phase("failing"):
            raise RuntimeError("boom")
    except RuntimeError:
        pass

    assert any(line.startswith("failing:") for line in timing.as_report())


def test_report_survives_an_empty_window():
    timing.reset()

    assert timing.as_report() == []


def test_reset_starts_a_new_window():
    timing.reset()
    timing.record("vpk dump", 3.0)
    timing.reset()

    assert timing.as_report() == []


def test_report_is_appended_to_a_file(tmp_path):
    timing.reset()
    log_path = tmp_path / "logs" / "timings.log"

    timing.record("vpk pack", 4.0)
    first = timing.write_report(str(log_path))
    timing.reset()
    timing.record("vpk dump", 1.0)
    second = timing.write_report(str(log_path))

    content = log_path.read_text(encoding="utf-8")
    assert content.count("# ") == 2
    assert first[0].startswith("vpk pack: 4.0s")
    assert second[0].startswith("vpk dump: 1.0s")


def test_an_empty_window_writes_nothing(tmp_path):
    timing.reset()
    log_path = tmp_path / "timings.log"

    assert timing.write_report(str(log_path)) == []
    assert not log_path.exists()


def test_a_breakdown_is_not_counted_twice():
    """The Rust helper runs inside "vpk pack": its time must not be added again."""
    timing.reset()
    timing.record("vpk pack", 2.5)
    timing.record("rust helper", 2.0, parent="vpk pack")

    report = timing.as_report()

    assert report[0].startswith("vpk pack: 2.5s")
    assert report[1].startswith("  -> rust helper: 2.0s (80% of vpk pack, 1x)")
    total = [line for line in report if line.startswith("total measured:")]
    assert total and total[0].startswith("total measured: 2.5s")


def test_a_breakdown_without_its_parent_is_still_reported():
    timing.reset()
    timing.record("rust helper", 1.5, parent="vpk extract")

    report = timing.as_report()

    assert report[0].startswith("rust helper: 1.5s (100%, 1x)")
    assert not any(line.startswith("  ->") for line in report)


def test_nested_breakdowns_are_rendered_under_their_parent_without_double_counting():
    timing.reset()
    timing.record("mods", 10.0)
    timing.record("mod blacklist", 3.7, parent="mods")
    timing.record("blacklist file writes", 3.6, parent="mod blacklist")
    timing.record("mod remap", 5.7, parent="mods")
    timing.record("remap target matching", 2.3, parent="mod remap")
    timing.record("remap asset reads", 1.1, parent="mod remap")
    timing.record("remap decompile", 2.3, parent="mod remap")

    report = timing.as_report()

    assert report[0].startswith("mods: 10.0s (100%, 1x)")
    assert any(line.startswith("  -> mod blacklist: 3.7s") for line in report)
    assert any(line.startswith("    -> blacklist file writes: 3.6s (97% of mod blacklist, 1x)") for line in report)
    assert any(line.startswith("    -> remap target matching: 2.3s") for line in report)
    assert not any(line.startswith("blacklist file writes:") for line in report)
    assert "total measured: 10.0s" in report


def test_the_report_names_the_time_it_did_not_measure():

    timing.reset()
    timing.record("vpk pack", 1.0)
    timing._started = time.perf_counter() - 4.0

    report = timing.as_report()

    assert any(line.startswith("not measured: 3.0s (75%)") for line in report)


def test_a_phase_inside_a_phase_is_a_breakdown_of_it():
    """Plugin hooks run inside the patch, so their time belongs under the hook phase."""
    timing.reset()
    with timing.phase("plugins pre-build"):
        with timing.phase("vpk dump"):
            pass
        timing.record("vpk open", 1.0)

    report = timing.as_report()

    assert report[0].startswith("plugins pre-build: ")
    assert any(line.startswith("  -> vpk dump:") for line in report)
    assert any(line.startswith("  -> vpk open: 1.0s") for line in report)
    assert not any(line.startswith("vpk dump:") for line in report)
