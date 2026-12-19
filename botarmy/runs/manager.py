"""Starts, tracks and cancels runs. Validates configs, enforces limits and target safety,
writes reports when a run ends, and fires webhooks."""

import asyncio
import shutil
import time

from botarmy import config
from botarmy.brains import key_configured
from botarmy.db import Store, new_id
from botarmy.events import EventBus
from botarmy.models import CONFIG_MODELS, BrainConfig, ChatEvalConfig, ExploreConfig, HybridConfig, LoadConfig
from botarmy.reports import write_reports
from botarmy.runs.context import RunContext
from botarmy.runs.notify import send_webhooks
from botarmy.safety import require_allowed

FINAL = {"completed", "failed", "cancelled"}


class LimitError(ValueError):
    pass


def check_limits(kind: str, cfg) -> None:
    L = config.HARD_LIMITS
    explore = cfg.explore if kind == "hybrid" else cfg if kind == "explore" else None
    load = cfg.load if kind == "hybrid" else cfg if kind == "load" else None
    if explore:
        if explore.bots > L["max_smart_bots"]:
            raise LimitError(f"At most {L['max_smart_bots']} smart bots per run.")
        if explore.parallel > L["max_parallel_browsers"]:
            raise LimitError(f"At most {L['max_parallel_browsers']} browsers at once.")
        if explore.max_steps > L["max_steps"]:
            raise LimitError(f"At most {L['max_steps']} steps per bot.")
    if load:
        peak = max([load.users] + [s.users for s in load.stages])
        if peak > L["max_load_users"]:
            raise LimitError(f"At most {L['max_load_users']} virtual users.")
        if load.workers > L["max_load_workers"]:
            raise LimitError(f"At most {L['max_load_workers']} workers.")
        total = sum(s.duration_s for s in load.stages) if load.pattern == "custom" else load.duration_s
        if total > L["max_load_duration_s"]:
            raise LimitError("Load test too long (max 6 hours).")
    if kind == "chat_eval" and len(cfg.cases) * cfg.personas_per_case > L["max_chat_cases"]:
        raise LimitError(f"At most {L['max_chat_cases']} conversations per run.")


def brains_of(kind: str, cfg) -> list[BrainConfig]:
    if kind == "explore":
        return [cfg.brain]
    if kind == "hybrid":
        return [cfg.explore.brain]
    if kind == "chat_eval":
        return [cfg.brain] + ([cfg.judge] if cfg.judge else [])
    return []


def urls_of(kind: str, cfg) -> list[str]:
    if kind == "hybrid":
        return [cfg.explore.url, cfg.load.url]
    if kind == "chat_eval":
        return [cfg.endpoint.url]
    return [cfg.url]


