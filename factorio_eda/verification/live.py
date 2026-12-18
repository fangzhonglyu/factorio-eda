"""Follow a running Factorio benchmark's private, append-only measurement file."""

import json
from concurrent.futures import ThreadPoolExecutor, wait


def benchmark(game, archive, ticks, on_sample=None):
    args = ("--benchmark", str(archive), "--benchmark-ticks", str(ticks))
    if on_sample is None:
        return game.run(*args)
    path = game.path / "script-output/progress.jsonl"
    offset = 0
    with ThreadPoolExecutor(max_workers=1) as executor:
        worker = executor.submit(game.run, *args)
        while True:
            wait([worker], timeout=0.1)
            finished = worker.done()
            if path.is_file():
                with path.open("rb") as stream:
                    stream.seek(offset)
                    for line in stream:
                        if not line.endswith(b"\n"):
                            break
                        on_sample(json.loads(line))
                        offset += len(line)
            if finished:
                return worker.result()
