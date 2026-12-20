"""Small wrapper around `ThreadPoolExecutor.map` that does not lose exceptions.

`Executor.map` hands back a lazy iterator: a worker that raises only raises when its
result is read. Every bare `executor.map(...)` in the patcher therefore swallowed the
failure and carried on with a half-finished build folder. This maps the same way, but
reads every result and writes the failure to the warnings log, which is what the
"Minify encountered errors" line at the end of a run is about.
"""

from concurrent.futures import ThreadPoolExecutor
from typing import Callable, Iterable

from core import log


def run_parallel(function: Callable, items: Iterable, what: str) -> None:
    def guarded(item):
        try:
            function(item)
        except Exception:
            log.write_warning(f"{what} failed for {item}")

    with ThreadPoolExecutor() as executor:
        list(executor.map(guarded, items))
