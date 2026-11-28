"""Lightweight build progress / timing reporter (Phase 3 correction D).

    with stage("power-flow scenarios"):        ->  [ 2/8] power-flow scenarios ...
        ...                                         [ 2/8] power-flow scenarios done in 12.3 s
    step("scenario S2 (3/10)")                  ->        - scenario S2 (3/10)   (only with --verbose)

Timings are wall-clock (time.perf_counter). They are written to
<out>/outputs/build_timing.json by udp.build so slow stages can be identified.
"""
from __future__ import annotations

import contextlib
import time

VERBOSE = False
TOTAL = 0
_n = 0
TIMES: list[dict] = []


def reset(total: int, verbose: bool = False):
    global TOTAL, _n, VERBOSE
    TOTAL, _n, VERBOSE = total, 0, verbose
    TIMES.clear()


def step(msg: str, force: bool = False):
    if VERBOSE or force:
        print(f"        - {msg}", flush=True)


@contextlib.contextmanager
def stage(name: str):
    global _n
    _n += 1
    tag = f"[{_n:>2}/{TOTAL}]" if TOTAL else "[  ]"
    print(f"{tag} {name} ...", flush=True)
    t0 = time.perf_counter()
    try:
        yield
    except BaseException as e:
        dt = time.perf_counter() - t0
        TIMES.append({"stage": name, "seconds": round(dt, 2), "status": "FAILED"})
        print(f"{tag} {name} FAILED after {dt:.1f} s: {type(e).__name__}: {e}", flush=True)
        raise
    dt = time.perf_counter() - t0
    TIMES.append({"stage": name, "seconds": round(dt, 2), "status": "ok"})
    print(f"{tag} {name} done in {dt:.1f} s", flush=True)
