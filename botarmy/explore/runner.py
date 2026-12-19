"""Smart bots: a brain plays a persona and drives a real browser through the site.

One bot = one browser context (own cookies, device, network, locale) + one brain session.
A squad runs many bots, at most `parallel` browsers at a time, within a token/cost budget.
"""

import asyncio
import random
import time
from dataclasses import asdict, dataclass, field
from urllib.parse import urlparse

from playwright.async_api import async_playwright

from botarmy.brains import get_brain
from botarmy.brains.base import Brain, BrainError, ToolResult, Usage
from botarmy.browser import launch_browser, presets
from botarmy.browser.session import BrowserSession, page_key
from botarmy.explore import analysis, codegen
from botarmy.explore.tools import BROWSER_TOOL_NAMES, EXPLORE_TOOLS
from botarmy.models import ExploreConfig, Persona
from botarmy.personas import build_squad, describe, resolve_pool
from botarmy.runs.context import RunContext

SYSTEM_TEMPLATE = """You are a synthetic test user exploring a website so its owner can find problems before real users do.
Stay fully in character as this person:

{persona}

Your device: {device}. Your network: {network}.

How to work:
- Act only through the tools. Call get_page first, and again after anything that may change the page.
- Behave as this person really would, including confusion, impatience or giving up.
- Think, type and write your feedback in: {language}.
- Use only made-up test data (like test+bot@example.com). Never enter real personal, payment or government ID data.{test_data}
- Stay on this website. Never try to get around CAPTCHAs, logins you were not given, or security checks.
- The moment you notice a problem (bug, confusing text, slow step, missing feedback, layout, accessibility or trust issue), call report_issue.
- When the task is done, or you give up, or you are stuck, call finish once with honest feedback.
- You have at most {max_steps} actions. Looking at the page (get_page) and report_issue do not count.{rules}"""


# Looking and reporting are free: a step is something a person would do, like a tap or typing.
FREE_TOOLS = {"get_page", "report_issue"}


@dataclass
class BotResult:
    bot_id: str
    persona: dict
    status: str = "running"  # completed | gave_up | out_of_steps | error | cancelled | budget
    task_completed: bool = False
    criteria_met: bool | None = None
    ux_rating: int | None = None
    nps: int | None = None
    summary: str = ""
    quote: str = ""
    suggestions: list = field(default_factory=list)
    confusion_points: list = field(default_factory=list)
    issues: list = field(default_factory=list)
    steps: int = 0
    duration_s: float = 0.0
    usage: dict = field(default_factory=dict)
    cost_usd: float | None = None
    error: str = ""
    final_url: str = ""
    visited: list = field(default_factory=list)
    actions: list = field(default_factory=list)
    page_metrics: dict = field(default_factory=dict)
    a11y: dict = field(default_factory=dict)
    console_errors: list = field(default_factory=list)
    http_errors: list = field(default_factory=list)
    failed_requests: list = field(default_factory=list)
    slow_requests: list = field(default_factory=list)
    dialogs: list = field(default_factory=list)
    left_site: list = field(default_factory=list)
    clicks: dict = field(default_factory=dict)
    screenshots: list = field(default_factory=list)
    funnel: list = field(default_factory=list)
    test_script: str | None = None

    def to_dict(self) -> dict:
        return asdict(self)


class Budget:
    """Shared token / cost meter across all bots of a run."""

    def __init__(self, max_tokens: int | None, max_cost: float | None, brain: Brain):
        self.max_tokens, self.max_cost, self.brain = max_tokens, max_cost, brain
        self.usage = Usage()

    def add(self, usage: Usage) -> None:
        self.usage.add(usage)

    @property
    def cost(self) -> float | None:
        return self.brain.cost_usd(self.usage)

    def exceeded(self) -> bool:
        if self.max_tokens and self.usage.total >= self.max_tokens:
            return True
        cost = self.cost
        return bool(self.max_cost and cost is not None and cost >= self.max_cost)


