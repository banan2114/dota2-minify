"""The loose-bytecode split in scripts/Minify.spec, exercised with Windows paths.

3.4.6 shipped classifying every standard-library module as an application module:
on the Windows runners the interpreter lives on C: and the checkout on D:, relpath
across drives raises ValueError, and the fallback sentinel slipped past the
"starts with .." check - so `inspect` and friends were compiled over one shared
".pyc" file and dropped from the PYZ, and the frozen app died in its first runtime
hook with "No module named 'inspect'". This test runs the spec's own block against
ntpath-relativized Windows paths so the classification cannot regress unnoticed.
"""

import ntpath
import os
import types
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
START = "# The application's own modules"
END = "pyz = PYZ(_pyz_modules)"


def _spec_block():
    text = (REPO / "scripts/Minify.spec").read_text(encoding="utf-8")
    return text[text.index(START) : text.index(END)]


def _windows_os(tmp_path):
    """An os stand-in whose relpath speaks Windows drives: the checkout is D:, the
    interpreter's library is C:, everything else is passed through untouched."""

    def win(path):
        path = str(path)
        repo_minify = str(REPO / "Minify")
        if str(tmp_path / "Minify") == path:
            return r"D:\repo\Minify"
        if path.startswith(repo_minify):
            return "D:\\repo\\Minify" + path[len(repo_minify) :].replace("/", "\\")
        return "C:\\Python\\Lib\\" + os.path.basename(path)

    def fake_relpath(path, start):
        return ntpath.relpath(win(path), win(start))

    path_ns = types.SimpleNamespace(
        relpath=fake_relpath,
        join=os.path.join,
        abspath=os.path.abspath,
        dirname=os.path.dirname,
    )
    return types.SimpleNamespace(path=path_ns, sep=os.sep, makedirs=os.makedirs)


def test_stdlib_on_another_drive_stays_in_the_pyz(tmp_path):
    class Analysis:
        pure = [
            ("core.update", str(REPO / "Minify/core/update.py"), "PYMODULE"),
            ("__main__", str(REPO / "Minify/__main__.py"), "PYMODULE"),
            ("os", os.__file__, "PYMODULE"),
            ("inspect", str(Path(os.__file__).with_name("inspect.py")), "PYMODULE"),
            ("core.missing", str(REPO / "Minify/core/nope.py"), "PYMODULE"),
        ]

    namespace = {
        "a": Analysis(),
        "SPECPATH": str(tmp_path / "scripts"),
        "os": _windows_os(tmp_path),
    }
    exec(_spec_block(), namespace)

    loose_dests = [dest for dest, _source, _typecode in namespace["_loose_datas"]]
    assert loose_dests == ["core\\update.pyc"]  # ntpath separators under the shim
    assert all(source and os.path.exists(source) for _d, source, _t in namespace["_loose_datas"])

    pyz_names = [entry[0] for entry in namespace["_pyz_modules"]]
    assert pyz_names == ["__main__", "os", "inspect", "core.missing"]
