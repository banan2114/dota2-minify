import re

from core import base

_RESOURCECOMPILER_SUMMARY = re.compile(
    rb"(?im)^\s*(?:[A-Z][A-Z ]*:\s*)?\d+\s+compiled,\s*(\d+)\s+failed,\s*\d+\s+skipped(?:,\s*[^\r\n]*)?\s*$"
)
_S2V_FAILURE = re.compile(rb"(?im)^\s*(\d+)\s+file\(s\)\s+failed to process\.\s*$")

# Where a tool explains itself: the last lines it wrote before giving up.
_TAIL_LINES = 12
_TAIL_LENGTH = 1200


def _tail(output: bytes) -> str:
    """The end of a tool's combined output, as a sentence a crashlog can carry.

    A failed compile used to say only "see the log", and the log is a file the person
    reading the crashlog does not have. Its last lines say what went wrong.
    """
    if not output:
        return ""
    text = output.decode("utf-8", "replace") if isinstance(output, bytes) else str(output)
    lines = [" ".join(line.split()) for line in text.splitlines() if line.strip()]
    if not lines:
        return ""
    tail = " | ".join(lines[-_TAIL_LINES:])
    if len(tail) > _TAIL_LENGTH:
        tail = "..." + tail[-_TAIL_LENGTH:]
    return f' It said: "{tail}".'


def resourcecompiler(returncode: int, output: bytes) -> None:
    if returncode != 0:
        raise RuntimeError(
            f"resourcecompiler exited with code {returncode}.{_tail(output)} See {base.log_rescomp} for details."
        )

    summary = _RESOURCECOMPILER_SUMMARY.search(output)
    if summary is None:
        raise RuntimeError(
            f"resourcecompiler did not report a compilation summary.{_tail(output)} See {base.log_rescomp}."
        )

    failed = int(summary.group(1))
    if failed:
        raise RuntimeError(
            f"resourcecompiler failed to compile {failed} resource(s).{_tail(output)} See {base.log_rescomp} for details."
        )


def source2viewer(returncode: int, output: bytes) -> None:
    if returncode != 0:
        raise RuntimeError(
            f"Source2Viewer exited with code {returncode}.{_tail(output)} See {base.log_s2v} for details."
        )

    failure = _S2V_FAILURE.search(output)
    if failure and int(failure.group(1)):
        raise RuntimeError(
            f"Source2Viewer failed to decompile {failure.group(1).decode()} file(s). See {base.log_s2v} for details."
        )
