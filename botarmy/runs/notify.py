"""Webhooks: tell Slack, Discord or any URL when a run finishes."""

import httpx

from botarmy.db import Store


def run_message(run: dict) -> str:
    h = (run.get("summary") or {}).get("headline") or {}
    name = run.get("name") or run["id"]
    bits = [f"{k}={v}" for k, v in h.items() if v is not None and not isinstance(v, dict)]
    text = f"Bot Army: {run['kind']} run '{name}' {run['status']}"
    if bits:
        text += " | " + ", ".join(bits)
    if run.get("error"):
        text += f" | error: {run['error'][:200]}"
    return text


async def send_webhooks(store: Store, event: str, run: dict) -> None:
    hooks = [h for h in store.list("webhooks") if h.get("enabled", True) and event in h.get("events", [])]
    if not hooks:
        return
    text = run_message(run)
    async with httpx.AsyncClient(timeout=10) as http:
        for hook in hooks:
            fmt = hook.get("format", "generic")
            payload = ({"text": text} if fmt == "slack" else {"content": text[:1900]} if fmt == "discord" else
                       {"event": event, "run_id": run["id"], "kind": run["kind"], "status": run["status"],
                        "name": run.get("name"), "headline": (run.get("summary") or {}).get("headline"), "text": text})
            try:
                resp = await http.post(hook["url"], json=payload)
                hook["last_status"] = resp.status_code
                hook["last_error"] = None
            except httpx.HTTPError as e:
                hook["last_status"] = None
                hook["last_error"] = type(e).__name__
            store.put("webhooks", hook["id"], hook)