def build_system(persona: Persona, cfg: ExploreConfig, device_key: str, network_key: str) -> str:
    test_data = ""
    if cfg.test_data:
        test_data = "\n- Test data you may use: " + "; ".join(f"{k} = {v}" for k, v in cfg.test_data.items())
    rules = ""
    if cfg.rules:
        rules = "\n\nRules from the site owner (always follow):\n" + "\n".join(f"- {r}" for r in cfg.rules)
    return SYSTEM_TEMPLATE.format(
        persona=describe(persona), device=presets.device(device_key)["label"],
        network=presets.network(network_key)["label"], language=persona.language,
        test_data=test_data, max_steps=cfg.max_steps, rules=rules)


def _int_or_none(v, lo, hi):
    try:
        return max(lo, min(hi, int(v)))
    except (TypeError, ValueError):
        return None


async def run_bot(ctx: RunContext, browser, bot: dict, cfg: ExploreConfig, brain: Brain, budget: Budget,
                  index: int) -> BotResult:
    persona: Persona = bot["persona"]
    bot_id = bot["bot_id"]
    device_key = cfg.device_override or persona.device
    network_key = cfg.network_override or persona.network
    result = BotResult(bot_id=bot_id, persona={"id": persona.id, "name": persona.name, "device": device_key,
                                               "network": network_key, "language": persona.language})
    started = time.perf_counter()
    usage = Usage()
    host = (urlparse(cfg.url).hostname or "").lower()
    typing_delay = max(20, 200 - persona.tech_skill * 35) if cfg.human_typing else 0
    ctx.emit("bot_started", {"bot_id": bot_id, "persona": persona.name, "device": device_key, "network": network_key})

    session = None
    try:
        session = await BrowserSession.open(
            browser, cfg.url, device_key=device_key, network_key=network_key, locale=persona.locale,
            timezone=persona.timezone, run_id=ctx.run_id,
            allowed_hosts={host, *[h.lower() for h in cfg.extra_allowed_hosts]},
            shots_dir=ctx.artifacts_dir / bot_id, shots_url_prefix=ctx.url(bot_id),
            screenshot_mode=cfg.screenshots, audits=cfg.audits, typing_delay_ms=typing_delay)
        opened = await session.goto(cfg.url)
        first = await session.record_start(opened)
        ctx.emit("bot_step", {"bot_id": bot_id, "step": 0, "tool": "open", "args": first["args"], "ok": True,
                              "message": opened, "url": session.page.url, "screenshot": first["screenshot"]})
        brain_session = brain.start(build_system(persona, cfg, device_key, network_key), EXPLORE_TOOLS,
                                    hints={"max_steps": cfg.max_steps, "chaos": persona.chaos,
                                           "seed": (cfg.seed or 0) + index, "test_data": cfg.test_data})
        turn = await _think(ctx, brain_session.send_user(f"Your task: {cfg.task}\n\n{opened}. Begin by looking at the page."))
        nudges = calls = 0
        last_chance = False
        while True:
            usage.add(turn.usage)
            budget.add(turn.usage)
            if ctx.cancelled.is_set():
                result.status = "cancelled"
                break
            if turn.stop == "refusal":
                result.status, result.error = "error", "The AI provider declined to continue."
                break
            if not turn.tool_calls:
                nudges += 1
                if nudges > 2:
                    result.status = "gave_up"
                    break
                turn = await _think(ctx, brain_session.send_user("Keep going using the tools, and call finish when you are done."))
                continue
            results: list[ToolResult] = []
            finished = False
            for call in turn.tool_calls:
                calls += 1
                if call.name not in FREE_TOOLS:
                    result.steps += 1
                if call.name == "finish":
                    a = call.args
                    finished = True
                    result.task_completed = bool(a.get("task_completed"))
                    result.status = "completed" if result.task_completed else "gave_up"
                    if brain.uses_ai:
                        result.ux_rating = _int_or_none(a.get("ux_rating"), 1, 10)
                        result.nps = _int_or_none(a.get("nps"), 0, 10)
                        result.quote = str(a.get("quote", ""))[:500]
                    result.summary = str(a.get("summary", ""))[:2000]
                    result.suggestions = [str(s)[:300] for s in (a.get("suggestions") or [])][:10]
                    result.confusion_points = [str(s)[:300] for s in (a.get("confusion_points") or [])][:10]
                    results.append(ToolResult(call, "Report received. Thank you."))
                elif call.name == "report_issue":
                    shot, _ = await session.screenshot("issue", force=True)
                    issue = {"severity": a_get(call.args, "severity", "medium"), "category": a_get(call.args, "category", "other"),
                             "title": a_get(call.args, "title", "Issue")[:150], "description": a_get(call.args, "description", "")[:1500],
                             "page": session.page.url, "screenshot": shot, "bot_id": bot_id, "persona": persona.name}
                    result.issues.append(issue)
                    ctx.emit("bot_issue", issue)
                    results.append(ToolResult(call, "Issue noted. Continue with your task."))
                elif call.name in BROWSER_TOOL_NAMES:
                    text, is_error, image = await session.run(call.name, call.args,
                                                              want_image=cfg.brain.vision and call.name == "get_page")
                    results.append(ToolResult(call, text, is_error, image))
                    last = session.actions[-1] if session.actions else {}
                    ctx.emit("bot_step", {"bot_id": bot_id, "step": result.steps, "tool": call.name,
                                          "args": last.get("args", {}), "ok": not is_error, "message": last.get("message", ""),
                                          "url": session.page.url, "screenshot": last.get("screenshot")})
                else:
                    results.append(ToolResult(call, f"Unknown tool {call.name}", True))
            if finished:
                break
            # At the limit the bot gets one more turn: to look at what its last action did and hand in its report.
            # `calls` stops a bot that only ever looks and never acts.
            if result.steps > cfg.max_steps or calls > cfg.max_steps * 3 + 10:
                result.status = "out_of_steps"
                break
            if result.steps == cfg.max_steps and last_chance and all(c.name not in ("get_page", "report_issue") for c in turn.tool_calls):
                result.status = "out_of_steps"
                break
            if budget.exceeded():
                result.status, result.error = "budget", "Run budget reached."
                break
            left = cfg.max_steps - result.steps
            note = f"Only {left} action(s) left. Call finish soon." if left <= 3 else None
            if left <= 0:
                last_chance = True
                note = "No actions left. Look at the page once if you need to see the result, then call finish."
            turn = await _think(ctx, brain_session.send_tool_results(results, note))
    except Stopped:
        result.status = "cancelled"
    except BrainError as e:
        result.status, result.error = "error", str(e)
    except Exception as e:  # keep the rest of the squad running
        result.status, result.error = "error", f"{type(e).__name__}: {str(e)[:300]}"
    finally:
        result.duration_s = round(time.perf_counter() - started, 1)
        result.usage = usage.as_dict()
        result.cost_usd = brain.cost_usd(usage)
        if session:
            state = await session.final_state()
            result.final_url = state["url"]
            result.criteria_met = await _criteria(cfg, session, state)
            result.funnel = _funnel(cfg, session)
            for name in ("visited", "actions", "page_metrics", "a11y", "console_errors", "http_errors",
                         "failed_requests", "slow_requests", "dialogs", "left_site", "clicks", "screenshots"):
                setattr(result, name, getattr(session, name))
            await session.close()
        if cfg.generate_tests and (result.task_completed or result.criteria_met) and result.actions:
            path = ctx.artifacts_dir / "tests" / f"test_{bot_id.replace('-', '_')}.py"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(codegen.playwright_test(result, cfg), encoding="utf-8")
            result.test_script = ctx.url(f"tests/{path.name}")
    ctx.emit("bot_finished", {"bot_id": bot_id, "persona": persona.name, "status": result.status,
                              "task_completed": result.task_completed, "ux_rating": result.ux_rating,
                              "steps": result.steps, "issues": len(result.issues), "error": result.error,
                              "cost_usd": result.cost_usd})
    return result


