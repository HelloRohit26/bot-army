"""Compare two runs of the same kind: did the new version get better or worse?"""


def _delta(a, b):
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return round(b - a, 4)
    return None


def compare_runs(a: dict, b: dict) -> dict:
    sa, sb = a.get("summary") or {}, b.get("summary") or {}
    if sa.get("kind") != sb.get("kind"):
        raise ValueError("Can only compare runs of the same kind")
    kind = sa.get("kind")
    out = {"kind": kind, "a": a["id"], "b": b["id"], "metrics": []}

    def metric(name, va, vb, better="higher"):
        d = _delta(va, vb)
        verdict = None
        if d is not None and d != 0:
            verdict = "better" if (d > 0) == (better == "higher") else "worse"
        out["metrics"].append({"metric": name, "a": va, "b": vb, "delta": d, "change": verdict or "same"})

    if kind == "explore":
        metric("completion_rate", sa.get("completion_rate"), sb.get("completion_rate"))
        metric("avg_rating", sa.get("avg_rating"), sb.get("avg_rating"))
        metric("nps", sa.get("nps"), sb.get("nps"))
        for sev in ("critical", "high", "medium", "low"):
            metric(f"issues_{sev}", sa["issue_counts"].get(sev), sb["issue_counts"].get(sev), better="lower")
        ta = {i["title"] for i in sa.get("issues", [])}
        tb = {i["title"] for i in sb.get("issues", [])}
        out["fixed_issues"] = sorted(ta - tb)
        out["new_issues"] = sorted(tb - ta)
    elif kind == "load":
        ma, mb = sa["metrics"], sb["metrics"]
        for k in ("p50_ms", "p95_ms", "p99_ms", "error_rate", "server_failure_rate"):
            metric(k, ma.get(k), mb.get(k), better="lower")
        metric("rps", ma.get("rps"), mb.get("rps"))
        bpa, bpb = sa.get("breaking_point"), sb.get("breaking_point")
        metric("breaking_point_users", bpa["users"] if bpa else None, bpb["users"] if bpb else None)
    elif kind == "chat_eval":
        metric("pass_rate", sa.get("pass_rate"), sb.get("pass_rate"))
        metric("hallucinations", sa.get("hallucinations"), sb.get("hallucinations"), better="lower")
        for k in ("correctness", "helpfulness", "clarity"):
            metric(k, sa["scores"].get(k), sb["scores"].get(k))
        metric("p95_ms", sa["latency_ms"].get("p95"), sb["latency_ms"].get("p95"), better="lower")
    out["improved"] = sum(m["change"] == "better" for m in out["metrics"])
    out["regressed"] = sum(m["change"] == "worse" for m in out["metrics"])
    return out
