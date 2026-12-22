# -*- mode: python ; coding: utf-8 -*-
import glob
import os
import platform
import sys
import sysconfig


# Import version utility to generate metadata files
sys.path.append(os.path.abspath(SPECPATH))
try:
    import version_util

    if platform.system() == "Windows":
        version_util.generate_metadata(SPECPATH)
except ImportError:
    print("Warning: version_util not found, skipping metadata generation")
except Exception as e:
    print(f"Error generating metadata: {e}")

ffi_main_path = os.path.join(SPECPATH, "ffi_main.txt")

binaries = []
if platform.system() != "Windows":
    lib_dir = sysconfig.get_config_var("LIBDIR")
    if lib_dir and os.path.isdir(lib_dir):
        for pattern in ("libtcl*.so*", "libtk*.so*"):
            binaries.extend((path, ".") for path in glob.glob(os.path.join(lib_dir, pattern)))

datas = [
    (os.path.abspath(os.path.join(SPECPATH, "../Minify/bin")), "bin"),
    (os.path.abspath(os.path.join(SPECPATH, "../Minify/locales")), "locales"),
    (os.path.abspath(os.path.join(SPECPATH, "../Minify/ui/web/dist")), "ui"),
    (os.path.abspath(os.path.join(SPECPATH, "../Minify/ui/web/src/app.css")), "ui"),
]

# PyInstaller imports every collected package in a helper process to discover the DLL
# search paths they set up, which means importing the application packages as well. That
# import must not try to ask the user where Steam is installed: with nobody to answer it,
# the helper blocks forever and the build never finishes.
os.environ["MINIFY_NO_PROMPT"] = "1"

a = Analysis(
    ["../Minify/__main__.py"],
    pathex=["../Minify"],
    binaries=binaries,
    datas=datas,
    excludes=["plugins"],
    # Collected by name: `requests` and `psutil` are imported inside the functions that
    # need them, and a module the analysis cannot see is not bundled at all.
    hiddenimports=["tkinter", "core.plugin_sdk", "requests", "psutil"],
)

# The application's own modules ship as loose sourceless bytecode next to the executable
# instead of inside the PYZ archive. A code fix otherwise rewrites the archive whole -
# stdlib and dependencies with it - and the differential update pack would carry all of
# it for one changed line. Frozen imports find `core/fs.pyc` on the path like any other
# module file, sources ship in neither form, and the entry script stays where it is.
import py_compile

_app_root = os.path.abspath(os.path.join(SPECPATH, "..", "Minify"))
_loose_datas = []
_pyz_modules = []
for _entry in a.pure:
    _path = _entry[1] or ""
    # On Windows the interpreter and the checkout routinely live on different drives,
    # and relpath across drives raises instead of returning "..\...". That case must
    # read as "not an app module" in so many words: a bare ".." sentinel slips past a
    # startswith(".." + sep) check, and the stdlib ends up compiled into one shared
    # ".pyc" and out of the PYZ - the frozen app then dies on its first import.
    _is_app_path = False
    _relative = ".."
    if _path:
        try:
            _relative = os.path.relpath(_path, _app_root)
        except ValueError:
            _relative = ".."
        _is_app_path = _relative != ".." and not _relative.startswith(".." + os.sep)
    _loose = False
    if _is_app_path and _path.endswith(".py") and _relative != "__main__.py":
        _dest = _relative[: -len(".py")] + ".pyc"
        _compiled = os.path.join(SPECPATH, "build", "loose-pyc", _dest)
        try:
            os.makedirs(os.path.dirname(_compiled), exist_ok=True)
            py_compile.compile(_path, cfile=_compiled, dfile=_relative.replace(os.sep, "/"), doraise=True)
        except Exception as _error:  # a module that will not compile stays in the PYZ
            print(f"Loose bytecode skipped for {_entry[0]}: {_error}")
        else:
            # COLLECT entries are (dest, source, typecode) triples, like a.datas.
            _loose_datas.append((_dest, _compiled, "DATA"))
            _loose = True
    if not _loose:
        _pyz_modules.append(_entry)
print(f"Loose bytecode: {len(_loose_datas)} app module(s), {len(_pyz_modules)} stay in the PYZ")
_loose_dests = [dest for dest, _source, _typecode in _loose_datas]
assert len(_loose_dests) == len(set(_loose_dests)), "duplicate loose bytecode destinations"

pyz = PYZ(_pyz_modules)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Minify",
    console=False,
    icon=["..\\Minify\\bin\\images\\favicon.ico"],
    version=ffi_main_path if os.path.exists(ffi_main_path) else None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    _loose_datas,
    name="Minify",
)

try:
    os.remove(ffi_main_path)
except:
    pass
