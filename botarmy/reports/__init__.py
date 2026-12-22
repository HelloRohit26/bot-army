"""Reports: Markdown (readable anywhere), self-contained HTML with charts (shareable), JSON (raw)."""

import html
import json
from pathlib import Path


def _pct(v) -> str:
    return "n/a" if v is None else f"{v:.0%}"


def _n(v, suffix="") -> str:
    return "n/a" if v is None else f"{v}{suffix}"


def _table(rows: list[dict], cols: list[tuple[str, str]]) -> list[str]:
    if not rows:
        return ["_none_", ""]
    out = ["| " + " | ".join(h for h, _ in cols) + " |", "|" + "---|" * len(cols)]
    for r in rows:
        out.append("| " + " | ".join(str(r.get(k, "")).replace("|", "/").replace("\n", " ")[:160] for _, k in cols) + " |")
    return out + [""]


# ------------------------------------------------------------------ markdown


def _md_explore(s: dict) -> list[str]:
    lines = [f"- **Site:** {s['url']}", f"- **Task:** {s['task']}",
             f"- **Brain:** {s['brain']['provider']} / {s['brain']['model']}",
             f"- **Bots:** {s['bots_total']}, completed {s['completed']} ({_pct(s['completion_rate'])})",
             f"- **Avg UX rating:** {_n(s['avg_rating'], '/10')}  |  **NPS:** {_n(s['nps'])}",
             f"- **Issues:** " + ", ".join(f"{k} {v}" for k, v in s["issue_counts"].items()),
             f"- **Cost:** {'$%.4f' % s['cost_usd'] if s.get('cost_usd') is not None else 'n/a'} "
             f"({sum(s['usage'].values()):,} tokens)", ""]
    ins = s.get("insights")
    if ins:
        lines += ["## AI insights", "", ins.get("executive_summary", ""), "", f"Risk level: **{ins.get('risk_level', '?')}**", "",
                  "### Fix these first", ""]
        lines += [f"{i}. **{f['title']}** ({f.get('impact', '?')} impact): {f.get('why', '')} _How:_ {f.get('how', '')}"
                  for i, f in enumerate(ins.get("top_fixes", []), 1)]
        if ins.get("strengths"):
            lines += ["", "### What works", ""] + [f"- {x}" for x in ins["strengths"]]
        lines.append("")
    lines += ["## Issues", ""] + _table(s["issues"][:100], [("Severity", "severity"), ("Source", "source"), ("Category", "category"),
                                                           ("Issue", "title"), ("Count", "count"), ("Page", "page")])
    lines += ["## By persona", ""] + _table(s["by_persona"], [("Persona", "name"), ("Bots", "bots"), ("Completed", "completed"),
                                                              ("Rating", "avg_rating"), ("NPS", "nps"), ("Avg steps", "avg_steps")])
    lines += ["## By device", ""] + _table(s["by_device"], [("Device", "name"), ("Bots", "bots"), ("Completed", "completed"),
                                                            ("Rating", "avg_rating")])
    if s["funnel"]:
        lines += ["## Funnel", ""] + _table(s["funnel"], [("Step", "name"), ("Reached", "reached"), ("Rate", "rate")])
    lines += ["## Pages", ""] + _table([{**p, **{k: v for k, v in p["perf"].items()}} for p in s["pages"][:30]],
                                       [("Page", "page"), ("Visits", "visits"), ("LCP ms", "lcp_ms"), ("Load ms", "load_ms"),
                                        ("KB", "transfer_kb"), ("A11y findings", "a11y_findings")])
    if s["quotes"]:
        lines += ["## What the users said", ""] + [f"- **{q['persona']}** ({_n(q['rating'], '/10')}): \"{q['quote']}\"" for q in s["quotes"]] + [""]
    if s["test_scripts"]:
        lines += ["## Generated regression tests", ""] + [f"- {t}" for t in s["test_scripts"]] + [""]
    return lines


