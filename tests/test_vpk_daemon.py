"""The helper process a run keeps for its VPK jobs instead of starting one per job.

A patch unpacks a dozen archives and packs one, and on Windows starting the binary costs
more than a small archive does. The protocol is tested against a stand-in helper, which runs
everywhere; the last test speaks to the real binary when one is built.
"""

import os
import subprocess
import sys
import time
from unittest.mock import patch as mock_patch

import pytest
import vpk
from patch import vpk_native

BINARY = os.environ.get("MINIFY_VPK_BIN", "")

needs_binary = pytest.mark.skipif(
    not BINARY,
    reason="set MINIFY_VPK_BIN to a built minify-vpk binary",
)

STUB = """
import sys
for line in sys.stdin:
    request = line.rstrip("\\n")
    if request == "quit":
        break
    job = request.split("\\t")[0]
    if job == "extract" and "refuse" not in request:
        sys.stdout.write("ok\\n")
    elif job == "create":
        sys.stdout.write("err\\tno room on the disk\\n")
    else:
        sys.stdout.write("err\\tno such entry\\n")
    sys.stdout.flush()
"""


@pytest.fixture
def stub_helper(monkeypatch):
    """A helper that speaks the protocol, whatever binary the machine happens to have."""
    monkeypatch.setattr(vpk_native, "binary_path", lambda: "stub-helper")
    monkeypatch.setattr(
        vpk_native,
        "server_command",
        lambda binary: [sys.executable, "-u", "-c", STUB],
    )
    vpk_native.close_daemon()
    yield
    vpk_native.close_daemon()


def _extracted_once(tmp_path):
    assert vpk_native.extract("game.vpk", tmp_path, ["a.txt"]) is True
    return vpk_native.daemon().process


def test_two_jobs_share_one_process(tmp_path, stub_helper):
    first = _extracted_once(tmp_path)

    assert vpk_native.extract("game.vpk", tmp_path, ["b.txt"]) is True

    assert vpk_native.daemon().process is first
    assert first.poll() is None


def test_a_refusal_is_reported_the_way_a_failed_process_was(tmp_path, stub_helper):
    # The stub refuses a `create`, which is what a packer cannot do when the disk is full.
    with mock_patch("patch.vpk_native.log.write_warning") as warning:
        assert vpk_native.pack(tmp_path, tmp_path / "pak_dir.vpk", 1024) is False

    assert warning.called
    assert "no room on the disk" in warning.call_args.args[0]


def test_a_helper_that_will_not_start_leaves_one_process_per_job(tmp_path, monkeypatch):
    monkeypatch.setattr(vpk_native, "binary_path", lambda: "stub-helper")
    monkeypatch.setattr(vpk_native, "server_command", lambda binary: [sys.executable, "-c", "raise SystemExit(1)"])
    started = []

    def fake_run(*args):
        started.append(args)
        return subprocess.CompletedProcess(args=list(args), returncode=0)

    monkeypatch.setattr(vpk_native, "_run", fake_run)
    vpk_native.close_daemon()

    assert vpk_native.extract("game.vpk", tmp_path, ["a.txt"]) is True

    assert len(started) == 1
    assert started[0][0] == "extract"


def test_closing_ends_the_process(tmp_path, stub_helper):
    process = _extracted_once(tmp_path)

    vpk_native.close_daemon()

    for _ in range(100):
        if process.poll() is not None:
            break
        time.sleep(0.02)
    assert process.poll() is not None


def test_the_patch_closes_the_helper_with_its_build_dirs(monkeypatch):
    import patch as patch_module

    closed = []
    monkeypatch.setattr(patch_module.vpk_native, "close_daemon", lambda: closed.append(True))
    monkeypatch.setattr(patch_module.fs, "remove_path", lambda *paths: None)

    patch_module.clean_build_dirs()

    assert closed == [True]


@needs_binary
def test_the_real_helper_answers_over_its_standard_input(tmp_path):
    vpk_native.close_daemon()
    source = tmp_path / "source"
    (source / "sub").mkdir(parents=True)
    (source / "a.txt").write_bytes(b"hello minify\n")
    (source / "sub" / "b.bin").write_bytes(b"BINARY\x00\x01\x02")
    pak = tmp_path / "python_dir.vpk"
    vpk.new(str(source)).save(str(pak))
    target = tmp_path / "out"

    # Two jobs over the same process: the second one finds what the first already unpacked.
    assert vpk_native.extract(str(pak), str(target), ["a.txt"]) is True
    process = vpk_native.daemon().process
    assert vpk_native.extract(str(pak), str(target), ["sub/b.bin"]) is True

    assert (target / "a.txt").read_bytes() == b"hello minify\n"
    assert (target / "sub" / "b.bin").read_bytes() == b"BINARY\x00\x01\x02"
    assert vpk_native.daemon().process is process
    assert process.poll() is None
    vpk_native.close_daemon()