class Stopped(Exception):
    pass


async def _think(ctx: RunContext, answer):
    """Wait for the brain, but let the Stop button win: a busy provider can keep us waiting for a minute."""
    thinking, stop = asyncio.ensure_future(answer), asyncio.ensure_future(ctx.cancelled.wait())
    try:
        await asyncio.wait({thinking, stop}, return_when=asyncio.FIRST_COMPLETED)
        if thinking.done():
            return thinking.result()
        raise Stopped
    finally:
        thinking.cancel()
        stop.cancel()


def a_get(args: dict, key: str, default: str) -> str:
    v = args.get(key)
    return str(v) if v not in (None, "") else default


async def _criteria(cfg: ExploreConfig, session: BrowserSession, state: dict) -> bool | None:
    if not cfg.success_criteria:
        return None
    all_text = state["text"] + "\n".join(session.page_texts.values())
    for c in cfg.success_criteria:
        if c.type == "url_contains" and not any(c.value in u for u in session.visited + [state["url"]]):
            return False
        if c.type == "text_present" and c.value.lower() not in all_text.lower():
            return False
        if c.type == "element_present" and not await session.element_present(c.value):
            return False
    return True


def _funnel(cfg: ExploreConfig, session: BrowserSession) -> list[bool]:
    reached = []
    texts = "\n".join(session.page_texts.values()).lower()
    for step in cfg.funnel:
        ok = True
        if step.url_contains:
            ok = ok and any(step.url_contains in u for u in session.visited)
        if step.text_present:
            ok = ok and step.text_present.lower() in texts
        reached.append(ok)
    return reached


