"""Turn raw bot results into findings: issues (bot-reported + automatic), persona and
device breakdowns, funnel drop-off, per-page performance/accessibility, heatmap data,
and (optionally) AI insights: clusters, executive summary, top fixes."""

import re
import statistics
from collections import defaultdict

from botarmy.brains.base import Brain, Usage
from botarmy.browser.session import page_key
from botarmy.models import ExploreConfig

SEV_RANK = {"critical": 4, "high": 3, "medium": 2, "low": 1}
PERF_LIMITS = {"lcp_ms": 2500, "load_ms": 4000, "ttfb_ms": 800}


def _norm(text: str) -> str:
    words = re.sub(r"[^a-z0-9 ]+", " ", text.lower()).split()
    return " ".join(words[:8])


def _avg(values):
    values = [v for v in values if isinstance(v, (int, float))]
    return round(statistics.fmean(values), 2) if values else None


def nps_score(values: list[int]) -> float | None:
    values = [v for v in values if isinstance(v, int)]
    if not values:
        return None
    promoters = sum(v >= 9 for v in values)
    detractors = sum(v <= 6 for v in values)
    return round(100 * (promoters - detractors) / len(values), 1)


def _issue(issues: dict, key: str, **fields) -> None:
    """Add or merge one finding."""
    item = issues.get(key)
    if not item:
        item = {"id": f"iss_{len(issues) + 1:03d}", **{k: v for k, v in fields.items() if not k.startswith("_")},
                "count": 0, "personas": [], "bots": [], "screenshots": []}
        issues[key] = item
    item["count"] += 1
    if fields.get("_persona") and fields["_persona"] not in item["personas"]:
        item["personas"].append(fields["_persona"])
    if fields.get("_bot") and fields["_bot"] not in item["bots"]:
        item["bots"].append(fields["_bot"])
    if fields.get("_shot") and len(item["screenshots"]) < 4:
        item["screenshots"].append(fields["_shot"])
    if SEV_RANK.get(fields.get("severity"), 0) > SEV_RANK.get(item.get("severity"), 0):
        item["severity"] = fields["severity"]


def collect_issues(bots: list[dict]) -> list[dict]:
    issues: dict[str, dict] = {}
    for b in bots:
        who = b["persona"].get("name", "")
        dev = b["persona"].get("device", "")
        for i in b.get("issues", []):
            _issue(issues, "bot:" + _norm(i["title"] or i["description"]), source="bot", severity=i["severity"],
                   category=i["category"], title=i["title"], description=i["description"], page=i["page"],
                   _persona=who, _bot=b["bot_id"], _shot=i.get("screenshot"))
        for e in b.get("http_errors", []):
            sev = "high" if e["status"] >= 500 else "medium"
            _issue(issues, f"http:{e['status']}:{e['url']}", source="auto", severity=sev, category="bug",
                   title=f"HTTP {e['status']} on {e['url'].split('?')[0][-80:]}",
                   description=f"{e['method']} {e['url']} returned {e['status']} (seen on page {e['page']})",
                   page=e["page"], _persona=who, _bot=b["bot_id"])
        for e in b.get("console_errors", []):
            _issue(issues, "console:" + e["text"][:120], source="auto", severity="medium", category="bug",
                   title="JavaScript error: " + e["text"][:80], description=e["text"], page=e["url"],
                   _persona=who, _bot=b["bot_id"])
        for e in b.get("failed_requests", []):
            if "ERR_ABORTED" in e["error"]:
                continue
            _issue(issues, f"failed:{e['url']}", source="auto", severity="medium", category="bug",
                   title="Request failed: " + e["url"].split("?")[0][-80:], description=f"{e['url']}: {e['error']}",
                   page="", _persona=who, _bot=b["bot_id"])
        for e in b.get("slow_requests", []):
            _issue(issues, f"slow:{e['url'].split('?')[0]}", source="auto", severity="low", category="performance",
                   title="Slow request: " + e["url"].split("?")[0][-80:], description=f"{e['url']} took {e['ms']} ms",
                   page="", _persona=who, _bot=b["bot_id"])
        for page, findings in (b.get("a11y") or {}).items():
            for f in findings:
                key = f"a11y:{f['rule']}:{page}" + (f":{dev}" if f["rule"] in ("horizontal-overflow", "tap-target") else "")
                cat = "ux" if f["rule"] == "horizontal-overflow" else "accessibility"
                _issue(issues, key, source="auto", severity=f["severity"], category=cat,
                       title=f"{f['help']} ({f['count']}x)" + (f" on {dev}" if f["rule"] in ("horizontal-overflow", "tap-target") else ""),
                       description="; ".join(f.get("examples", [])), page=page, rule=f["rule"],
                       _persona=who, _bot=b["bot_id"])
        for page, m in (b.get("page_metrics") or {}).items():
            for metric, limit in PERF_LIMITS.items():
                if isinstance(m.get(metric), (int, float)) and m[metric] > limit:
                    _issue(issues, f"perf:{metric}:{page}:{b['persona'].get('network')}", source="auto", severity="medium",
                           category="performance",
                           title=f"Slow {metric.replace('_ms', '').upper()} ({m[metric]} ms) on {b['persona'].get('network')}",
                           description=f"{page}: {metric} = {m[metric]} ms (limit {limit} ms)", page=page,
                           _persona=who, _bot=b["bot_id"])
            if isinstance(m.get("cls"), (int, float)) and m["cls"] > 0.1:
                _issue(issues, f"perf:cls:{page}", source="auto", severity="low", category="performance",
                       title=f"Layout shifts while loading (CLS {m['cls']})", description=page, page=page,
                       _persona=who, _bot=b["bot_id"])
        for url in b.get("left_site", []):
            _issue(issues, f"left:{url.split('?')[0]}", source="auto", severity="low", category="ux",
                   title="Link leads off-site: " + url.split("?")[0][-80:], description=url, page="",
                   _persona=who, _bot=b["bot_id"])
    out = list(issues.values())
    out.sort(key=lambda x: (-SEV_RANK.get(x["severity"], 0), -x["count"]))
    return out


