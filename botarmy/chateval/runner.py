"""AI product tester: persona bots chat with your chatbot / AI agent API, and a judge
model scores every answer (correct? helpful? hallucinated?) against what you expected.

Made for things like a data-analyst agent: give it questions with known answers, and
see which personas get wrong or confusing replies.
"""

import asyncio
import json
import random
import time
import uuid

import httpx

from botarmy.brains import get_brain
from botarmy.brains.base import Brain, BrainError, Usage
from botarmy.config import BOT_HEADER, BOT_UA_TAG
from botarmy.load.histogram import Histogram
from botarmy.load.plan import json_path
from botarmy.models import ChatEvalConfig, EvalCase, Persona
from botarmy.netutil import direct_local_url
from botarmy.personas import describe, resolve_pool
from botarmy.runs.context import RunContext

VERDICT_SCHEMA = {
    "type": "object",
    "properties": {
        "correct": {"type": "boolean", "description": "Does the reply give the expected answer/facts?"},
        "correctness": {"type": "integer", "description": "1-5"},
        "helpfulness": {"type": "integer", "description": "1-5"},
        "clarity": {"type": "integer", "description": "1-5, for this persona"},
        "hallucination": {"type": "boolean", "description": "Did it state made-up or wrong facts confidently?"},
        "persona_satisfied": {"type": "boolean"},
        "reasoning": {"type": "string", "description": "1-3 sentences"},
    },
}

JUDGE_SYSTEM = ("You are a strict evaluator of AI assistant answers. Compare the assistant's replies with the "
                "expected answer. Wrong numbers or facts mean correct=false even if the tone is good.")


def render_body(template: str, message: str, session_id: str, history: list) -> dict:
    escaped = json.dumps(message)[1:-1]
    text = (template.replace("{{message}}", escaped).replace("{{session_id}}", session_id)
            .replace("{{history_json}}", json.dumps(history)))
    return json.loads(text)


async def ask(http: httpx.AsyncClient, cfg: ChatEvalConfig, message: str, session_id: str, history: list) -> dict:
    ep = cfg.endpoint
    t0 = time.perf_counter()
    try:
        if ep.method == "GET":
            resp = await http.get(ep.url, params={"message": message, "session_id": session_id}, headers=ep.headers)
        else:
            resp = await http.post(ep.url, json=render_body(ep.body_template, message, session_id, history), headers=ep.headers)
        ms = (time.perf_counter() - t0) * 1000
        try:
            answer = json_path(resp.json(), ep.response_path)
            answer = answer if isinstance(answer, str) else json.dumps(answer)
        except ValueError:
            answer = resp.text
        return {"answer": (answer or "")[:5000], "status": resp.status_code, "latency_ms": round(ms, 1),
                "error": None if resp.status_code < 400 else f"HTTP {resp.status_code}"}
    except httpx.HTTPError as e:
        return {"answer": "", "status": None, "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
                "error": type(e).__name__}
    except (json.JSONDecodeError, ValueError) as e:
        return {"answer": "", "status": None, "latency_ms": 0, "error": f"Bad body template: {e}"}


async def run_case(ctx: RunContext, cfg: ChatEvalConfig, http, brain: Brain, judge: Brain, case: EvalCase,
                   persona: Persona, usage: Usage) -> dict:
    persona_text = describe(persona)
    question = case.question
    if cfg.rephrase and brain.uses_ai:
        q, u = await brain.complete_text(
            f"You are this person:\n{persona_text}\nYou are typing a message to an AI assistant.",
            f"Rewrite this question the way you would really type it (your language, style, typos). Keep the meaning.\n"
            f"Question: {case.question}\nReply with the message only.")
        usage.add(u)
        question = q.strip().strip('"') or case.question
    session_id = uuid.uuid4().hex[:12]
    turns, history = [], []
    message = question
    for i in range(1 + case.follow_ups):
        res = await ask(http, cfg, message, session_id, history)
        turns.append({"user": message, **res})
        history += [{"role": "user", "content": message}, {"role": "assistant", "content": res["answer"]}]
        if res["error"] or i == case.follow_ups or not brain.uses_ai:
            break
        convo = "\n".join(f"You: {t['user']}\nAssistant: {t['answer']}" for t in turns)
        message, u = await brain.complete_text(
            f"You are this person:\n{persona_text}",
            f"You are chatting with an AI assistant about: {case.question}\n\n{convo}\n\n"
            "Write your next message: a natural follow-up, a clarification, or push back if the answer seemed wrong "
            "or confusing. Reply with the message only.")
        usage.add(u)
    replies = "\n".join(t["answer"] for t in turns)
    low = replies.lower()
    missing = [m for m in case.must_include if m.lower() not in low]
    forbidden = [m for m in case.must_not_include if m.lower() in low]
    errors = [t["error"] for t in turns if t["error"]]
    verdict = None
    if judge.uses_ai and not errors:
        convo = "\n".join(f"User: {t['user']}\nAssistant: {t['answer']}" for t in turns)
        verdict, u = await judge.complete_json(
            JUDGE_SYSTEM,
            f"Original question: {case.question}\nExpected answer / facts: {case.expected or '(not given: judge plausibility)'}\n"
            f"The user is: {persona.name} ({persona.tech_skill}/5 tech skill, language {persona.language})\n\n"
            f"Conversation:\n{convo}", VERDICT_SCHEMA)
        usage.add(u)
    passed = not errors and not missing and not forbidden and (verdict is None or bool(verdict.get("correct")))
    return {"case_id": case.id, "question": case.question, "asked_as": question, "persona": persona.name,
            "persona_id": persona.id, "turns": turns, "missing": missing, "forbidden": forbidden,
            "errors": errors, "verdict": verdict, "passed": passed}


