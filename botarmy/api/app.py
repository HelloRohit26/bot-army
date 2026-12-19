"""Bot Army backend API (FastAPI). The frontend talks only to this.

Interactive docs: http://127.0.0.1:8800/docs
Live events:      ws://127.0.0.1:8800/ws/runs/{run_id}   (and /ws/live for every run)
Files:            /artifacts/{run_id}/...  (screenshots, reports, generated tests)

Set BOTARMY_API_TOKEN to require "Authorization: Bearer <token>" (WebSockets: ?token=...).
"""

import asyncio
import mimetypes
import os
import secrets
import time
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ValidationError

from botarmy import __version__, config
from botarmy.analysis import compare_runs
from botarmy.brains import CLAUDE_MODELS, PROVIDERS, BrainError, get_brain, key_configured
from botarmy.browser.presets import DEVICE_PRESETS, NETWORK_PRESETS
from botarmy.db import Store, new_id
from botarmy.events import EventBus
from botarmy.models import (BrainConfig, ChatEvalConfig, ExploreConfig, HybridConfig, LoadConfig, Persona,
                            PersonaGenerateRequest, Plan, RunRequest, Scenario, Schedule, Target, Webhook)
from botarmy.personas import list_personas, save_persona, seed_builtins
from botarmy.reports import render_html, render_markdown
from botarmy.runs.manager import RunManager
from botarmy.runs.scheduler import Scheduler
from botarmy.safety import TargetNotVerified, add_target, verify_target_online

FRONTEND_DIST = config.ROOT / "frontend" / "dist"

# The Windows registry often maps .js to text/plain, and browsers refuse to run such modules.
mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("text/css", ".css")
mimetypes.add_type("font/woff2", ".woff2")


class ProviderTest(BaseModel):
    provider: Literal["claude", "gemini"]
    model: str | None = None


def mask(value: str) -> str:
    return f"****{value[-4:]}" if value else ""