def explore_summary(cfg: ExploreConfig, bots: list[dict], brain: Brain, usage: Usage) -> dict:
    n = len(bots)
    completed = [b for b in bots if b["task_completed"]]
    ratings = [b["ux_rating"] for b in bots if b.get("ux_rating")]
    npss = [b["nps"] for b in bots if b.get("nps") is not None]
    criteria = [b["criteria_met"] for b in bots if b.get("criteria_met") is not None]
    issues = collect_issues(bots)

    by_persona: dict[str, list] = defaultdict(list)
    by_device: dict[str, list] = defaultdict(list)
    for b in bots:
        by_persona[b["persona"].get("name", "?")].append(b)
        by_device[b["persona"].get("device", "?")].append(b)

    def group_stats(groups):
        return [{"name": k, "bots": len(v), "completed": sum(x["task_completed"] for x in v),
                 "completion_rate": round(sum(x["task_completed"] for x in v) / len(v), 3),
                 "avg_rating": _avg([x.get("ux_rating") for x in v]), "nps": nps_score([x.get("nps") for x in v]),
                 "avg_steps": _avg([x["steps"] for x in v]), "avg_duration_s": _avg([x["duration_s"] for x in v])}
                for k, v in sorted(groups.items())]

    funnel = []
    for i, step in enumerate(cfg.funnel):
        reached = sum(1 for b in bots if len(b.get("funnel", [])) > i and b["funnel"][i])
        funnel.append({"name": step.name, "reached": reached, "rate": round(reached / n, 3) if n else 0})

    pages: dict[str, dict] = {}
    for b in bots:
        for url in b.get("visited", []):
            key = page_key(url)
            pages.setdefault(key, {"page": key, "visits": 0, "metrics": [], "clicks": [], "a11y_findings": 0})
            pages[key]["visits"] += 1
        for key, m in (b.get("page_metrics") or {}).items():
            pages.setdefault(key, {"page": key, "visits": 0, "metrics": [], "clicks": [], "a11y_findings": 0})
            if m:
                pages[key]["metrics"].append({**m, "device": b["persona"].get("device"), "network": b["persona"].get("network")})
        for key, pts in (b.get("clicks") or {}).items():
            pages.setdefault(key, {"page": key, "visits": 0, "metrics": [], "clicks": [], "a11y_findings": 0})
            pages[key]["clicks"].extend({**p, "device": b["persona"].get("device")} for p in pts)
        for key, f in (b.get("a11y") or {}).items():
            if key in pages:
                pages[key]["a11y_findings"] = max(pages[key]["a11y_findings"], sum(x["count"] for x in f))
    for p in pages.values():
        ms = p.pop("metrics")
        p["perf"] = {k: _avg([m.get(k) for m in ms]) for k in ("ttfb_ms", "dom_content_loaded_ms", "load_ms", "lcp_ms", "cls", "transfer_kb")}

    sev_counts = {s: sum(1 for i in issues if i["severity"] == s) for s in SEV_RANK}
    cost = brain.cost_usd(usage)
    headline = {"bots": n, "completion_rate": round(len(completed) / n, 3) if n else 0,
                "avg_rating": _avg(ratings), "issues": sev_counts, "cost_usd": cost}
    return {
        "kind": "explore",
        "headline": headline,
        "url": cfg.url, "task": cfg.task, "brain": brain.describe(),
        "bots_total": n,
        "completed": len(completed),
        "completion_rate": headline["completion_rate"],
        "criteria_met_rate": round(sum(criteria) / len(criteria), 3) if criteria else None,
        "avg_rating": _avg(ratings),
        "nps": nps_score(npss),
        "avg_steps": _avg([b["steps"] for b in bots]),
        "avg_duration_s": _avg([b["duration_s"] for b in bots]),
        "status_counts": {s: sum(1 for b in bots if b["status"] == s) for s in {b["status"] for b in bots}},
        "issues": issues,
        "issue_counts": sev_counts,
        "by_persona": group_stats(by_persona),
        "by_device": group_stats(by_device),
        "funnel": funnel,
        "pages": sorted(pages.values(), key=lambda p: -p["visits"]),
        "quotes": [{"persona": b["persona"].get("name"), "quote": b["quote"], "rating": b.get("ux_rating")}
                   for b in bots if b.get("quote")],
        "suggestions": [s for b in bots for s in b.get("suggestions", [])][:100],
        "test_scripts": [b["test_script"] for b in bots if b.get("test_script")],
        "usage": usage.as_dict(),
        "cost_usd": cost,
        "bots": bots,
    }


