"""Load-test building blocks: traffic patterns (stages), templates, checks and extraction."""

import json
import random
import re
import time
import uuid

import httpx

from botarmy.models import Check, Extract, LoadConfig, Scenario, Stage

# ------------------------------------------------------------------ traffic patterns


def stages_for(cfg: LoadConfig) -> list[Stage]:
    d, u = cfg.duration_s, cfg.users
    r = min(cfg.ramp_s, d)
    if cfg.pattern == "custom":
        if not cfg.stages:
            raise ValueError("pattern 'custom' needs at least one stage")
        return cfg.stages
    if cfg.pattern in ("ramp", "soak"):
        # ramp_s = 0 means "everyone at once": a near-instant first stage, then hold.
        r = max(r, min(0.01, d / 2))
        stages = [Stage(duration_s=r, users=u)]
        if d - r > 0:
            stages.append(Stage(duration_s=d - r, users=u))
        return stages
    if cfg.pattern == "spike":
        base = max(1, u // 10)
        jump = max(1.0, d * 0.05)
        return [Stage(duration_s=d * 0.15, users=base), Stage(duration_s=jump, users=u),
                Stage(duration_s=d * 0.3, users=u), Stage(duration_s=jump, users=base),
                Stage(duration_s=max(1.0, d - d * 0.45 - 2 * jump), users=base)]
    if cfg.pattern == "stress":
        out = []
        for k in range(1, 6):
            level = max(1, round(u * k / 5))
            out += [Stage(duration_s=d / 10, users=level), Stage(duration_s=d / 10, users=level)]
        return out
    raise ValueError(f"unknown pattern {cfg.pattern}")


def total_duration(stages: list[dict]) -> float:
    return sum(s["duration_s"] for s in stages)


def target_at(stages: list[dict], t: float) -> float:
    """Users wanted at second t: linear move from the previous level to each stage's level."""
    prev, elapsed = 0.0, 0.0
    for s in stages:
        if t < elapsed + s["duration_s"]:
            frac = (t - elapsed) / s["duration_s"]
            return prev + (s["users"] - prev) * frac
        prev, elapsed = s["users"], elapsed + s["duration_s"]
    return prev


def worker_share(total: int, index: int, workers: int) -> int:
    """How many of `total` users worker `index` runs (spread as evenly as possible)."""
    return total // workers + (1 if index < total % workers else 0)


# ------------------------------------------------------------------ templates

VAR_RE = re.compile(r"\{\{\s*([\w.]+)\s*\}\}")


def _builtin(name: str, vars: dict):
    if name == "uuid":
        return uuid.uuid4().hex
    if name == "random_int":
        return str(random.randint(1, 1_000_000))
    if name == "timestamp":
        return str(int(time.time() * 1000))
    if name == "random_email":
        return f"loadtest+{uuid.uuid4().hex[:10]}@example.com"
    return vars.get(name, "")


def render(value, vars: dict):
    if isinstance(value, str):
        return VAR_RE.sub(lambda m: str(_builtin(m.group(1), vars)), value)
    if isinstance(value, dict):
        return {k: render(v, vars) for k, v in value.items()}
    if isinstance(value, list):
        return [render(v, vars) for v in value]
    return value


# ------------------------------------------------------------------ json path, checks, extraction


def json_path(data, path: str):
    cur = data
    for part in [p for p in path.split(".") if p]:
        if isinstance(cur, list):
            try:
                cur = cur[int(part)]
            except (ValueError, IndexError):
                return None
        elif isinstance(cur, dict):
            if part not in cur:
                return None
            cur = cur[part]
        else:
            return None
    return cur


def _json(resp: httpx.Response):
    try:
        return resp.json()
    except (json.JSONDecodeError, UnicodeDecodeError, ValueError):
        return None


def run_checks(checks: list[dict], resp: httpx.Response | None, latency_ms: float) -> list[tuple[str, bool]]:
    out = []
    for c in checks:
        t, v = c["type"], c.get("value")
        name = f"{t}={v}" if v is not None else t
        if resp is None:
            out.append((name, t == "max_latency_ms" and latency_ms <= float(v)))
            continue
        if t == "status":
            ok = resp.status_code in (v if isinstance(v, list) else [int(v)])
        elif t == "status_below":
            ok = resp.status_code < int(v)
        elif t == "body_contains":
            ok = str(v) in resp.text
        elif t == "body_not_contains":
            ok = str(v) not in resp.text
        elif t == "max_latency_ms":
            ok = latency_ms <= float(v)
        elif t == "json_path_exists":
            ok = json_path(_json(resp), str(v)) is not None
        elif t == "header_exists":
            ok = str(v).lower() in {k.lower() for k in resp.headers}
        else:
            ok = False
        out.append((name, ok))
    return out


def extract(rules: list[dict], resp: httpx.Response | None, vars: dict) -> None:
    if resp is None:
        return
    for r in rules:
        src, path = r.get("source", "json"), r.get("path", "")
        value = None
        if src == "json":
            value = json_path(_json(resp), path)
        elif src == "regex":
            m = re.search(path, resp.text)
            value = (m.group(1) if m.groups() else m.group(0)) if m else None
        elif src == "header":
            value = resp.headers.get(path)
        elif src == "cookie":
            value = resp.cookies.get(path)
        if value is not None:
            vars[r["var"]] = value if isinstance(value, str) else json.dumps(value)


# ------------------------------------------------------------------ plan


def build_plan(cfg: LoadConfig, scenarios: list[Scenario], run_id: str) -> dict:
    """A plain, picklable description of the test (sent to worker processes)."""
    if not scenarios:
        paths = cfg.paths or ["/"]
        scenarios = [Scenario(name="pages", steps=[{"path": p} for p in paths])]
    return {
        "run_id": run_id,
        "base_url": cfg.url.rstrip("/"),
        "scenarios": [s.model_dump() for s in scenarios],
        "stages": [s.model_dump() for s in stages_for(cfg)],
        "timeout_s": cfg.timeout_s,
        "data_rows": cfg.data_rows,
        "follow_redirects": cfg.follow_redirects,
    }


__all__ = ["stages_for", "target_at", "total_duration", "worker_share", "render", "run_checks", "extract",
           "json_path", "build_plan", "Check", "Extract"]