def create_app(store: Store | None = None, background: bool = True) -> FastAPI:
    config.ensure_dirs()
    state: dict = {}

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        s = store or Store()
        seed_builtins(s)
        bus = EventBus(s)
        manager = RunManager(s, bus)
        from botarmy.demo.process import DemoProcess
        state.update(store=s, bus=bus, manager=manager, demo=DemoProcess())
        sched_task = None
        if background:
            state["scheduler"] = Scheduler(s, manager)
            sched_task = asyncio.create_task(state["scheduler"].loop())
        yield
        if sched_task:
            sched_task.cancel()
        await manager.shutdown()
        state["demo"].stop()

    app = FastAPI(title="Bot Army API", version=__version__, lifespan=lifespan,
                  description="Synthetic users for testing websites and AI products you own.")
    initial_settings = store.settings() if store else dict(config.DEFAULT_SETTINGS)
    app.add_middleware(CORSMiddleware, allow_origins=initial_settings.get("allowed_origins", []),
                       allow_origin_regex=r"http://(localhost|127\.0\.0\.1)(:\d+)?", allow_methods=["*"],
                       allow_headers=["*"], allow_credentials=True)
    app.mount("/artifacts", StaticFiles(directory=str(config.ARTIFACTS_DIR), check_dir=False), name="artifacts")

    api_token = os.getenv("BOTARMY_API_TOKEN")

    def auth(request: Request):
        if api_token:
            header = request.headers.get("authorization", "")
            if not secrets.compare_digest(header, f"Bearer {api_token}"):
                raise HTTPException(401, "Missing or wrong API token")

    def S() -> Store:
        return state["store"]

    def M() -> RunManager:
        return state["manager"]

    @app.exception_handler(ValidationError)
    async def _validation(_, exc: ValidationError):
        return JSONResponse(status_code=422, content={"detail": exc.errors(include_url=False, include_context=False)})

    @app.exception_handler(TargetNotVerified)
    async def _target(_, exc: TargetNotVerified):
        return JSONResponse(status_code=403, content={"detail": str(exc)})

    @app.exception_handler(BrainError)
    async def _brain(_, exc: BrainError):
        return JSONResponse(status_code=400, content={"detail": str(exc)})

    def not_found(what: str):
        raise HTTPException(404, f"{what} not found")

    # ------------------------------------------------------------ meta

    @app.get("/api/health")
    async def health():
        return {"ok": True, "version": __version__}

    @app.get("/api/meta", dependencies=[Depends(auth)])
    async def meta():
        settings = S().settings()
        return {
            "version": __version__,
            "run_kinds": {"explore": "Smart / monkey bots use your site in a real browser",
                          "load": "Swarm of HTTP users to find your server's limits",
                          "chat_eval": "Persona bots chat with your AI product; a judge scores the answers",
                          "hybrid": "Smart bots explore, then their journeys become a load test"},
            "providers": [{"id": k, **v, "key_configured": key_configured(k, settings),
                           "default_model": settings.get(f"{k}_model") if k != "monkey" else "monkey-v1",
                           "known_models": CLAUDE_MODELS if k == "claude" else []} for k, v in PROVIDERS.items()],
            "devices": {k: v["label"] for k, v in DEVICE_PRESETS.items()},
            "networks": {k: v["label"] for k, v in NETWORK_PRESETS.items()},
            "load_patterns": ["ramp", "spike", "soak", "stress", "custom"],
            "check_types": ["status", "status_below", "body_contains", "body_not_contains", "max_latency_ms",
                            "json_path_exists", "header_exists"],
            "threshold_metrics": ["p50_ms", "p95_ms", "p99_ms", "avg_ms", "error_rate", "server_failure_rate", "rps",
                                  "check_pass_rate"],
            "limits": config.HARD_LIMITS,
            "template_variables": ["{{vu}}", "{{iter}}", "{{uuid}}", "{{random_int}}", "{{timestamp}}",
                                   "{{random_email}}", "{{<data row column>}}", "{{<extracted var>}}"],
        }

    @app.get("/api/meta/schemas", dependencies=[Depends(auth)])
    async def schemas():
        models = {"explore": ExploreConfig, "load": LoadConfig, "chat_eval": ChatEvalConfig, "hybrid": HybridConfig,
                  "persona": Persona, "scenario": Scenario, "brain": BrainConfig, "plan": Plan, "schedule": Schedule,
                  "webhook": Webhook, "target": Target}
        return {k: m.model_json_schema() for k, m in models.items()}

    # ------------------------------------------------------------ demo site

    @app.get("/api/demo", dependencies=[Depends(auth)])
    def demo_status():
        return state["demo"].status()

    @app.post("/api/demo/start", dependencies=[Depends(auth)])
    def demo_start():
        try:
            return state["demo"].start()
        except RuntimeError as e:
            raise HTTPException(409, str(e))

    @app.post("/api/demo/stop", dependencies=[Depends(auth)])
    def demo_stop():
        return state["demo"].stop()

    # ------------------------------------------------------------ settings & providers

    @app.get("/api/settings", dependencies=[Depends(auth)])
    async def get_settings():
        s = S().settings()
        return {k: (mask(v) if k in config.SECRET_SETTINGS else v) for k, v in s.items()}

    @app.put("/api/settings", dependencies=[Depends(auth)])
    async def put_settings(changes: dict):
        changes = {k: v for k, v in changes.items()
                   if not (k in config.SECRET_SETTINGS and isinstance(v, str) and v.startswith("****"))}
        unknown = set(changes) - set(config.DEFAULT_SETTINGS)
        if unknown:
            raise HTTPException(400, f"Unknown settings: {sorted(unknown)}")
        S().update_settings(changes)
        return await get_settings()

    @app.get("/api/providers/{provider}/models", dependencies=[Depends(auth)])
    async def provider_models(provider: Literal["claude", "gemini"]):
        settings = S().settings()
        if not key_configured(provider, settings):
            raise HTTPException(400, f"No API key for {provider}")
        try:
            if provider == "gemini":
                from botarmy.brains.gemini import list_models
                return {"models": await list_models(settings.get("gemini_api_key") or None)}
            import anthropic
            key = settings.get("anthropic_api_key") or None
            client = anthropic.AsyncAnthropic(api_key=key) if key else anthropic.AsyncAnthropic()
            return {"models": [{"id": m.id, "name": m.display_name} async for m in client.models.list()]}
        except Exception as e:
            raise HTTPException(502, f"Could not list models: {type(e).__name__}: {str(e)[:200]}")

    @app.post("/api/providers/test", dependencies=[Depends(auth)])
    async def provider_test(body: ProviderTest):
        brain = get_brain(BrainConfig(provider=body.provider, model=body.model, max_output_tokens=2000), S().settings())
        brain.retry_waits = (2,)  # someone is watching a button: answer quickly, even with an error
        t0 = time.perf_counter()
        text, usage = await brain.complete_text("Reply with exactly: OK", "Connection test. Reply OK.")
        return {"ok": True, "reply": text[:100], "model": brain.model, "latency_ms": round((time.perf_counter() - t0) * 1000),
                "usage": usage.as_dict(), "cost_usd": brain.cost_usd(usage)}

    # ------------------------------------------------------------ personas

    @app.get("/api/personas", dependencies=[Depends(auth)])
    async def personas(tag: str | None = None):
        out = [p.model_dump() for p in list_personas(S())]
        return [p for p in out if not tag or tag in p["tags"]]

    @app.post("/api/personas", status_code=201, dependencies=[Depends(auth)])
    async def create_persona(p: Persona):
        p.id, p.builtin = None, False
        return save_persona(S(), p).model_dump()

    @app.get("/api/personas/{pid}", dependencies=[Depends(auth)])
    async def get_persona(pid: str):
        return S().get("personas", pid) or not_found("Persona")

    @app.put("/api/personas/{pid}", dependencies=[Depends(auth)])
    async def update_persona(pid: str, p: Persona):
        if not S().get("personas", pid):
            not_found("Persona")
        p.id = pid
        return save_persona(S(), p).model_dump()

    @app.delete("/api/personas/{pid}", dependencies=[Depends(auth)])
    async def delete_persona(pid: str):
        return {"deleted": S().delete("personas", pid)}

    @app.post("/api/personas/reset", dependencies=[Depends(auth)])
    async def reset_personas():
        return {"restored": seed_builtins(S(), force=True)}

    @app.post("/api/personas/generate", dependencies=[Depends(auth)])
    async def generate(req: PersonaGenerateRequest):
        from botarmy.personas.generator import generate_personas
        items, usage, cost = await generate_personas(req, S().settings())
        if req.save:
            items = [save_persona(S(), p) for p in items]
        return {"personas": [p.model_dump() for p in items], "usage": usage.as_dict(), "cost_usd": cost}

    # ------------------------------------------------------------ targets

    @app.get("/api/targets", dependencies=[Depends(auth)])
    async def targets():
        return S().list("targets")

    @app.post("/api/targets", status_code=201, dependencies=[Depends(auth)])
    async def create_target(t: Target):
        return add_target(S(), t.url, t.name)

    @app.post("/api/targets/{tid}/verify", dependencies=[Depends(auth)])
    async def verify(tid: str):
        t = S().get("targets", tid) or not_found("Target")
        t = await verify_target_online(S(), t)
        return {**t, "instructions": None if t["verified"] else
                f"Serve the token as plain text at {t['url']}/.well-known/botarmy-verify.txt, then verify again."}

    @app.delete("/api/targets/{tid}", dependencies=[Depends(auth)])
    async def delete_target(tid: str):
        return {"deleted": S().delete("targets", tid)}

    # ------------------------------------------------------------ runs

    def _start_error(e: Exception):
        if isinstance(e, TargetNotVerified):
            raise HTTPException(403, str(e))
        if isinstance(e, ValidationError):
            raise HTTPException(422, e.errors(include_url=False, include_context=False))
        raise HTTPException(400, str(e))

    @app.post("/api/runs", status_code=201, dependencies=[Depends(auth)])
    async def start_run(req: RunRequest):
        try:
            return await M().start(req.kind, req.config, req.name)
        except (ValueError, TargetNotVerified) as e:
            _start_error(e)

    @app.get("/api/runs", dependencies=[Depends(auth)])
    async def runs(kind: str | None = None, status: str | None = None, limit: int = Query(50, le=500)):
        return S().list_runs(kind, status, limit)

    def _compact(summary: dict | None) -> dict | None:
        if not summary:
            return summary
        out = dict(summary)
        for key in ("explore",):
            if isinstance(out.get(key), dict):
                out[key] = _compact(out[key])
        if "bots" in out:
            out["bots"] = [{k: v for k, v in b.items() if k not in ("actions", "page_metrics", "a11y", "clicks")}
                           for b in out["bots"]]
        if "results" in out:
            out["results"] = out["results"][:50]
        return out

    @app.get("/api/runs/{run_id}", dependencies=[Depends(auth)])
    async def get_run(run_id: str, full: bool = False):
        run = S().get_run(run_id) or not_found("Run")
        if not full:
            run["summary"] = _compact(run["summary"])
        return run

    @app.get("/api/runs/{run_id}/bots/{bot_id}", dependencies=[Depends(auth)])
    async def get_bot(run_id: str, bot_id: str):
        run = S().get_run(run_id) or not_found("Run")
        s = run.get("summary") or {}
        bots = s.get("bots") or (s.get("explore") or {}).get("bots") or []
        return next((b for b in bots if b["bot_id"] == bot_id), None) or not_found("Bot")

    @app.get("/api/runs/{run_id}/events", dependencies=[Depends(auth)])
    async def run_events(run_id: str, after: int = 0, types: str | None = None, limit: int = Query(2000, le=20000)):
        return S().events(run_id, after, limit, types.split(",") if types else None)

    @app.post("/api/runs/{run_id}/cancel", dependencies=[Depends(auth)])
    async def cancel_run(run_id: str):
        return {"cancelling": M().cancel(run_id)}

    @app.delete("/api/runs/{run_id}", dependencies=[Depends(auth)])
    async def delete_run(run_id: str):
        try:
            return {"deleted": M().delete(run_id)}
        except ValueError as e:
            raise HTTPException(409, str(e))

    @app.get("/api/runs/{run_id}/report", dependencies=[Depends(auth)])
    async def report(run_id: str, format: Literal["md", "html", "json"] = "html"):
        run = S().get_run(run_id) or not_found("Run")
        if format == "md":
            return PlainTextResponse(render_markdown(run), media_type="text/markdown")
        if format == "html":
            return HTMLResponse(render_html(run))
        return JSONResponse(run)

    @app.get("/api/compare", dependencies=[Depends(auth)])
    async def compare(a: str, b: str):
        ra, rb = S().get_run(a), S().get_run(b)
        if not ra or not rb:
            not_found("Run")
        try:
            return compare_runs(ra, rb)
        except ValueError as e:
            raise HTTPException(400, str(e))

    @app.get("/api/stats", dependencies=[Depends(auth)])
    async def stats():
        runs_ = S().list_runs(limit=500)
        by_kind: dict = {}
        for r in runs_:
            k = by_kind.setdefault(r["kind"], {"runs": 0, "completed": 0, "failed": 0})
            k["runs"] += 1
            k["completed"] += r["status"] == "completed"
            k["failed"] += r["status"] == "failed"
        return {"runs": len(runs_), "by_kind": by_kind, "active": [r["id"] for r in runs_ if r["status"] in ("queued", "running")],
                "personas": S().count("personas"), "plans": S().count("plans"), "schedules": S().count("schedules")}

    # ------------------------------------------------------------ plans (saved tests)

    @app.get("/api/plans", dependencies=[Depends(auth)])
    async def plans():
        return S().list("plans")

    @app.post("/api/plans", status_code=201, dependencies=[Depends(auth)])
    async def create_plan(p: Plan):
        from botarmy.models import CONFIG_MODELS
        p.config = CONFIG_MODELS[p.kind].model_validate(p.config).model_dump(mode="json")
        p.id = p.id or new_id("plan_")
        return S().put("plans", p.id, p.model_dump())

    @app.put("/api/plans/{pid}", dependencies=[Depends(auth)])
    async def update_plan(pid: str, p: Plan):
        if not S().get("plans", pid):
            not_found("Plan")
        p.id = pid
        return await create_plan(p)

    @app.delete("/api/plans/{pid}", dependencies=[Depends(auth)])
    async def delete_plan(pid: str):
        return {"deleted": S().delete("plans", pid)}

    @app.post("/api/plans/{pid}/run", status_code=201, dependencies=[Depends(auth)])
    async def run_plan(pid: str):
        p = S().get("plans", pid) or not_found("Plan")
        try:
            return await M().start(p["kind"], p["config"], p["name"])
        except (ValueError, TargetNotVerified) as e:
            _start_error(e)

    # ------------------------------------------------------------ load scenarios

    @app.get("/api/scenarios", dependencies=[Depends(auth)])
    async def scenarios():
        return S().list("scenarios")

    @app.post("/api/scenarios", status_code=201, dependencies=[Depends(auth)])
    async def create_scenario(sc: Scenario):
        sc.id = sc.id or new_id("scn_")
        return S().put("scenarios", sc.id, sc.model_dump())

    @app.delete("/api/scenarios/{sid}", dependencies=[Depends(auth)])
    async def delete_scenario(sid: str):
        return {"deleted": S().delete("scenarios", sid)}

    @app.post("/api/scenarios/from-run/{run_id}", dependencies=[Depends(auth)])
    async def scenarios_from_run(run_id: str):
        from botarmy.explore.runner import journeys
        from botarmy.load.runner import scenarios_from_journeys
        run = S().get_run(run_id) or not_found("Run")
        s = run.get("summary") or {}
        s = s.get("explore") or s
        if s.get("kind") != "explore":
            raise HTTPException(400, "Only explore or hybrid runs have journeys")
        saved = []
        for sc in scenarios_from_journeys(journeys(s)):
            sc.id = new_id("scn_")
            saved.append(S().put("scenarios", sc.id, sc.model_dump()))
        return saved

    # ------------------------------------------------------------ schedules & webhooks

    @app.get("/api/schedules", dependencies=[Depends(auth)])
    async def schedules():
        return S().list("schedules")

    @app.post("/api/schedules", status_code=201, dependencies=[Depends(auth)])
    async def create_schedule(sc: Schedule):
        if not S().get("plans", sc.plan_id):
            not_found("Plan")
        sc.id = sc.id or new_id("sch_")
        sc.next_run_at = sc.next_run_at or time.time() + sc.every_minutes * 60
        return S().put("schedules", sc.id, sc.model_dump())

    @app.delete("/api/schedules/{sid}", dependencies=[Depends(auth)])
    async def delete_schedule(sid: str):
        return {"deleted": S().delete("schedules", sid)}

    @app.get("/api/webhooks", dependencies=[Depends(auth)])
    async def webhooks():
        return S().list("webhooks")

    @app.post("/api/webhooks", status_code=201, dependencies=[Depends(auth)])
    async def create_webhook(w: Webhook):
        w.id = w.id or new_id("whk_")
        return S().put("webhooks", w.id, w.model_dump())

    @app.delete("/api/webhooks/{wid}", dependencies=[Depends(auth)])
    async def delete_webhook(wid: str):
        return {"deleted": S().delete("webhooks", wid)}

    @app.post("/api/webhooks/{wid}/test", dependencies=[Depends(auth)])
    async def test_webhook(wid: str):
        from botarmy.runs.notify import send_webhooks
        hook = S().get("webhooks", wid) or not_found("Webhook")
        fake = {"id": "run_test", "kind": "explore", "status": "completed", "name": "webhook test",
                "summary": {"headline": {"test": True}}}
        await send_webhooks(_OnlyOne(S(), hook), hook["events"][0], fake)
        return S().get("webhooks", wid)

    # ------------------------------------------------------------ websockets

    async def _ws_auth(ws: WebSocket) -> bool:
        if api_token and not secrets.compare_digest(ws.query_params.get("token", ""), api_token):
            await ws.close(code=4401)
            return False
        return True

    @app.websocket("/ws/runs/{run_id}")
    async def ws_run(ws: WebSocket, run_id: str, after: int = 0):
        await ws.accept()
        if not await _ws_auth(ws):
            return
        bus: EventBus = state["bus"]
        q = bus.subscribe(run_id)
        try:
            last = after
            for ev in S().events(run_id, after, 20000):
                await ws.send_json(ev)
                last = ev["seq"]
            while True:
                try:
                    ev = await asyncio.wait_for(q.get(), timeout=25)
                except asyncio.TimeoutError:
                    await ws.send_json({"type": "ping"})
                    continue
                if ev["seq"] and ev["seq"] <= last:
                    continue
                await ws.send_json(ev)
        except WebSocketDisconnect:
            pass
        finally:
            bus.unsubscribe(q, run_id)

    @app.websocket("/ws/live")
    async def ws_live(ws: WebSocket):
        await ws.accept()
        if not await _ws_auth(ws):
            return
        bus: EventBus = state["bus"]
        q = bus.subscribe("*")
        try:
            while True:
                try:
                    ev = await asyncio.wait_for(q.get(), timeout=25)
                except asyncio.TimeoutError:
                    ev = {"type": "ping"}
                await ws.send_json(ev)
        except WebSocketDisconnect:
            pass
        finally:
            bus.unsubscribe(q, "*")

    # ------------------------------------------------------------ frontend

    if FRONTEND_DIST.exists():
        app.mount("/", StaticFiles(directory=str(FRONTEND_DIST), html=True), name="frontend")
    else:
        @app.get("/", include_in_schema=False)
        async def root():
            return {"name": "Bot Army API", "version": __version__, "docs": "/docs",
                    "frontend": "not built yet (frontend/dist)"}

    app.state.bot_army = state
    return app


class _OnlyOne:
    """Store view that exposes a single webhook (used by the webhook test button)."""

    def __init__(self, store: Store, hook: dict):
        self.store, self.hook = store, hook

    def list(self, coll):
        return [self.hook] if coll == "webhooks" else []

    def put(self, coll, doc_id, data):
        return self.store.put(coll, doc_id, data)


__all__ = ["create_app"]