def _md_load(s: dict) -> list[str]:
    m = s["metrics"]
    bp = s["breaking_point"]
    lines = [f"- **Target:** {s['target']}  |  **Pattern:** {s['pattern']}  |  **Workers:** {s['workers']}",
             f"- **Users:** peak {s['peak_users']} (planned {s['users_planned']}), duration {s['duration_s']}s",
             f"- **Requests:** {s['total_requests']:,} ({m['rps']} req/s), iterations {s['iterations']:,}",
             f"- **Latency:** avg {m['avg_ms']} ms, p50 {m['p50_ms']}, p95 {m['p95_ms']}, p99 {m['p99_ms']}, max {m['max_ms']}",
             f"- **Errors:** {m['error_rate']:.2%} (server failures {m['server_failure_rate']:.2%})",
             f"- **Verdict:** {s['verdict'] or 'no thresholds set'}", ""]
    if s.get("stopped_early"):
        lines += [f"> {s['stopped_early']}", ""]
    lines += ["## Breaking point", "",
              (f"Trouble started at **~{bp['users']} users** (second {bp['second']}, {bp['reason']}: "
               f"server failure rate {bp['server_failure_rate']:.0%}, p95 {bp['p95_ms']} ms). "
               f"Highest load before that: {bp['last_stable_users']} users." if bp else
               "Not reached: server failures stayed low and p95 stayed under the limit."), ""]
    if s["thresholds"]:
        lines += ["## Thresholds", ""] + _table([{**t, "result": "PASS" if t["passed"] else "FAIL"} for t in s["thresholds"]],
                                              [("Metric", "metric"), ("Rule", "op"), ("Limit", "value"), ("Actual", "actual"), ("Result", "result")])
    lines += ["## Endpoints", ""] + _table(s["endpoints"], [("Endpoint", "name"), ("Requests", "requests"), ("Errors", "errors"),
                                                            ("RPS", "rps"), ("p50", "p50_ms"), ("p95", "p95_ms"), ("p99", "p99_ms")])
    if s["checks"]:
        lines += ["## Checks", ""] + _table(s["checks"], [("Check", "name"), ("Passed", "passed"), ("Failed", "failed"), ("Rate", "pass_rate")])
    lines += ["## Status codes", ""] + [f"- `{k}`: {v:,}" for k, v in s["status_counts"].items()] + [""]
    tl = s["timeline"]
    step = max(1, len(tl) // 120)
    lines += ["## Timeline", ""] + _table(tl[::step], [("Second", "second"), ("Users", "users"), ("Requests", "requests"),
                                                       ("Errors", "errors"), ("Server failures", "server_failures"), ("p95 ms", "p95_ms")])
    return lines


def _md_chat(s: dict) -> list[str]:
    lines = [f"- **Endpoint:** {s['endpoint']}", f"- **Conversations:** {s['conversations']}, passed {s['passed']} ({_pct(s['pass_rate'])})",
             f"- **Scores (1-5):** correctness {_n(s['scores']['correctness'])}, helpfulness {_n(s['scores']['helpfulness'])}, clarity {_n(s['scores']['clarity'])}",
             f"- **Hallucinations:** {s['hallucinations']}  |  **Errors:** {s['errors']}",
             f"- **Latency:** p50 {s['latency_ms']['p50']} ms, p95 {s['latency_ms']['p95']} ms", ""]
    lines += ["## By question", ""] + _table(s["by_case"], [("Case", "case_id"), ("Question", "question"), ("Runs", "runs"), ("Pass rate", "pass_rate")])
    lines += ["## By persona", ""] + _table(s["by_persona"], [("Persona", "persona"), ("Runs", "runs"), ("Pass rate", "pass_rate")])
    lines += ["## Failures", ""]
    for f in s["failures"][:40]:
        ans = f["turns"][0]["answer"] if f["turns"] else ""
        why = (f.get("verdict") or {}).get("reasoning") or ", ".join(
            ([f"missing {f['missing']}"] if f["missing"] else []) + ([f"forbidden {f['forbidden']}"] if f["forbidden"] else []) + f["errors"])
        lines += [f"- **{f['case_id']}** as _{f['persona']}_: \"{f.get('asked_as', f['question'])}\"", f"  - Answer: {ans[:300]}", f"  - Why it failed: {why}"]
    return lines + [""]


def render_markdown(run: dict) -> str:
    s = run.get("summary") or {}
    lines = [f"# Bot Army report: {run.get('name') or run['id']}", "",
             f"_Run `{run['id']}` · {run['kind']} · status {run['status']}_", ""]
    if run.get("error"):
        lines += [f"> Error: {run['error']}", ""]
    kind = s.get("kind")
    if kind == "explore":
        lines += _md_explore(s)
    elif kind == "load":
        lines += _md_load(s)
    elif kind == "chat_eval":
        lines += _md_chat(s)
    elif kind == "hybrid":
        lines += ["## Part 1: smart bots explore", ""] + _md_explore(s["explore"])
        lines += ["## Part 2: load test built from their journeys", ""] + _md_load(s["load"])
    return "\n".join(lines)


# ------------------------------------------------------------------ html


def _svg_lines(points: list[dict], series: list[tuple[str, str, str]], height: int = 220) -> str:
    """Tiny dependency-free line chart. series: (key, label, color)."""
    if not points:
        return ""
    w, h, pad = 760, height, 36
    xs = [p["second"] for p in points]
    x0, x1 = min(xs), max(xs) or 1
    out = [f'<svg viewBox="0 0 {w} {h}" class="chart" role="img">']
    for i, (key, label, color) in enumerate(series):
        vals = [p.get(key) or 0 for p in points]
        top = max(vals) or 1
        pts = " ".join(f"{pad + (p['second'] - x0) / max(1, x1 - x0) * (w - 2 * pad):.1f},"
                       f"{h - pad - (v / top) * (h - 2 * pad):.1f}" for p, v in zip(points, vals))
        out.append(f'<polyline fill="none" stroke="{color}" stroke-width="2" points="{pts}"/>')
        out.append(f'<text x="{pad + i * 190}" y="16" fill="{color}" font-size="12">{html.escape(label)} (max {top:g})</text>')
    out.append(f'<text x="{pad}" y="{h - 8}" font-size="11" fill="#666">seconds 0 to {x1}</text></svg>')
    return "".join(out)


def _md_to_html(md: str) -> str:
    """Minimal Markdown rendering for our own report format (headings, lists, tables, bold)."""
    import re
    out, in_table, in_list = [], False, False
    for line in md.splitlines():
        esc = html.escape(line)
        esc = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", esc)
        esc = re.sub(r"`(.+?)`", r"<code>\1</code>", esc)
        esc = re.sub(r"(/artifacts/[^\s<|]+\.jpg)", r'<a href="\1" target="_blank">screenshot</a>', esc)
        if line.startswith("|"):
            cells = [c.strip() for c in esc.strip("|").split("|")]
            if set(line.replace("|", "").strip()) <= {"-"}:
                continue
            if not in_table:
                out.append("<table><tr>" + "".join(f"<th>{c}</th>" for c in cells) + "</tr>")
                in_table = True
            else:
                out.append("<tr>" + "".join(f"<td>{c}</td>" for c in cells) + "</tr>")
            continue
        if in_table:
            out.append("</table>")
            in_table = False
        if line.startswith(("- ", "  - ")) or re.match(r"^\d+\. ", line):
            if not in_list:
                out.append("<ul>")
                in_list = True
            out.append(f"<li>{re.sub(r'^(\s*-|\d+\.) ', '', esc)}</li>")
            continue
        if in_list:
            out.append("</ul>")
            in_list = False
        if line.startswith("### "):
            out.append(f"<h3>{esc[4:]}</h3>")
        elif line.startswith("## "):
            out.append(f"<h2>{esc[3:]}</h2>")
        elif line.startswith("# "):
            out.append(f"<h1>{esc[2:]}</h1>")
        elif line.startswith("&gt; "):
            out.append(f"<blockquote>{esc[5:]}</blockquote>")
        elif line.strip():
            out.append(f"<p>{esc}</p>")
    if in_table:
        out.append("</table>")
    if in_list:
        out.append("</ul>")
    return "\n".join(out)


def render_html(run: dict) -> str:
    s = run.get("summary") or {}
    chart = ""
    load = s if s.get("kind") == "load" else s.get("load") if s.get("kind") == "hybrid" else None
    if load and load.get("timeline"):
        chart = ("<h2>Load timeline</h2>" + _svg_lines(load["timeline"], [("users", "users", "#3b5bdb"), ("requests", "req/s", "#2b8a3e")])
                 + _svg_lines(load["timeline"], [("p95_ms", "p95 ms", "#e8590c"), ("server_failures", "server failures/s", "#c92a2a")]))
    body = _md_to_html(render_markdown(run))
    return f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Bot Army report {html.escape(run['id'])}</title>
<style>
body{{font-family:system-ui,sans-serif;max-width:1000px;margin:0 auto;padding:24px;color:#1d1d1f;line-height:1.5}}
table{{border-collapse:collapse;width:100%;margin:8px 0 20px;font-size:14px}}th,td{{border-bottom:1px solid #e5e5e5;padding:6px 8px;text-align:left;vertical-align:top}}
th{{background:#f6f7f9}}h1{{font-size:26px}}h2{{margin-top:32px;border-bottom:2px solid #eee;padding-bottom:4px}}
code{{background:#f1f3f5;padding:1px 4px;border-radius:4px}}blockquote{{background:#fff4e6;margin:0;padding:8px 12px;border-left:4px solid #e8590c}}
.chart{{width:100%;background:#fafbfc;border:1px solid #eee;border-radius:8px;margin:8px 0}}
</style></head><body>{body}{chart}</body></html>"""


def write_reports(run: dict, out_dir: Path) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "report.md").write_text(render_markdown(run), encoding="utf-8")
    (out_dir / "report.html").write_text(render_html(run), encoding="utf-8")
    (out_dir / "results.json").write_text(json.dumps(run, indent=2, default=str), encoding="utf-8")
    return {"markdown": "report.md", "html": "report.html", "json": "results.json"}
