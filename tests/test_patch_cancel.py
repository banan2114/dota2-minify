"""The patch run can be stopped without leaving half-built files behind."""

import subprocess
import sys
import time
from pathlib import Path

import pytest

from core import cancel

ROOT = Path(__file__).resolve().parents[1]
PATCHER = ROOT / "Minify" / "patch" / "__init__.py"


@pytest.fixture(autouse=True)
def clean_flag():
    cancel.reset()
    yield
    cancel.reset()


def test_flag_starts_clear_and_resets():
    assert not cancel.is_requested()
    cancel.request()
    assert cancel.is_requested()
    cancel.reset()
    assert not cancel.is_requested()


def test_checkpoint_raises_only_after_a_request():
    cancel.checkpoint()
    cancel.request()
    with pytest.raises(cancel.PatchCancelled):
        cancel.checkpoint()


def test_run_returns_output_when_nothing_asks_to_stop():
    result = cancel.run([sys.executable, "-c", "print('done')"], stdout=subprocess.PIPE)
    assert result.returncode == 0
    assert b"done" in result.stdout


def test_run_kills_the_child_as_soon_as_it_is_cancelled():
    cancel.request()
    started = time.monotonic()
    with pytest.raises(cancel.PatchCancelled):
        cancel.run([sys.executable, "-c", "import time; time.sleep(60)"], stdout=subprocess.PIPE)
    assert time.monotonic() - started < 15


def test_patcher_checks_between_steps():
    source = PATCHER.read_text(encoding="utf-8")
    checkpoints = source.count("cancel.checkpoint()")
    assert checkpoints >= 6, f"only {checkpoints} checkpoints left, a step got unguarded"
    assert "cancel.reset()" in source
    assert "except (cancel.PatchCancelled, KeyboardInterrupt):" in source, (
        "a cancelled run would end up in the crash log"
    )
    assert "&patch_cancelled_terminal" in source


def test_the_api_can_be_asked_to_cancel():
    from ui import Api

    api = Api()
    assert api.cancel_patch() == {"status": "not_running"}
    api.close()
