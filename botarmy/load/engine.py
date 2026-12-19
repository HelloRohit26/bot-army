"""The virtual-user engine. Runs inside one process (the main one, or a worker).

A controller adds or removes virtual users (VUs) every 200 ms to follow the stages.
Each VU picks a scenario by weight and walks its steps: render templates, send the
request, run checks, extract variables, think, repeat. Results go into per-second
buckets that are handed to `on_bucket` once that second is over.
"""

import asyncio
import json
import random
import time

import httpx

from botarmy.config import BOT_HEADER, BOT_UA_TAG
from botarmy.load.histogram import Histogram
from botarmy.load.plan import VAR_RE, extract, render, run_checks, target_at, total_duration, worker_share


class SharedTransport(httpx.AsyncBaseTransport):
    """One connection pool shared by all VUs; each VU still has its own cookies."""

    def __init__(self, inner: httpx.AsyncHTTPTransport):
        self.inner = inner

    async def handle_async_request(self, request):
        return await self.inner.handle_async_request(request)

    async def aclose(self):
        pass


class Bucket:
    __slots__ = ("requests", "errors", "fails", "bytes", "iterations", "vus", "hist", "status", "endpoints", "checks")

    def __init__(self):
        self.requests = self.errors = self.fails = self.bytes = self.iterations = self.vus = 0
        self.hist = Histogram()
        self.status: dict[str, int] = {}
        self.endpoints: dict[str, dict] = {}
        self.checks: dict[str, list[int]] = {}

    def record(self, label: str, ms: float, status: str, ok: bool, fail: bool, size: int) -> None:
        self.requests += 1
        self.errors += 0 if ok else 1
        self.fails += 1 if fail else 0
        self.bytes += size
        self.hist.add(ms)
        self.status[status] = self.status.get(status, 0) + 1
        ep = self.endpoints.get(label)
        if ep is None:
            ep = self.endpoints[label] = {"requests": 0, "errors": 0, "fails": 0, "hist": Histogram()}
        ep["requests"] += 1
        ep["errors"] += 0 if ok else 1
        ep["fails"] += 1 if fail else 0
        ep["hist"].add(ms)

    def to_dict(self) -> dict:
        return {"requests": self.requests, "errors": self.errors, "fails": self.fails, "bytes": self.bytes,
                "iterations": self.iterations, "vus": self.vus, "hist": self.hist.to_dict(), "status": self.status,
                "endpoints": {k: {**{kk: vv for kk, vv in v.items() if kk != "hist"}, "hist": v["hist"].to_dict()}
                              for k, v in self.endpoints.items()},
                "checks": self.checks}


class VU:
    __slots__ = ("id", "stop", "task")

    def __init__(self, vu_id: int):
        self.id = vu_id
        self.stop = asyncio.Event()
        self.task: asyncio.Task | None = None


