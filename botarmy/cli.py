"""Command line.

  python -m botarmy serve                      start the API (+ frontend later) on http://127.0.0.1:8800
  python -m botarmy demo                       start the demo target site on http://localhost:8000
  python -m botarmy explore --url ... --task ... [--provider gemini --bots 10]
  python -m botarmy load --url ... --users 500 --pattern spike --workers 2
  python -m botarmy chat-eval --config examples/chat_eval.json
  python -m botarmy run --config plan.json     any kind: {"kind": "...", "config": {...}}
  python -m botarmy personas                   list personas
  python -m botarmy target add|verify|list URL
"""

import argparse
import asyncio
import json
import sys
from pathlib import Path

from botarmy import config


def _printer(event: dict) -> None:
    t, d = event["type"], event["data"]
    if t == "bot_started":
        print(f"  > {d['bot_id']} {d['persona']} ({d['device']}, {d['network']})")
    elif t == "bot_issue":
        print(f"    ! [{d['severity']}] {d['title']}  ({d['persona']})")
    elif t == "bot_finished":
        rating = f"{d['ux_rating']}/10" if d.get("ux_rating") else "-"
        print(f"  < {d['bot_id']} {d['status']:<12} rating {rating:<6} steps {d['steps']:<3} issues {d['issues']} {d.get('error') or ''}")
    elif t == "metrics" and d["second"] % 5 == 0:
        print(f"  t={d['second']:>4}s users={d['users']:>6} req/s={d['rps']:>6} p95={d['p95_ms']:>8}ms "
              f"errors={d['errors']} server_fail={d['server_failures']}")
    elif t == "chat_result":
        print(f"  {'PASS' if d['passed'] else 'FAIL'} {d['case_id']} as {d['persona']}: {d['answer'][:90]}")
    elif t in ("auto_stop", "phase", "browser", "warning"):
        print(f"  * {t}: {d}")


async def _run(kind: str, cfg: dict, name: str = "") -> int:
    from botarmy.db import Store
    from botarmy.events import EventBus
    from botarmy.personas import seed_builtins
    from botarmy.runs.manager import RunManager

    config.ensure_dirs()
    store = Store()
    seed_builtins(store)
    bus = EventBus(store)
    bus.add_listener(_printer)
    manager = RunManager(store, bus)
    run = await manager.start(kind, cfg, name)
    print(f"[{run['id']}] {kind} started")
    try:
        run = await manager.wait(run["id"])
    except (KeyboardInterrupt, asyncio.CancelledError):
        manager.cancel(run["id"])
        run = await manager.wait(run["id"])
    print(f"\nStatus: {run['status']}" + (f"  error: {run['error']}" if run.get("error") else ""))
    verdict = None
    if run.get("summary"):
        print("Headline:", json.dumps(run["summary"].get("headline"), default=str))
        print(f"Report:   {config.ARTIFACTS_DIR / run['id'] / 'report.html'}")
        verdict = run["summary"].get("verdict")
        if verdict == "failed":
            print("Verdict:  FAILED (a threshold was not met)")
    # exit codes for CI: 0 ok, 1 run failed, 2 thresholds failed
    if run["status"] != "completed":
        return 1
    return 2 if verdict == "failed" else 0


def _persona_ids(names: list[str] | None) -> list[str]:
    if not names:
        return []
    from botarmy.db import Store
    from botarmy.personas import list_personas, seed_builtins
    store = Store()
    seed_builtins(store)
    ids = []
    for n in names:
        match = [p.id for p in list_personas(store) if n.lower() in p.name.lower() or n == p.id]
        if not match:
            sys.exit(f"No persona matches '{n}'. See: python -m botarmy personas")
        ids += match
    return sorted(set(ids))


def _threshold(text: str) -> dict:
    for op in ("<=", ">=", "<", ">"):
        if op in text:
            metric, value = text.split(op, 1)
            return {"metric": metric.strip(), "op": op, "value": float(value)}
    raise argparse.ArgumentTypeError(f"Bad threshold '{text}', use e.g. p95_ms<500")


def cmd_explore(a) -> int:
    cfg = json.loads(Path(a.config).read_text(encoding="utf-8")) if a.config else {}
    cfg.update({k: v for k, v in {
        "url": a.url, "task": a.task, "bots": a.bots, "parallel": a.parallel, "max_steps": a.max_steps,
        "headless": not a.show_browser if a.show_browser else None, "device_override": a.device,
        "network_override": a.network, "seed": a.seed}.items() if v is not None})
    if a.persona:
        cfg["persona_ids"] = _persona_ids(a.persona)
    brain = cfg.setdefault("brain", {})
    for k, v in {"provider": a.provider, "model": a.model, "effort": a.effort}.items():
        if v:
            brain[k] = v
    if a.vision:
        brain["vision"] = True
    if a.budget_usd:
        cfg["budget"] = {"max_cost_usd": a.budget_usd}
    return asyncio.run(_run("explore", cfg))


def cmd_load(a) -> int:
    cfg = json.loads(Path(a.config).read_text(encoding="utf-8")) if a.config else {}
    cfg.update({k: v for k, v in {"url": a.url, "users": a.users, "duration_s": a.duration, "ramp_s": a.ramp,
                                  "pattern": a.pattern, "workers": a.workers, "paths": a.paths}.items() if v is not None})
    if a.threshold:
        cfg["thresholds"] = [_threshold(t) for t in a.threshold]
    return asyncio.run(_run("load", cfg))


