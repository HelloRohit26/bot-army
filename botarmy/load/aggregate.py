"""Merge per-second buckets (from one or many workers) into live ticks and the final report:
percentiles, per-endpoint table, checks, breaking point, thresholds and verdict."""

from botarmy.load.histogram import Histogram
from botarmy.models import LoadConfig

MIN_WINDOW_REQUESTS = 10
MIN_WINDOW_FAILURES = 3
OPS = {"<": lambda a, b: a < b, "<=": lambda a, b: a <= b, ">": lambda a, b: a > b, ">=": lambda a, b: a >= b}


class Second:
    __slots__ = ("requests", "errors", "fails", "bytes", "iterations", "vus", "hist", "status", "endpoints", "checks")

    def __init__(self):
        self.requests = self.errors = self.fails = self.bytes = self.iterations = self.vus = 0
        self.hist = Histogram()
        self.status: dict[str, int] = {}
        self.endpoints: dict[str, dict] = {}
        self.checks: dict[str, list[int]] = {}


class Aggregator:
    def __init__(self, cfg: LoadConfig):
        self.cfg = cfg
        self.seconds: dict[int, Second] = {}
        self.stop_reason: str | None = None

    def add(self, sec: int, b: dict) -> dict:
        s = self.seconds.get(sec)
        if s is None:
            s = self.seconds[sec] = Second()
        for k in ("requests", "errors", "fails", "bytes", "iterations", "vus"):
            setattr(s, k, getattr(s, k) + b.get(k, 0))
        s.hist.merge(b["hist"])
        for code, n in b.get("status", {}).items():
            s.status[code] = s.status.get(code, 0) + n
        for label, ep in b.get("endpoints", {}).items():
            e = s.endpoints.setdefault(label, {"requests": 0, "errors": 0, "fails": 0, "hist": Histogram()})
            e["requests"] += ep["requests"]
            e["errors"] += ep["errors"]
            e["fails"] += ep["fails"]
            e["hist"].merge(ep["hist"])
        for name, (p, f) in b.get("checks", {}).items():
            pair = s.checks.setdefault(name, [0, 0])
            pair[0] += p
            pair[1] += f
        return self.tick(sec)

    def tick(self, sec: int) -> dict:
        s = self.seconds[sec]
        return {"second": sec, "users": s.vus, "requests": s.requests, "rps": s.requests, "errors": s.errors,
                "server_failures": s.fails, "p50_ms": s.hist.percentile(50), "p95_ms": s.hist.percentile(95),
                "avg_ms": s.hist.avg}

    def should_auto_stop(self) -> str | None:
        a = self.cfg.auto_stop
        if not a.enabled or not self.seconds:
            return None
        last = max(self.seconds)
        if last + 1 < a.sustained_s:
            return None
        # Judge the whole window, not each second: slow failures (e.g. 2 s connection timeouts)
        # can leave single seconds with no finished request at all.
        window = [w for w in (self.seconds.get(s) for s in range(last - a.sustained_s + 1, last + 1)) if w]
        requests = sum(w.requests for w in window)
        fails = sum(w.fails for w in window)
        if requests >= 3 and fails / requests >= a.server_failure_rate:
            return (f"Auto-stopped: over {a.server_failure_rate:.0%} of requests failed on the server side "
                    f"for {a.sustained_s}s (protecting your server).")
        return None

    def summary(self, elapsed: float, users_planned: int, stages: list[dict], scenarios: list[dict]) -> dict:
        cfg = self.cfg
        total = Histogram()
        status: dict[str, int] = {}
        endpoints: dict[str, dict] = {}
        checks: dict[str, list[int]] = {}
        req = err = fails = byts = iters = 0
        timeline = []
        breaking = None
        peak_users = 0
        for sec in sorted(self.seconds):
            s = self.seconds[sec]
            req += s.requests
            err += s.errors
            fails += s.fails
            byts += s.bytes
            iters += s.iterations
            peak_users = max(peak_users, s.vus)
            total.merge(s.hist.to_dict())
            for code, n in s.status.items():
                status[code] = status.get(code, 0) + n
            for label, ep in s.endpoints.items():
                e = endpoints.setdefault(label, {"requests": 0, "errors": 0, "fails": 0, "hist": Histogram()})
                e["requests"] += ep["requests"]
                e["errors"] += ep["errors"]
                e["fails"] += ep["fails"]
                e["hist"].merge(ep["hist"].to_dict())
            for name, (p, f) in s.checks.items():
                pair = checks.setdefault(name, [0, 0])
                pair[0] += p
                pair[1] += f
            p95 = s.hist.percentile(95)
            fail_rate = s.fails / s.requests if s.requests else 0.0
            timeline.append({"second": sec, "users": s.vus, "requests": s.requests, "errors": s.errors,
                             "server_failures": s.fails, "p50_ms": s.hist.percentile(50), "p95_ms": p95,
                             "avg_ms": s.hist.avg})
            # Breaking point: server-side failures (5xx, timeouts, refused) or slowness. 4xx is a bug, not overload.
            # Judged over a rolling 3-second window with enough requests, so one unlucky request in a
            # quiet second (or the shutdown tail, when users are already 0) is not called a breaking point.
            if breaking is None and s.vus > 0:
                window = [self.seconds[x] for x in range(sec - 2, sec + 1) if x in self.seconds]
                w_req = sum(w.requests for w in window)
                w_fails = sum(w.fails for w in window)
                if w_req >= MIN_WINDOW_REQUESTS:
                    w_fail = w_fails / w_req
                    w_hist = Histogram()
                    for w in window:
                        w_hist.merge(w.hist.to_dict())
                    w_p95 = w_hist.percentile(95)
                    failing = w_fail > cfg.breaking_point_failure_rate and w_fails >= MIN_WINDOW_FAILURES
                    if failing or w_p95 > cfg.breaking_point_p95_ms:
                        stable = max([t["users"] for t in timeline[:-3]] or [0])
                        breaking = {"second": sec, "users": s.vus, "server_failure_rate": round(w_fail, 3), "p95_ms": w_p95,
                                    "last_stable_users": stable,
                                    "reason": "server failures" if failing else "slow responses"}
        if breaking is None and self.stop_reason and timeline and not self.stop_reason.startswith("Cancelled"):
            # Auto-stopped before a full window built up: the stop point is the breaking point.
            last = [t for t in timeline if t["requests"]][-3:] or timeline[-1:]
            reqs = sum(t["requests"] for t in last) or 1
            breaking = {"second": last[-1]["second"], "users": max(t["users"] for t in last),
                        "server_failure_rate": round(sum(t["server_failures"] for t in last) / reqs, 3),
                        "p95_ms": max(t["p95_ms"] for t in last), "last_stable_users": 0, "reason": "server failures"}

        elapsed = max(elapsed, 1e-6)
        check_total = sum(p + f for p, f in checks.values())
        metrics = {
            "p50_ms": total.percentile(50), "p95_ms": total.percentile(95), "p99_ms": total.percentile(99),
            "avg_ms": total.avg, "max_ms": round(total.max, 1),
            "error_rate": round(err / req, 4) if req else 0.0,
            "server_failure_rate": round(fails / req, 4) if req else 0.0,
            "rps": round(req / elapsed, 1),
            "check_pass_rate": round(sum(p for p, _ in checks.values()) / check_total, 4) if check_total else None,
        }
        thresholds = []
        for t in cfg.thresholds:
            actual = metrics.get(t.metric)
            passed = actual is not None and OPS[t.op](actual, t.value)
            thresholds.append({"metric": t.metric, "op": t.op, "value": t.value, "actual": actual, "passed": passed})
        verdict = "passed" if all(t["passed"] for t in thresholds) else "failed"
        if self.stop_reason and verdict == "passed" and thresholds:
            verdict = "failed"
        ep_rows = []
        for label, e in sorted(endpoints.items()):
            h = e["hist"]
            ep_rows.append({"name": label, "requests": e["requests"], "errors": e["errors"], "server_failures": e["fails"],
                            "error_rate": round(e["errors"] / e["requests"], 4) if e["requests"] else 0,
                            "rps": round(e["requests"] / elapsed, 1), "avg_ms": h.avg, "p50_ms": h.percentile(50),
                            "p95_ms": h.percentile(95), "p99_ms": h.percentile(99), "max_ms": round(h.max, 1)})
        check_rows = [{"name": k, "passed": p, "failed": f, "pass_rate": round(p / (p + f), 4) if p + f else None}
                      for k, (p, f) in sorted(checks.items())]
        return {
            "kind": "load",
            "headline": {"peak_users": peak_users, "rps": metrics["rps"], "p95_ms": metrics["p95_ms"],
                         "error_rate": metrics["error_rate"], "verdict": verdict if thresholds else None,
                         "breaking_point_users": breaking["users"] if breaking else None},
            "target": cfg.url, "pattern": cfg.pattern, "users_planned": users_planned, "peak_users": peak_users,
            "workers": cfg.workers, "duration_s": round(elapsed, 1), "stages": stages,
            "scenarios": [{"name": s["name"], "weight": s.get("weight", 1), "steps": len(s["steps"])} for s in scenarios],
            "total_requests": req, "iterations": iters, "bytes_received": byts,
            "error_count": err, "server_failure_count": fails, "metrics": metrics,
            "status_counts": dict(sorted(status.items())), "endpoints": ep_rows, "checks": check_rows,
            "thresholds": thresholds, "verdict": verdict if thresholds else None,
            "breaking_point": breaking, "stopped_early": self.stop_reason, "timeline": timeline,
        }