INSIGHT_SCHEMA = {
    "type": "object",
    "properties": {
        "executive_summary": {"type": "string", "description": "4-6 sentences for the product owner"},
        "risk_level": {"type": "string", "enum": ["low", "medium", "high"]},
        "top_fixes": {"type": "array", "items": {"type": "object", "properties": {
            "title": {"type": "string"}, "why": {"type": "string"}, "how": {"type": "string"},
            "impact": {"type": "string", "enum": ["high", "medium", "low"]}}}},
        "clusters": {"type": "array", "items": {"type": "object", "properties": {
            "title": {"type": "string"}, "severity": {"type": "string", "enum": ["critical", "high", "medium", "low"]},
            "issue_ids": {"type": "array", "items": {"type": "string"}},
            "personas_affected": {"type": "array", "items": {"type": "string"}},
            "recommendation": {"type": "string"}}}},
        "strengths": {"type": "array", "items": {"type": "string"}},
    },
}


async def ai_insights(brain: Brain, cfg: ExploreConfig, summary: dict) -> tuple[dict, Usage]:
    lines = [f"Website: {cfg.url}", f"Task given to test users: {cfg.task}",
             f"Bots: {summary['bots_total']}, completed: {summary['completed']}, avg UX rating: {summary['avg_rating']} out of 10, NPS: {summary['nps']} (scale -100 to +100)",
             "", "Per persona:"]
    for p in summary["by_persona"]:
        lines.append(f"- {p['name']}: {p['completed']}/{p['bots']} completed, rating {p['avg_rating']} out of 10")
    lines += ["", "Issues (id | severity | source | title | personas | count):"]
    for i in summary["issues"][:120]:
        lines.append(f"- {i['id']} | {i['severity']} | {i['source']} | {i['title']} | {', '.join(i['personas'][:4])} | {i['count']}"
                     + (f" | {i['description'][:160]}" if i["source"] == "bot" else ""))
    lines += ["", "User quotes:"] + [f"- {q['persona']}: {q['quote']}" for q in summary["quotes"][:40]]
    if summary["funnel"]:
        lines += ["", "Funnel:"] + [f"- {f['name']}: {f['reached']} reached" for f in summary["funnel"]]
    system = ("You are a senior UX researcher and QA lead. Analyse synthetic user test results. Group duplicate "
              "issues into clusters (use the given issue ids), rank what to fix first by user impact, and be concrete.")
    return await brain.complete_json(system, "\n".join(lines), INSIGHT_SCHEMA)
