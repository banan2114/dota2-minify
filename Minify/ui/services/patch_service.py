import json
import os
import threading
import time
from typing import Any, Callable, Dict, List

import patch
from core import base, cancel, output, steps, timing
from patch import status as patch_status

PATCH_JOB = "patch"
UNINSTALL_JOB = "uninstall"


class PatchService:
    """Runs the long jobs off the UI thread and reports them to the window.

    Only one job runs at a time. The window is told which job it is, so it can decide
    whether a stop button makes sense: a patch can be stopped, an uninstall cannot.
    """

    def __init__(self) -> None:
        self._window: Any = None
        self._job: str = ""
        self._logs: List[Dict[str, Any]] = []
        self._downloads: Dict[str, Dict[str, Any]] = {}
        self._lock = threading.Lock()

        output.register_listener(self._on_output_log)
        output.register_download_listener(self._on_download_progress)
        output.register_step_listener(self._on_steps)

    def close(self) -> None:
        output.unregister_listener(self._on_output_log)
        output.unregister_download_listener(self._on_download_progress)
        output.unregister_step_listener(self._on_steps)
        self._window = None

    def set_window(self, window: Any) -> None:
        self._window = window

    def _eval_js(self, script: str) -> None:
        """Call into the window, which may already be gone: that is not an error here."""
        window = self._window
        if not window:
            return
        try:
            window.evaluate_js(script)
        except Exception:
            pass

    def _broadcast_busy(self, busy: bool, job: str) -> None:
        self._eval_js(
            f"window.onPatchStatusChange && window.onPatchStatusChange({str(busy).lower()}, {json.dumps(job)});"
        )

    def _on_download_progress(self, data: Dict[str, Any]) -> None:
        with self._lock:
            self._downloads[data["id"]] = dict(data)
        self._eval_js(f"window.onDownloadProgress && window.onDownloadProgress({json.dumps(data)});")

    def _on_steps(self, data: List[Dict[str, Any]]) -> None:
        self._eval_js(f"window.onPatchSteps && window.onPatchSteps({json.dumps(data)});")

    def get_steps(self) -> List[Dict[str, Any]]:
        """Live view of the step list: the window polls this when it cannot be pushed to."""
        return steps.snapshot()

    def get_downloads(self) -> List[Dict[str, Any]]:
        with self._lock:
            return list(self._downloads.values())

    def _on_output_log(self, text: str, msg_type: str | None) -> None:
        if msg_type == "clear":
            with self._lock:
                self._logs.clear()
            self._eval_js("window.onLogReceived && window.onLogReceived({text: '', type: 'clear'});")
            return

        log_entry = {
            "text": text,
            "type": msg_type or "info",
            "timestamp": time.strftime("%H:%M:%S"),
        }
        with self._lock:
            self._logs.append(log_entry)

        self._eval_js(f"window.onLogReceived && window.onLogReceived({json.dumps(log_entry)});")

    def _start_job(self, job: str, work: Callable[[], None], write_timings: bool = False) -> Dict[str, Any]:
        with self._lock:
            if self._job:
                return {"status": "already_running"}
            self._job = job
        self._broadcast_busy(True, job)

        def run() -> None:
            if write_timings:
                timing.reset()
            try:
                work()
            finally:
                if job == PATCH_JOB:
                    # The run is over, however it ended: a step still marked running
                    # would leave the window spinning on it forever.
                    steps.finish()
                if write_timings:
                    for line in timing.write_report(os.path.join(base.logs_dir, "timings.log")):
                        output.add_text(line)
                patch_status.invalidate()
                with self._lock:
                    self._job = ""
                self._broadcast_busy(False, job)

        threading.Thread(target=run, daemon=True).start()
        return {"status": "started"}

    def start_patch(self) -> Dict[str, Any]:
        return self._start_job(PATCH_JOB, patch.patcher, write_timings=True)

    def start_uninstall(self, remove_everything: bool = False) -> Dict[str, Any]:
        target = patch.unins.wipe if remove_everything else patch.unins.uninstall
        return self._start_job(UNINSTALL_JOB, target)

    def cancel_patch(self) -> Dict[str, Any]:
        with self._lock:
            job = self._job
        if not job:
            return {"status": "not_running"}
        if job != PATCH_JOB:
            # Uninstall deletes files; stopping it halfway would leave a worse mess
            # than letting it finish, so the interface does not offer a stop for it.
            return {"status": "not_cancellable"}
        cancel.request()
        output.add_text("&cancelling_terminal", msg_type="warning")
        return {"status": "cancelling"}

    def is_patching(self) -> bool:
        with self._lock:
            return bool(self._job)

    def get_status(self, refresh: bool = False) -> Dict[str, Any]:
        return patch_status.get_status(refresh)

    def get_logs(self) -> List[Dict[str, Any]]:
        with self._lock:
            return list(self._logs)

    def clear_logs(self) -> bool:
        with self._lock:
            self._logs.clear()
        return True
