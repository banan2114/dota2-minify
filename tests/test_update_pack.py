"""Differential update packs: built from two manifests, verified before they apply.

The pack is the small path an update takes when it can: only the files that changed,
each hashed in the manifest it carries. `load_pack` is the gate - a pack that does not
match its manifest, applies on another version, or would write outside the install
folder must never reach the batch file, because the fallback (the setup) is right there.
"""

import hashlib
import json
import zipfile

import pytest

import make_update_pack
from core import update

OLD_FILES = {"Minify.exe": b"exe-old", "core/fs.pyc": b"same", "gone.txt": b"x"}
NEW_FILES = {"Minify.exe": b"exe-new", "core/fs.pyc": b"same", "core/update.pyc": b"new"}


def _tree(root, files):
    root.mkdir(parents=True, exist_ok=True)
    for relative, content in files.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
    return root


def _pack(tmp_path, old_files=OLD_FILES, new_files=NEW_FILES, to_version="3.4.6"):
    old_dir = _tree(tmp_path / "old", old_files)
    new_dir = _tree(tmp_path / "new", new_files)
    previous = make_update_pack.build_manifest(str(old_dir), "3.4.5")
    out_zip = tmp_path / "pack.zip"
    out_manifest = tmp_path / "manifest.json"
    pack = make_update_pack.make_pack(str(new_dir), to_version, previous, None, str(out_zip), str(out_manifest))
    return out_zip, out_manifest, pack


def _rewrite_zip(path, replacements):
    with zipfile.ZipFile(path) as archive:
        entries = {name: archive.read(name) for name in archive.namelist()}
    entries.update(replacements)
    with zipfile.ZipFile(path, "w") as archive:
        for name, content in entries.items():
            archive.writestr(name, content)


# --- building the pack ------------------------------------------------------


def test_pack_holds_only_changed_files(tmp_path):
    out_zip, out_manifest, pack = _pack(tmp_path)

    assert pack["from"] == "3.4.5"  # taken from the previous manifest
    assert pack["to"] == "3.4.6"
    assert [entry["path"] for entry in pack["files"]] == ["Minify.exe", "core/update.pyc"]
    assert pack["deleted"] == ["gone.txt"]

    with zipfile.ZipFile(out_zip) as archive:
        assert set(archive.namelist()) == {"update-manifest.json", "Minify.exe", "core/update.pyc"}
        inside = json.loads(archive.read("update-manifest.json"))
    assert inside == pack

    # The full manifest is what the next release diffs against.
    full = json.loads(out_manifest.read_text())
    assert full["version"] == "3.4.6"
    assert set(full["files"]) == {"Minify.exe", "core/fs.pyc", "core/update.pyc"}


def test_pack_without_a_previous_manifest_holds_everything(tmp_path):
    new_dir = _tree(tmp_path / "new", NEW_FILES)
    out_zip = tmp_path / "pack.zip"
    pack = make_update_pack.make_pack(str(new_dir), "3.4.6", None, None, str(out_zip), str(tmp_path / "manifest.json"))

    assert pack["from"] is None
    assert {entry["path"] for entry in pack["files"]} == set(NEW_FILES)
    assert pack["deleted"] == []


def test_manifest_skips_the_uninstaller_and_caches(tmp_path):
    root = _tree(
        tmp_path / "app",
        {"Minify.exe": b"exe", "unins000.exe": b"un", "__pycache__/x.pyc": b"pyc"},
    )
    manifest = make_update_pack.build_manifest(str(root), "3.4.6")

    assert set(manifest["files"]) == {"Minify.exe"}


# --- verifying the pack -----------------------------------------------------


def test_load_pack_accepts_a_pack_that_matches(tmp_path):
    out_zip, _, _ = _pack(tmp_path)

    loaded = update.load_pack(str(out_zip), "3.4.5", "3.4.6")

    assert loaded["from"] == "3.4.5"
    assert loaded["to"] == "3.4.6"
    assert loaded["deleted"] == ["gone.txt"]
    assert {entry["path"] for entry in loaded["files"]} == {"Minify.exe", "core/update.pyc"}


