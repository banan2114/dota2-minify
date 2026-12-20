"""Checks the version rules the update check depends on.

The fork publishes every build as a pre-release (`2.0.2-patched.N`), which used to hide
every update from itself: GitHub's "prerelease" flag was read as "release candidate".
These tests keep the sorting and the candidate detection honest - `patched.10` has to be
newer than `patched.9`, and a `patched` tag must never count as a candidate.

The helpers live in TypeScript for the web interface, so they are compiled with the
project's own `tsc` and exercised through node. Without the web toolchain installed the
tests skip instead of failing.
"""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "Minify" / "ui" / "web"
TSC = WEB / "node_modules" / ".bin" / ("tsc.cmd" if os.name == "nt" else "tsc")
NODE = shutil.which("node")

pytestmark = pytest.mark.skipif(
    NODE is None or not TSC.exists(),
    reason="the web toolchain (node and tsc) is not installed",
)

RUNNER = """
import { compareVersions, isReleaseCandidate, cleanVersion } from "./version.mjs";

const requests = JSON.parse(process.argv[2]);
const answers = requests.map((request) => {
  if (request.kind === "compare") return compareVersions(request.args[0], request.args[1]);
  if (request.kind === "candidate") return isReleaseCandidate(request.args[0]);
  return cleanVersion(request.args[0]);
});
process.stdout.write(JSON.stringify(answers));
"""


@pytest.fixture(scope="module")
def ask(tmp_path_factory):
    """Compiles the helpers once and answers a list of requests."""
    workdir = tmp_path_factory.mktemp("versions")
    command = [
        str(TSC),
        str(WEB / "src" / "lib" / "version.ts"),
        # TypeScript 6 refuses to take files on the command line while tsconfig.json is
        # around unless it is told to ignore it; older releases do not know the flag.
        "--ignoreConfig",
        "--target",
        "es2020",
        "--module",
        "esnext",
        "--skipLibCheck",
        "--outDir",
        str(workdir),
    ]
    try:
        subprocess.run(command, cwd=str(WEB), check=True, capture_output=True, text=True)
    except subprocess.CalledProcessError:
        command.remove("--ignoreConfig")
        subprocess.run(command, cwd=str(WEB), check=True, capture_output=True, text=True)
    built = workdir / "version.js"
    assert built.is_file(), "tsc did not produce version.js"
    (workdir / "version.mjs").write_text(built.read_text(encoding="utf-8"), encoding="utf-8")
    (workdir / "runner.mjs").write_text(RUNNER, encoding="utf-8")

    def run(requests):
        result = subprocess.run(
            [str(NODE), str(workdir / "runner.mjs"), json.dumps(requests)],
            check=True,
            capture_output=True,
            text=True,
        )
        return json.loads(result.stdout)

    return run


@pytest.mark.parametrize(
    ("first", "second", "expected"),
    [
        ("2.0.2-patched.10", "2.0.2-patched.9", 1),
        ("2.0.2-patched.9", "2.0.2-patched.10", -1),
        ("2.0.2-patched.9", "2.0.2-patched.9", 0),
        ("2.0.2-patched.1", "2.0.2-patched", 1),
        ("2.0.2", "2.0.2-patched.10", 1),
        ("2.0.3", "2.0.2-patched.10", 1),
        ("minify-v2.0.2-patched.11", "2.0.2-patched.10", 1),
    ],
)
def test_versions_sort_like_a_human_reads_them(ask, first, second, expected):
    assert ask([{"kind": "compare", "args": [first, second]}]) == [expected]


@pytest.mark.parametrize(
    ("tag", "expected"),
    [
        ("v2.0.2-patched.10", False),
        ("2.0.2-patched.10", False),
        ("v2.0.3-rc1", True),
        ("V2.0.3-RC2", True),
        ("v2.0.4-beta", True),
        ("v2.0.4-alpha1", True),
    ],
)
def test_only_real_candidates_ask_for_an_opt_in(ask, tag, expected):
    assert ask([{"kind": "candidate", "args": [tag]}]) == [expected]


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("minify-v2.0.2-patched.10", "2.0.2-patched.10"),
        ("v2.0.2", "2.0.2"),
        ("2.0.2", "2.0.2"),
    ],
)
def test_the_prefix_is_stripped(ask, raw, expected):
    assert ask([{"kind": "clean", "args": [raw]}]) == [expected]
