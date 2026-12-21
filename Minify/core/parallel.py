"""Small wrapper around `ThreadPoolExecutor.map` that does not lose exceptions.

`Executor.map` hands back a lazy iterator: a worker that raises only raises when its
result is read. Every bare `executor.map(...)` in the patcher therefore swallowed the
failure and carried on with a half-finished build folder. This maps the same way, but
reads every result and writes the failure to the warnings log, which is what the
"Minify encountered errors" line at the end of a run is about.
"""

import os
from concurrent.futures import ThreadPoolExecutor
from typing import Callable, Iterable

from core import log


# Handing over one future per item is what this used to do, and for the work that matters
# most it cost more than the work: blanking a directory copies a file of a few hundred
# bytes, thousands of times, and every copy paid for a future, a lock and a round trip
# through the GIL. Items go over in chunks instead - enough chunks per worker to keep the
# pool busy, and one submission per chunk.
MIN_CHUNKS_PER_WORKER = 8


def run_parallel(function: Callable, items: Iterable, what: str, workers: int | None = None) -> None:
    def guarded(item):
        try:
            function(item)
        except Exception:
            log.write_warning(f"{what} failed for {item}")

    work = list(items)
    if not work:
        return

    workers = workers or min(32, (os.cpu_count() or 1) + 4)
    # Two items used to run on the calling thread to save the pool. That is right for a
    # pair of copies and wrong for the calls that matter here: the remap hands over two
    # Source2Viewer decompiles, a second each, and they ran one after the other.
    chunk_size = max(1, len(work) // (workers * MIN_CHUNKS_PER_WORKER))

    chunks = [work[index : index + chunk_size] for index in range(0, len(work), chunk_size)]
    with ThreadPoolExecutor(max_workers=workers) as executor:
        list(executor.map(lambda chunk: [guarded(item) for item in chunk], chunks))