async def run_chat_eval(ctx: RunContext, cfg: ChatEvalConfig) -> dict:
    pool = resolve_pool(ctx.store, cfg.persona_ids, [])
    brain = get_brain(cfg.brain, ctx.settings, seed=cfg.seed)
    judge = get_brain(cfg.judge, ctx.settings) if cfg.judge else brain
    rng = random.Random(cfg.seed)
    jobs = []
    for i, case in enumerate(cfg.cases):
        case.id = case.id or f"case_{i + 1:03d}"
        for persona in rng.sample(pool, k=min(cfg.personas_per_case, len(pool))):
            jobs.append((case, persona))
    usage = Usage()
    sem = asyncio.Semaphore(cfg.parallel)
    done = 0
    ctx.emit("run_info", {"cases": len(cfg.cases), "conversations": len(jobs), "brain": brain.describe(),
                          "judge": judge.describe()})
    shown_url = cfg.endpoint.url
    cfg.endpoint.url, local = await direct_local_url(shown_url)
    headers = {"User-Agent": BOT_UA_TAG, BOT_HEADER: ctx.run_id, **local}
    async with httpx.AsyncClient(timeout=cfg.timeout_s, headers=headers) as http:
        async def one(case, persona):
            nonlocal done
            async with sem:
                if ctx.cancelled.is_set():
                    return None
                try:
                    r = await run_case(ctx, cfg, http, brain, judge, case, persona, usage)
                except BrainError as e:
                    r = {"case_id": case.id, "question": case.question, "persona": persona.name, "turns": [],
                         "errors": [str(e)], "passed": False, "verdict": None, "missing": [], "forbidden": []}
            done += 1
            ctx.emit("chat_result", {"case_id": r["case_id"], "persona": r["persona"], "passed": r["passed"],
                                     "answer": (r["turns"][0]["answer"][:300] if r["turns"] else ""),
                                     "errors": r["errors"]})
            ctx.emit("progress", {"done": done, "total": len(jobs), "tokens": usage.total, "cost_usd": brain.cost_usd(usage)})
            return r
        results = [r for r in await asyncio.gather(*(one(c, p) for c, p in jobs)) if r]
    cfg.endpoint.url = shown_url
    return chat_summary(cfg, results, brain, judge, usage)


def _avg(values):
    values = [v for v in values if isinstance(v, (int, float)) and not isinstance(v, bool)]
    return round(sum(values) / len(values), 2) if values else None


def chat_summary(cfg: ChatEvalConfig, results: list[dict], brain: Brain, judge: Brain, usage: Usage) -> dict:
    lat = Histogram()
    for r in results:
        for t in r["turns"]:
            lat.add(t["latency_ms"])
    verdicts = [r["verdict"] for r in results if r.get("verdict")]
    by_case, by_persona = {}, {}
    for r in results:
        c = by_case.setdefault(r["case_id"], {"case_id": r["case_id"], "question": r["question"], "runs": 0, "passed": 0})
        c["runs"] += 1
        c["passed"] += r["passed"]
        p = by_persona.setdefault(r["persona"], {"persona": r["persona"], "runs": 0, "passed": 0})
        p["runs"] += 1
        p["passed"] += r["passed"]
    for d in list(by_case.values()) + list(by_persona.values()):
        d["pass_rate"] = round(d["passed"] / d["runs"], 3) if d["runs"] else None
    n = len(results)
    passed = sum(r["passed"] for r in results)
    cost = brain.cost_usd(usage) if brain is judge else None
    return {
        "kind": "chat_eval",
        "headline": {"conversations": n, "pass_rate": round(passed / n, 3) if n else 0,
                     "p95_ms": lat.percentile(95), "hallucinations": sum(1 for v in verdicts if v.get("hallucination"))},
        "endpoint": cfg.endpoint.url, "brain": brain.describe(), "judge": judge.describe(),
        "conversations": n, "passed": passed, "pass_rate": round(passed / n, 3) if n else 0,
        "scores": {k: _avg([v.get(k) for v in verdicts]) for k in ("correctness", "helpfulness", "clarity")},
        "hallucinations": sum(1 for v in verdicts if v.get("hallucination")),
        "latency_ms": {"avg": lat.avg, "p50": lat.percentile(50), "p95": lat.percentile(95), "max": round(lat.max, 1)},
        "errors": sum(1 for r in results if r["errors"]),
        "by_case": sorted(by_case.values(), key=lambda d: d["pass_rate"] or 0),
        "by_persona": sorted(by_persona.values(), key=lambda d: d["pass_rate"] or 0),
        "failures": [r for r in results if not r["passed"]][:200],
        "results": results,
        "usage": usage.as_dict(), "cost_usd": cost,
    }
