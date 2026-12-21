"""Modules that are only imported when something finally uses them.

The interface is up before the first patch or download happens, and importing something as
ordinary as `requests` - urllib3, certifi, idna and all - costs about fifty milliseconds and
a dozen megabytes before a single line of it runs. A module-level name that resolves on first
attribute access keeps the import out of the window's startup without changing the call sites:
`requests.get(...)` still works, and so does patching it in a test.
"""

import importlib


class LazyModule:
    """A stand-in for a module, imported the first time an attribute is asked for."""

    def __init__(self, name: str) -> None:
        self._name = name
        self._module = None

    def _load(self):
        if self._module is None:
            self._module = importlib.import_module(self._name)
        return self._module

    def __getattr__(self, attribute: str):
        # Reached only for attributes the stand-in does not have, so a test that patches
        # `module.requests.get` keeps working: the patched function lives on the stand-in.
        return getattr(self._load(), attribute)

    def __repr__(self) -> str:
        state = "loaded" if self._module is not None else "not loaded"
        return f"<LazyModule {self._name!r} ({state})>"


def lazy(name: str) -> LazyModule:
    """`requests = lazy("requests")` instead of `import requests`."""
    return LazyModule(name)