class LoadEngine:
    def __init__(self, plan: dict, on_bucket, should_stop=lambda: False, worker_index: int = 0, workers: int = 1):
        self.plan = plan
        self.on_bucket = on_bucket
        self.should_stop = should_stop
        self.worker_index = worker_index
        self.workers = workers
        self.buckets: dict[int, Bucket] = {}
        self.started = 0.0
        self.vus: list[VU] = []
        self._next_vu = worker_index  # VU ids are unique across workers
        scen = plan["scenarios"]
        self.weights = [s.get("weight", 1) for s in scen]
        self.rng = random.Random()
        self.needs = [self._needs(s) for s in scen]

    @staticmethod
    def _needs(scenario: dict) -> list[set[str]]:
        """For every step: the values it uses that an earlier step has to fetch, e.g. a login token."""
        out, fetched = [], set()
        for step in scenario["steps"]:
            out.append(set(VAR_RE.findall(json.dumps(step))) & fetched)
            fetched |= {r["var"] for r in step.get("extract") or []}
        return out

    def _bucket(self) -> Bucket:
        sec = int(time.perf_counter() - self.started)
        b = self.buckets.get(sec)
        if b is None:
            b = self.buckets[sec] = Bucket()
        return b

    def _flush(self, final: bool = False) -> None:
        current = int(time.perf_counter() - self.started)
        for sec in sorted(self.buckets):
            if final or sec < current:
                self.on_bucket(sec, self.buckets.pop(sec).to_dict())

    async def run(self) -> None:
        stages = self.plan["stages"]
        duration = total_duration(stages)
        peak = max((s["users"] for s in stages), default=1)
        my_peak = max(1, worker_share(peak, self.worker_index, self.workers))
        limits = httpx.Limits(max_connections=min(my_peak, 1000), max_keepalive_connections=min(my_peak, 1000))
        self.transport = SharedTransport(httpx.AsyncHTTPTransport(limits=limits, retries=0))
        self.started = time.perf_counter()
        try:
            while True:
                t = time.perf_counter() - self.started
                if t >= duration or self.should_stop():
                    break
                target = worker_share(round(target_at(stages, t)), self.worker_index, self.workers)
                live = [v for v in self.vus if not v.stop.is_set()]
                if len(live) < target:
                    for _ in range(target - len(live)):
                        self._spawn()
                elif len(live) > target:
                    for v in live[target:]:
                        v.stop.set()
                self.vus = [v for v in self.vus if v.task and not v.task.done()]
                b = self._bucket()
                b.vus = max(b.vus, sum(1 for v in self.vus if not v.stop.is_set()))
                self._flush()
                await asyncio.sleep(0.2)
        finally:
            for v in self.vus:
                v.stop.set()
            tasks = [v.task for v in self.vus if v.task]
            if tasks:
                _, pending = await asyncio.wait(tasks, timeout=3)
                for p in pending:
                    p.cancel()
                await asyncio.gather(*pending, return_exceptions=True)
            await self.transport.inner.aclose()
            self._flush(final=True)

    def _spawn(self) -> None:
        vu = VU(self._next_vu)
        self._next_vu += self.workers
        vu.task = asyncio.create_task(self._vu_loop(vu))
        self.vus.append(vu)

    async def _vu_loop(self, vu: VU) -> None:
        plan = self.plan
        rows = plan.get("data_rows") or []
        own: dict = dict(rows[vu.id % len(rows)]) if rows else {}
        own["vu"] = str(vu.id)
        headers = {"User-Agent": BOT_UA_TAG, BOT_HEADER: plan["run_id"], **plan.get("headers", {})}
        client = httpx.AsyncClient(transport=self.transport, base_url=plan["base_url"], headers=headers,
                                   timeout=plan["timeout_s"], follow_redirects=plan.get("follow_redirects", True))
        iteration = 0
        try:
            while not vu.stop.is_set():
                which = self.rng.choices(range(len(plan["scenarios"])), weights=self.weights)[0]
                scenario = plan["scenarios"][which]
                iteration += 1
                vars = {**own, "iter": str(iteration)}  # nothing is kept from the last visit
                for step, needs in zip(scenario["steps"], self.needs[which]):
                    if vu.stop.is_set():
                        break
                    if not needs <= vars.keys():
                        break  # could not log in: a person would not go on to their orders either
                    await self._do_step(client, step, vars)
                    lo = step.get("think_min_s") if step.get("think_min_s") is not None else scenario.get("think_min_s", 0.5)
                    hi = step.get("think_max_s") if step.get("think_max_s") is not None else scenario.get("think_max_s", 2.0)
                    think = self.rng.uniform(lo, max(lo, hi))
                    if think > 0:
                        try:
                            await asyncio.wait_for(vu.stop.wait(), timeout=think)
                        except asyncio.TimeoutError:
                            pass
                else:
                    self._bucket().iterations += 1
        finally:
            await client.aclose()

    async def _do_step(self, client: httpx.AsyncClient, step: dict, vars: dict) -> None:
        label = step.get("name") or f"{step.get('method', 'GET')} {step.get('path', '/')}"
        kwargs: dict = {"headers": render(step.get("headers") or {}, vars), "params": render(step.get("query") or {}, vars)}
        if step.get("json_body") is not None:
            kwargs["json"] = render(step["json_body"], vars)
        elif step.get("form") is not None:
            kwargs["data"] = render(step["form"], vars)
        elif step.get("body") is not None:
            kwargs["content"] = render(step["body"], vars)
        t0 = time.perf_counter()
        resp = None
        try:
            resp = await client.request(step.get("method", "GET"), render(step.get("path", "/"), vars), **kwargs)
            ms = (time.perf_counter() - t0) * 1000
            code = resp.status_code
            self._bucket().record(label, ms, str(code), code < 400, code >= 500, len(resp.content))
        except httpx.TimeoutException:
            ms = (time.perf_counter() - t0) * 1000
            self._bucket().record(label, ms, "timeout", False, True, 0)
        except (httpx.LocalProtocolError, httpx.UnsupportedProtocol, httpx.InvalidURL):
            # Our own request was malformed and never left: an error in the test, not a failing server.
            ms = (time.perf_counter() - t0) * 1000
            self._bucket().record(label, ms, "not sent", False, False, 0)
        except httpx.HTTPError as e:
            ms = (time.perf_counter() - t0) * 1000
            self._bucket().record(label, ms, type(e).__name__, False, True, 0)
        if step.get("checks"):
            checks = self._bucket().checks
            for name, ok in run_checks(step["checks"], resp, ms):
                key = f"{label}: {name}"
                pair = checks.setdefault(key, [0, 0])
                pair[0 if ok else 1] += 1
        if step.get("extract"):
            extract(step["extract"], resp, vars)
            checks = self._bucket().checks
            for rule in step["extract"]:
                pair = checks.setdefault(f"{label}: got {rule['var']}", [0, 0])
                pair[0 if rule["var"] in vars else 1] += 1
