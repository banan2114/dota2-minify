"Agnostic output interface"

RED = "\033[38;2;255;0;0m"
YELLOW = "\033[38;2;255;255;0m"
GREEN = "\033[38;2;0;255;0m"
RESET = "\033[0m"


_listeners = []
_download_listeners = []
_step_listeners = []


def register_listener(callback):
    if callback not in _listeners:
        _listeners.append(callback)


def unregister_listener(callback):
    if callback in _listeners:
        _listeners.remove(callback)


def register_download_listener(callback):
    if callback not in _download_listeners:
        _download_listeners.append(callback)


def unregister_download_listener(callback):
    if callback in _download_listeners:
        _download_listeners.remove(callback)


def register_step_listener(callback):
    if callback not in _step_listeners:
        _step_listeners.append(callback)


def unregister_step_listener(callback):
    if callback in _step_listeners:
        _step_listeners.remove(callback)


def emit_steps(steps):
    """Hands the whole step list to the window.

    The list is small and a run only touches it a dozen times, so every listener gets
    all of it: a listener can redraw from scratch instead of rebuilding state from
    deltas it may have missed.
    """
    for listener in list(_step_listeners):
        try:
            listener([dict(step) for step in steps])
        except Exception:
            pass


def emit_download_progress(
    task_id: str, name: str, downloaded_bytes: int, total_bytes: int, status: str, error: str | None = None
):
    data = {
        "id": task_id,
        "name": name,
        "downloaded_bytes": downloaded_bytes,
        "total_bytes": total_bytes,
        "status": status,
        "error": error,
    }
    for listener in list(_download_listeners):
        try:
            listener(data)
        except Exception:
            pass


def add_text(text_or_id, *args, msg_type: str | None = None, indent: bool = False):
    from core import localization

    text = text_or_id
    if text_or_id.startswith("&"):
        text = localization.localization_dict.get(text_or_id.replace("&", ""), text_or_id)

    if args:
        text = text.format(*args)

    if indent:
        indent_str = "   " if isinstance(indent, bool) else (" " * indent if isinstance(indent, int) else "   ")
        text = "\n".join(f"{indent_str}{line}" if line else "" for line in text.split("\n"))

    prefix = ""
    if msg_type == "error":
        prefix = f"{RED}"
    elif msg_type == "warning":
        prefix = f"{YELLOW}"
    elif msg_type == "success":
        prefix = f"{GREEN}"

    try:
        print(f"{prefix}{text}{RESET}")
    except UnicodeEncodeError:
        print(f"{prefix}{text.encode('ascii', 'replace').decode('ascii')}{RESET}")

    # A listener is a window or a plugin: it must not be able to stop the run halfway
    # through a step by raising, the same way `emit_download_progress` treats its own.
    for listener in list(_listeners):
        try:
            listener(text, msg_type)
        except Exception:
            pass

    return None


def add_separator():
    print("-" * 50)
    for listener in list(_listeners):
        listener("", "separator")


def clean():
    for listener in list(_listeners):
        try:
            listener("", "clear")
        except Exception:
            pass
