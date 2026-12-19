"""Run a load test: in-process for small tests, or across worker processes for big ones.

Python runs one CPU core per process, so above a few thousand users the main process
becomes the bottleneck. With workers=N, N processes generate load in parallel and
stream their per-second buckets back here.
"""

import asyncio
import multiprocessing as mp
import queue as queue_mod
import time

from botarmy.load.aggregate import Aggregator
from botarmy.load.engine import LoadEngine
from botarmy.load.plan import build_plan
from botarmy.models import LoadConfig, Scenario
from botarmy.netutil import direct_local_url
from botarmy.runs.context import RunContext


def _worker_main(plan: dict, index: int, workers: int, q, stop) -> None:
    """Entry point of a worker process (must be top-level so it can be started with spawn)."""
    async def main():
        engine = LoadEngine(plan, on_bucket=lambda sec, b: q.put(("bucket", index, sec, b)),
                            should_stop=stop.is_set, worker_index=index, workers=workers)
        await engine.run()
    try:
        asyncio.run(main())
        q.put(("done", index, None, None))
    except Exception as e:  # report instead of dying silently
        q.put(("error", index, None, f"{type(e).__name__}: {e}"))


def resolve_scenarios(ctx: RunContext, cfg: LoadConfig) -> list[Scenario]:
    scenarios = list(cfg.scenarios)
    for sid in cfg.scenario_ids:
        doc = ctx.store.get("scenarios", sid) if ctx.store else None
        if not doc:
            raise ValueError(f"Unknown scenario id: {sid}")
        scenarios.append(Scenario(**doc))
    return scenarios


async def run_load(ctx: RunContext, cfg: LoadConfig) -> dict:
    plan = build_plan(cfg, resolve_scenarios(ctx, cfg), ctx.run_id)
    plan["base_url"], plan["headers"] = await direct_local_url(plan["base_url"])
    agg = Aggregator(cfg)
    peak = max(s["users"] for s in plan["stages"])
    ctx.emit("run_info", {"users": peak, "workers": cfg.workers, "stages": plan["stages"],
                          "scenarios": [s["name"] for s in plan["scenarios"]]})

    def on_bucket(sec: int, b: dict) -> None:
        tick = agg.add(sec, b)
        ctx.emit("metrics", tick)
        if not agg.stop_reason:
            agg.stop_reason = agg.should_auto_stop()
            if agg.stop_reason:
                ctx.emit("auto_stop", {"reason": agg.stop_reason})

    def should_stop() -> bool:
        return ctx.cancelled.is_set() or bool(agg.stop_reason)

    started = time.perf_counter()
    if cfg.workers <= 1:
        await LoadEngine(plan, on_bucket, should_stop).run()
    else:
        spawn = mp.get_context("spawn")
        q = spawn.Queue()
        stop = spawn.Event()
        procs = [spawn.Process(target=_worker_main, args=(plan, i, cfg.workers, q, stop), daemon=True)
                 for i in range(cfg.workers)]
        for p in procs:
            p.start()
        running = set(range(cfg.workers))
        errors = []
        while running:
            try:
                kind, idx, sec, payload = await asyncio.to_thread(q.get, True, 0.5)
            except queue_mod.Empty:
                kind = None
            if kind == "bucket":
                on_bucket(sec, payload)
            elif kind in ("done", "error"):
                running.discard(idx)
                if kind == "error":
                    errors.append(payload)
            if should_stop():
                stop.set()
            if kind is None and not any(p.is_alive() for p in procs):
                break
        for p in procs:
            p.join(timeout=5)
            if p.is_alive():
                p.terminate()
        if errors:
            ctx.emit("worker_errors", {"errors": errors})
            if len(errors) == cfg.workers:
                raise RuntimeError("All load workers failed: " + errors[0])

    elapsed = time.perf_counter() - started
    if ctx.cancelled.is_set() and not agg.stop_reason:
        agg.stop_reason = "Cancelled by user."
    return agg.summary(elapsed, peak, plan["stages"], plan["scenarios"])


def scenarios_from_journeys(journeys: list[list[str]], max_scenarios: int = 10) -> list[Scenario]:
    """Smart-bot journeys -> load scenarios (most common journeys first)."""
    counts: dict[tuple, int] = {}
    for j in journeys:
        counts[tuple(j)] = counts.get(tuple(j), 0) + 1
    top = sorted(counts.items(), key=lambda kv: -kv[1])[:max_scenarios]
    return [Scenario(name=f"journey {i + 1}: " + " > ".join(path[:4]) + (" ..." if len(path) > 4 else ""),
                     weight=n, steps=[{"path": p, "checks": [{"type": "status_below", "value": 500}]} for p in path])
            for i, (path, n) in enumerate(top)]
