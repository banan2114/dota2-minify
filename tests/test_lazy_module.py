"""The stand-in that keeps `requests` and `psutil` out of the window's startup."""

import json
import sys

import pytest

import conditions
from core import fs, log
from core.lazy import LazyModule, lazy


def test_the_module_behind_the_stand_in_is_not_imported_until_it_is_asked_for():
    name = "minify_lazy_module_probe"
    sys.modules.pop(name, None)

    stand_in = lazy(name)

    assert name not in sys.modules
    assert "not loaded" in repr(stand_in)
    with pytest.raises(ImportError):
        stand_in.anything  # noqa: B018  (the import is the point)
    # The failed import must not be remembered as a broken module.
    assert stand_in._module is None


def test_an_attribute_comes_from_the_real_module():
    stand_in = lazy("json")

    assert stand_in.dumps([1]) == "[1]"
    assert stand_in is not json
    assert "loaded" in repr(stand_in)


def test_a_patched_attribute_wins_over_the_import():
    stand_in = lazy("json")

    def fake_dumps(value, **kwargs):
        return "patched"

    stand_in.dumps = fake_dumps

    assert stand_in.dumps([1]) == "patched"


def test_the_heavy_startup_imports_use_stand_ins():
    """Anything asserting these modules are imported at start-up again will fail here."""
    for module, name in ((fs, "requests"), (conditions, "psutil"), (log, "psutil")):
        stand_in = getattr(module, name)

        assert isinstance(stand_in, LazyModule), (module.__name__, name)
        assert stand_in._name == name