def cmd_config_run(kind: str):
    def run(a) -> int:
        data = json.loads(Path(a.config).read_text(encoding="utf-8"))
        if kind == "any":
            return asyncio.run(_run(data["kind"], data["config"], data.get("name", "")))
        return asyncio.run(_run(kind, data))
    return run


def cmd_serve(a) -> int:
    import uvicorn

    from botarmy.api.app import create_app
    print(f"Bot Army API on http://{a.host}:{a.port}  (docs: http://{a.host}:{a.port}/docs)")
    server = uvicorn.Server(uvicorn.Config(create_app(), host=a.host, port=a.port, log_level="warning"))
    asyncio.run(server.serve())  # asyncio.run uses the Proactor loop on Windows, which Playwright needs
    return 0


def cmd_demo(a) -> int:
    from botarmy.demo.server import serve
    serve(a.port, a.with_parent)
    return 0


def cmd_personas(a) -> int:
    from botarmy.db import Store
    from botarmy.personas import list_personas, seed_builtins
    store = Store()
    seed_builtins(store)
    for p in list_personas(store):
        print(f"{p.id:<14} {p.name:<36} {p.device:<16} {p.network:<8} skill {p.tech_skill} patience {p.patience} chaos {p.chaos}")
    return 0


def cmd_target(a) -> int:
    from botarmy.db import Store
    from botarmy.safety import add_target, find_target, verify_target_online
    store = Store()
    if a.action == "list":
        for t in store.list("targets"):
            print(f"{t['url']:<40} verified={t['verified']}  token={t['token']}")
        return 0
    if not a.url:
        sys.exit("Give a URL")
    t = add_target(store, a.url)
    if a.action == "verify":
        t = asyncio.run(verify_target_online(store, find_target(store, a.url)))
    print(f"{t['url']}  verified={t['verified']}")
    if not t["verified"]:
        print(f"Serve this text at {t['url']}/.well-known/botarmy-verify.txt then run 'target verify':\n  {t['token']}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="botarmy", description="Synthetic users for testing websites and AI products you own.")
    sub = p.add_subparsers(dest="command", required=True)

    s = sub.add_parser("serve", help="Start the backend API")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8800)
    s.set_defaults(func=cmd_serve)

    d = sub.add_parser("demo", help="Start the demo target site (planted bugs + API)")
    d.add_argument("--port", type=int, default=8000)
    d.add_argument("--with-parent", action="store_true", help=argparse.SUPPRESS)
    d.set_defaults(func=cmd_demo)

    e = sub.add_parser("explore", help="Smart (AI) or monkey bots use your site in a real browser")
    e.add_argument("--config", help="JSON file with an explore config (flags override it)")
    e.add_argument("--url")
    e.add_argument("--task")
    e.add_argument("--bots", type=int)
    e.add_argument("--provider", choices=["claude", "gemini", "monkey"])
    e.add_argument("--model")
    e.add_argument("--effort", choices=["low", "medium", "high", "xhigh", "max"])
    e.add_argument("--persona", action="append", help="Persona name part or id (repeatable)")
    e.add_argument("--parallel", type=int)
    e.add_argument("--max-steps", type=int)
    e.add_argument("--device")
    e.add_argument("--network")
    e.add_argument("--vision", action="store_true", help="Send screenshots to the brain")
    e.add_argument("--show-browser", action="store_true")
    e.add_argument("--budget-usd", type=float)
    e.add_argument("--seed", type=int)
    e.set_defaults(func=cmd_explore)

    ld = sub.add_parser("load", help="Load test with virtual users")
    ld.add_argument("--config")
    ld.add_argument("--url")
    ld.add_argument("--users", type=int)
    ld.add_argument("--duration", type=float)
    ld.add_argument("--ramp", type=float)
    ld.add_argument("--pattern", choices=["ramp", "spike", "soak", "stress"])
    ld.add_argument("--workers", type=int)
    ld.add_argument("--path", dest="paths", action="append")
    ld.add_argument("--threshold", action="append", help="e.g. p95_ms<500 or error_rate<0.01")
    ld.set_defaults(func=cmd_load)

    c = sub.add_parser("chat-eval", help="Test a chatbot / AI agent API with persona bots and a judge")
    c.add_argument("--config", required=True)
    c.set_defaults(func=cmd_config_run("chat_eval"))

    h = sub.add_parser("hybrid", help="Explore first, then load test the discovered journeys")
    h.add_argument("--config", required=True)
    h.set_defaults(func=cmd_config_run("hybrid"))

    r = sub.add_parser("run", help='Run any saved plan file: {"kind": ..., "config": {...}}')
    r.add_argument("--config", required=True)
    r.set_defaults(func=cmd_config_run("any"))

    sub.add_parser("personas", help="List personas").set_defaults(func=cmd_personas)

    t = sub.add_parser("target", help="Add / verify / list sites you own")
    t.add_argument("action", choices=["add", "verify", "list"])
    t.add_argument("url", nargs="?")
    t.set_defaults(func=cmd_target)
    return p


def main(argv=None) -> None:
    args = build_parser().parse_args(argv)
    try:
        code = args.func(args)
    except KeyboardInterrupt:
        code = 130
    except ValueError as e:  # validation, limits, unverified targets, missing keys
        sys.exit(f"Error: {e}")
    sys.exit(code or 0)