def test_load_pack_rejects_the_wrong_versions(tmp_path):
    out_zip, _, _ = _pack(tmp_path)

    with pytest.raises(ValueError, match="applies on 3.4.5, not on 3.4.4"):
        update.load_pack(str(out_zip), "3.4.4", "3.4.6")
    with pytest.raises(ValueError, match="installs 3.4.6, not 3.4.7"):
        update.load_pack(str(out_zip), "3.4.5", "3.4.7")


def test_load_pack_rejects_a_tampered_file(tmp_path):
    out_zip, _, _ = _pack(tmp_path)
    _rewrite_zip(out_zip, {"Minify.exe": b"exe-neX"})  # same size, different hash

    with pytest.raises(ValueError, match="does not match its hash"):
        update.load_pack(str(out_zip), "3.4.5", "3.4.6")


def test_load_pack_rejects_entries_the_manifest_does_not_list(tmp_path):
    out_zip, _, _ = _pack(tmp_path)
    _rewrite_zip(out_zip, {"extra.txt": b"surprise"})

    with pytest.raises(ValueError, match="do not match its manifest"):
        update.load_pack(str(out_zip), "3.4.5", "3.4.6")


def test_load_pack_rejects_paths_outside_the_install(tmp_path):
    content = b"evil"
    manifest = {
        "from": "3.4.5",
        "to": "3.4.6",
        "files": [
            {
                "path": "../evil.txt",
                "sha256": hashlib.sha256(content).hexdigest(),
                "size": len(content),
            }
        ],
        "deleted": [],
    }
    zip_path = tmp_path / "evil.zip"
    with zipfile.ZipFile(zip_path, "w") as archive:
        archive.writestr("update-manifest.json", json.dumps(manifest))
        archive.writestr("../evil.txt", content)

    with pytest.raises(ValueError, match="unsafe path"):
        update.load_pack(str(zip_path), "3.4.5", "3.4.6")


def test_load_pack_rejects_a_missing_manifest(tmp_path):
    zip_path = tmp_path / "bare.zip"
    with zipfile.ZipFile(zip_path, "w") as archive:
        archive.writestr("Minify.exe", b"exe")

    with pytest.raises(ValueError, match="no manifest"):
        update.load_pack(str(zip_path), "3.4.5", "3.4.6")


# --- applying the pack ------------------------------------------------------


def test_pack_script_extracts_instead_of_running_a_setup():
    script = update.restart_script(pack="C:/Temp/pack.zip", deleted=("old/file.txt",))

    assert "tar.exe -xf" in script
    assert "/VERYSILENT" not in script
    assert "old\\file.txt" in script
    assert "echo exit=0" in script
    assert script.index(":install") < script.index("tar.exe") < script.index(":relaunch")


def test_pack_script_never_deletes_outside_the_install():
    script = update.restart_script(pack="p.zip", deleted=("../outside.txt", 'bad"name.txt', "C:/evil.txt", "fine.txt"))

    assert "del /f" in script
    assert "outside" not in script
    assert "evil" not in script
    assert 'bad"name' not in script
    assert "fine.txt" in script


def test_pack_marker_reads_the_version_from_the_pack_name():
    marker = update.update_marker(
        "https://example.test/Minify-UpdatePack-3.4.5-to-3.4.6.zip",
        "logs/u.log",
        "C:/Temp/pack.zip",
        kind="pack",
        deleted=("gone.txt",),
    )

    assert marker["version"] == "3.4.6"
    assert marker["kind"] == "pack"
    assert marker["installer"] == "C:/Temp/pack.zip"
    assert marker["deleted"] == ["gone.txt"]


def test_pack_failure_report_says_pack(tmp_path):
    (tmp_path / "update_1.log").write_text("tar: something broke\n", encoding="utf-8")
    (tmp_path / "update_1.result").write_text("exit=1 \n", encoding="ascii")
    states = {
        "pending_update": {
            "version": "3.4.6",
            "log": str(tmp_path / "update_1.log"),
            "kind": "pack",
            "installer": str(tmp_path / "pack.zip"),
            "deleted": ["gone.txt"],
        }
    }
    (tmp_path / "pack.zip").write_bytes(b"zip")

    report = update.update_failure(states, "3.4.5", str(tmp_path))

    assert report["kind"] == "pack"
    assert "did not apply" in report["summary"]
    assert "update pack stopped with exit code 1" in report["summary"]
    assert report["can_retry"]
    assert report["deleted"] == ["gone.txt"]