async def run_explore(ctx: RunContext, cfg: ExploreConfig) -> dict:
    pool = resolve_pool(ctx.store, cfg.persona_ids, cfg.personas)
    squad = build_squad(cfg.bots, pool, cfg.distribution, cfg.seed)
    brain = get_brain(cfg.brain, ctx.settings, seed=cfg.seed)
    budget = Budget(cfg.budget.max_total_tokens, cfg.budget.max_cost_usd, brain)
    sem = asyncio.Semaphore(cfg.parallel)
    done = 0
    ctx.emit("run_info", {"bots": len(squad), "brain": brain.describe(), "personas": sorted({b["persona"].name for b in squad})})

    async with async_playwright() as pw:
        browser, channel = await launch_browser(pw, cfg.browser, cfg.headless)
        ctx.emit("browser", {"channel": channel})

        async def one(i: int, bot: dict) -> BotResult:
            nonlocal done
            async with sem:
                if ctx.cancelled.is_set() or budget.exceeded():
                    r = BotResult(bot_id=bot["bot_id"], persona={"id": bot["persona"].id, "name": bot["persona"].name},
                                  status="cancelled" if ctx.cancelled.is_set() else "budget")
                else:
                    r = await run_bot(ctx, browser, bot, cfg, brain, budget, i)
            done += 1
            ctx.emit("progress", {"done": done, "total": len(squad), "tokens": budget.usage.total, "cost_usd": budget.cost})
            return r

        try:
            # small random stagger so bots don't all hit the site in the same millisecond
            rng = random.Random(cfg.seed)
            order = list(enumerate(squad))
            results = await asyncio.gather(*(_staggered(one, i, b, rng.uniform(0, 0.5 * min(i, cfg.parallel))) for i, b in order))
        finally:
            await browser.close()

    summary = analysis.explore_summary(cfg, [r.to_dict() for r in results], brain, budget.usage)
    if cfg.ai_insights and brain.uses_ai and not ctx.cancelled.is_set():
        ctx.emit("phase", {"phase": "insights"})
        try:
            insights, usage = await analysis.ai_insights(brain, cfg, summary)
            budget.add(usage)
            summary["insights"] = insights
            summary["usage"] = budget.usage.as_dict()
            summary["cost_usd"] = budget.cost
        except BrainError as e:
            summary["insights_error"] = str(e)
    return summary


async def _staggered(fn, i, bot, delay):
    await asyncio.sleep(delay)
    return await fn(i, bot)


def journeys(summary: dict) -> list[list[str]]:
    """Paths each bot visited (for turning explore sessions into load scenarios)."""
    out = []
    for bot in summary.get("bots", []):
        paths = []
        for url in bot.get("visited", []):
            p = urlparse(url)
            path = (p.path or "/") + (f"?{p.query}" if p.query else "")
            if not paths or paths[-1] != path:
                paths.append(path)
        if paths:
            out.append(paths)
    return out


__all__ = ["run_explore", "run_bot", "BotResult", "journeys", "page_key"]
