"""What may and may not be imported when the window opens.

Two things are checked, and both of them were a real crash once:

- `requests` and `psutil` are only needed by a download and a process check, so they are
  imported where they are used instead of at start-up.
- That import is a real `import` statement, not a name looked up in a string, because the
  frozen build collects modules by reading the code: a module that is only mentioned in a
  string is not bundled, and asking for it at runtime hands back an empty shell.
"""

import ast
import os

MINIFY = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "Minify")

# file -> modules that must not be imported when the file is imported
LAZY = {
    "core/fs.py": {"requests"},
    "conditions.py": {"psutil"},
    "core/log.py": {"psutil"},
    "patch/__init__.py": {"psutil"},
}


def _tree(relative):
    path = os.path.join(MINIFY, *relative.split("/"))
    with open(path, encoding="utf-8") as handle:
        return ast.parse(handle.read(), filename=path)


def _imported_names(tree):
    """(top-level names, names imported anywhere)."""

    def names(nodes):
        found = set()
        for node in nodes:
            if isinstance(node, ast.Import):
                found.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                found.add(node.module.split(".")[0])
        return found

    nested = names(ast.walk(tree))
    return names(tree.body), nested


def test_the_heavy_modules_are_not_imported_when_a_file_is():
    for relative, heavy in LAZY.items():
        at_module_level, _ = _imported_names(_tree(relative))

        assert not (at_module_level & heavy), relative


def test_the_heavy_modules_are_still_named_in_an_import_the_bundler_can_read():
    for relative, heavy in LAZY.items():
        _, anywhere = _imported_names(_tree(relative))

        assert heavy <= anywhere, relative
