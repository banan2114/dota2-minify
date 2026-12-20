import json
import os
import threading
import time
from typing import Any, Dict, List

import patch
from core import base, cancel, output, timing
from patch import status as patch_status


class PatchService:
    def __init__(self) -> None:
        self._window: Any = None
        self._is_patching: bool = False
        self._job: str = ""
        self._logs: List[Dict[str, Any]] = []
        self._downloads: Dict[str, Dict[str, Any]] = {}
        self._lock = threading.Lock()

        output.register_listener(self._on_output_log)
        output.register_download_listener(self._on_download_progress)

    def close(self) -> None:
        output.unregister_listener(self._on_output_log)
        output.unregister_download_listener(self._on_download_progress)
        self._window = None

    def set_window(self, window: Any) -> None:
        self._window = window

    def _broadcast_busy(self, busy: bool) -> None:
        if not self._window:
            return
        job = json.dumps(self._job)
        try:
            self._window.evaluate_js(
                f"window.onPatchStatusChange && window.onPatchStatusChange({str(busy).lower()}, {job});"
            )
        except Exception:
            pass

    def _on_download_progress(self, data: Dict[str, Any]) -> None:
        with self._lock:
            self._downloads[data["id"]] = dict(data)
        if self._window:
            try:
                js_str = json.dumps(data)
                self._window.evaluate_js(f"window.onDownloadProgress && window.onDownloadProgress({js_str});")
            except Exception:
                pass

    def get_downloads(self) -> List[Dict[str, Any]]:
        with self._lock:
            return list(self._downloads.values())

    def _on_output_log(self, text: str, msg_type: str | None) -> None:
        if msg_type == "clear":
            with self._lock:
                self._logs.clear()
            if self._window:
                try:
                    self._window.evaluate_js("window.onLogReceived && window.onLogReceived({text: '', type: 'clear'});")
                except Exception:
                    pass
            return

        log_entry = {
            "text": text,
            "type": msg_type or "info",
            "timestamp": time.strftime("%H:%M:%S"),
        }
        with self._lock:
            self._logs.append(log_entry)

        if self._window:
            try:
                js_str = json.dumps(log_entry)
                self._window.evaluate_js(f"window.onLogReceived && window.onLogReceived({js_str});")
            except Exception:
                pass

    def start_patch(self) -> Dict[str, Any]:
        if self._is_patching:
            return {"status": "already_running"}

        self._is_patching = True
        self._job = "patch"
        self._broadcast_busy(True)

        def run_patch_thread() -> None:
            timing.reset()
            try:
                patch.patcher()
            finally:
                for line in timing.write_report(os.path.join(base.logs_dir, "timings.log")):
                    output.add_text(line)
                patch_status.invalidate()
                self._is_patching = False
                self._job = ""
                self._broadcast_busy(False)

        threading.Thread(target=run_patch_thread, daemon=True).start()
        return {"status": "started"}

    def start_uninstall(self, remove_everything: bool = False) -> Dict[str, Any]:
        if self._is_patching:
            return {"status": "already_running"}

        self._is_patching = True
        self._job = "uninstall"
        self._broadcast_busy(True)

        def run_uninstall_thread() -> None:
            try:
                if remove_everything:
                    patch.unins.wipe()
                else:
                    patch.unins.uninstall()
            finally:
                patch_status.invalidate()
                self._is_patching = False
                self._job = ""
                self._broadcast_busy(False)

        threading.Thread(target=run_uninstall_thread, daemon=True).start()
        return {"status": "started"}

    def cancel_patch(self) -> Dict[str, Any]:
        if not self._is_patching:
            return {"status": "not_running"}
        if self._job != "patch":
            # Uninstall deletes files; stopping it halfway would leave a worse mess
            # than letting it finish, so the interface does not offer a stop for it.
            return {"status": "not_cancellable"}
        cancel.request()
        output.add_text("&cancelling_terminal", msg_type="warning")
        return {"status": "cancelling"}

    def is_patching(self) -> bool:
        return self._is_patching

    def get_status(self, refresh: bool = False) -> Dict[str, Any]:
        return patch_status.get_status(refresh)

    def get_logs(self) -> List[Dict[str, Any]]:
        with self._lock:
            return list(self._logs)

    def clear_logs(self) -> bool:
        with self._lock:
            self._logs.clear()
        return True