class RunManager:
    def __init__(self, store: Store, bus: EventBus):
        self.store = store
        self.bus = bus
        self.tasks: dict[str, asyncio.Task] = {}
        self.cancels: dict[str, asyncio.Event] = {}
        self._sem: asyncio.Semaphore | None = None
        for run in store.list_runs(limit=1000):
            if run["status"] not in FINAL:
                store.update_run(run["id"], status="failed", error="Server restarted during the run.", finished_at=time.time())

    def validate(self, kind: str, cfg: dict):
        if kind not in CONFIG_MODELS:
            raise ValueError(f"Unknown run kind: {kind}")
        model = CONFIG_MODELS[kind].model_validate(cfg)
        check_limits(kind, model)
        for url in urls_of(kind, model):
            require_allowed(self.store, url)
        settings = self.store.settings()
        for b in brains_of(kind, model):
            if b.provider in ("claude", "gemini") and not key_configured(b.provider, settings):
                env = "ANTHROPIC_API_KEY" if b.provider == "claude" else "GEMINI_API_KEY"
                raise ValueError(f"No API key for {b.provider}. Add it in Settings or set {env}.")
            if b.provider == "gemini" and not (b.model or settings.get("gemini_model")):
                raise ValueError("Pick a Gemini model (Settings -> gemini_model, or brain.model).")
        return model

    async def start(self, kind: str, cfg: dict, name: str = "") -> dict:
        model = self.validate(kind, cfg)
        run_id = new_id("run_")
        name = name or getattr(model, "name", "") or (model.explore.name if kind == "hybrid" else "")
        run = self.store.create_run(run_id, kind, name, model.model_dump(mode="json"))
        self.cancels[run_id] = asyncio.Event()
        self.tasks[run_id] = asyncio.create_task(self._execute(run_id, kind, model))
        self.bus.publish(run_id, "status", {"status": "queued", "kind": kind, "name": name})
        return run

    def cancel(self, run_id: str) -> bool:
        ev = self.cancels.get(run_id)
        if not ev:
            return False
        ev.set()
        self.bus.publish(run_id, "status", {"status": "cancelling"})
        return True

    async def wait(self, run_id: str) -> dict:
        task = self.tasks.get(run_id)
        if task:
            await asyncio.shield(task)
        return self.store.get_run(run_id)

    async def _execute(self, run_id: str, kind: str, model) -> None:
        if self._sem is None:
            self._sem = asyncio.Semaphore(int(self.store.settings().get("max_concurrent_runs", 3)))
        cancelled = self.cancels[run_id]
        async with self._sem:
            self.store.update_run(run_id, status="running", started_at=time.time())
            self.bus.publish(run_id, "status", {"status": "running"})
            ctx = RunContext(run_id=run_id, settings=self.store.settings(), store=self.store, cancelled=cancelled,
                             emit=lambda t, d: self.bus.publish(run_id, t, d))
            summary, error = None, None
            try:
                if cancelled.is_set():
                    raise asyncio.CancelledError
                summary = await self._dispatch(kind, model, ctx)
                status = "cancelled" if cancelled.is_set() else "completed"
            except asyncio.CancelledError:
                status, error = "cancelled", None
            except Exception as e:
                status, error = "failed", f"{type(e).__name__}: {e}"[:1000]
            if summary is not None:
                summary["reports"] = {k: ctx.url(v) for k, v in
                                      {"markdown": "report.md", "html": "report.html", "json": "results.json"}.items()}
            self.store.update_run(run_id, status=status, finished_at=time.time(), summary=summary, error=error)
            run = self.store.get_run(run_id)
            if summary is not None:
                try:
                    write_reports(run, ctx.artifacts_dir)
                except OSError as e:
                    self.bus.publish(run_id, "warning", {"message": f"Could not write reports: {e}"})
            self.bus.publish(run_id, "status", {"status": status, "error": error,
                                                "headline": (summary or {}).get("headline")})
        events = ["run.completed" if status == "completed" else "run.failed" if status == "failed" else None]
        verdict = (summary or {}).get("verdict") or ((summary or {}).get("load") or {}).get("verdict")
        if verdict == "failed":
            events.append("run.threshold_failed")
        for ev in filter(None, events):
            try:
                await send_webhooks(self.store, ev, run)
            except Exception:
                pass
        self.cancels.pop(run_id, None)

    async def _dispatch(self, kind: str, model, ctx: RunContext) -> dict:
        if kind == "explore":
            from botarmy.explore.runner import run_explore
            return await run_explore(ctx, model)
        if kind == "load":
            from botarmy.load.runner import run_load
            return await run_load(ctx, model)
        if kind == "chat_eval":
            from botarmy.chateval.runner import run_chat_eval
            return await run_chat_eval(ctx, model)
        if kind == "hybrid":
            return await self._hybrid(model, ctx)
        raise ValueError(kind)

    async def _hybrid(self, cfg: HybridConfig, ctx: RunContext) -> dict:
        from botarmy.explore.runner import journeys, run_explore
        from botarmy.load.runner import run_load, scenarios_from_journeys
        ctx.emit("phase", {"phase": "explore"})
        explore = await run_explore(ctx, cfg.explore)
        load_cfg = cfg.load.model_copy(deep=True)
        if not load_cfg.scenarios and not load_cfg.scenario_ids:
            load_cfg.scenarios = scenarios_from_journeys(journeys(explore))
        if ctx.cancelled.is_set():
            return {"kind": "hybrid", "headline": explore["headline"], "explore": explore, "load": None}
        ctx.emit("phase", {"phase": "load", "scenarios": [s.name for s in load_cfg.scenarios]})
        load = await run_load(ctx, load_cfg)
        return {"kind": "hybrid", "headline": {**explore["headline"], **{f"load_{k}": v for k, v in load["headline"].items()}},
                "explore": explore, "load": load, "verdict": load.get("verdict")}

    def delete(self, run_id: str) -> bool:
        if run_id in self.cancels:
            raise ValueError("Cancel the run before deleting it.")
        shutil.rmtree(config.ARTIFACTS_DIR / run_id, ignore_errors=True)
        return self.store.delete_run(run_id)

    async def shutdown(self) -> None:
        for ev in self.cancels.values():
            ev.set()
        if self.tasks:
            await asyncio.wait(list(self.tasks.values()), timeout=10)


__all__ = ["RunManager", "LimitError", "ExploreConfig", "LoadConfig", "ChatEvalConfig"]
