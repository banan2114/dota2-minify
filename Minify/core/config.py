"""
JSON(C) config files

Interactions with main config and mod configs
"""

import threading
from typing import Any, Optional

import jsonc

from core import base, utils

# Readers and writers run on several threads: the window, the patch thread and the
# plugins. A read-modify-write has to be one step or one of them loses the other's key.
_write_lock = threading.RLock()


def read_json_file(path: str) -> dict:
    try:
        with utils.open_utf8R(path) as file:
            return jsonc.load(file)
    except (FileNotFoundError, jsonc.JSONDecodeError):
        return {}


def write_json_file(path: str, data: dict) -> None:
    with utils.atomic_write_utf8(path) as file:
        jsonc.dump(data, file, indent=2)


def update_json_file(path: str, key: str, value: Any) -> Any:
    with _write_lock:
        data = read_json_file(path)
        data[key] = value

        if path in (base.main_config_file_dir, base.mods_config_dir):
            data = dict(sorted(data.items()))

        write_json_file(path, data)

    return value


def _get_default_setting(key: str) -> Any:
    schema = read_json_file(base.settings_file_dir)
    if isinstance(schema, list):
        for item in schema:
            if isinstance(item, dict) and item.get("key") == key:
                return item.get("default")
    return None


def get(key: str, default_value: Any = None) -> Any:
    data = read_json_file(base.main_config_file_dir)

    if key in data:
        return data[key]

    if default_value is None:
        default_value = _get_default_setting(key)

    # A getter that writes is a getter nobody expects: it turned every read of a fresh
    # key into a read-modify-write of the config file, on whichever thread happened to
    # ask first. The default is returned as it is; it is stored once someone sets it.
    return default_value


def set(key: str, value: Any) -> Any:
    return update_json_file(base.main_config_file_dir, key, value)


def get_mod(mod_name: str, default: Optional[dict] = None) -> dict:
    if default is None:
        default = {}
    return get("modconf", {}).get(mod_name, default)


def set_mod(mod_name: str, config_data: dict) -> None:
    modconf = get("modconf", {})
    modconf[mod_name] = config_data
    set("modconf", modconf)


def get_locale():
    "Returns the valid locale instead of unresolved."
    from core import constants

    return constants.resolve_locale(get("output_locale", "english"))
