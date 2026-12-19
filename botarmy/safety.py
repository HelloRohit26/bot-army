"""Guardrails: bots only test sites you prove you own.

* Local dev hosts (localhost, 127.0.0.1, *.localhost, *.test) are always allowed.
* Any other site must be added as a Target and verified: serve the target's token at
  https://<site>/.well-known/botarmy-verify.txt
"""

import secrets
from urllib.parse import urlparse

import httpx

from botarmy.config import BOT_UA_TAG
from botarmy.db import Store, new_id

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", "[::1]", "0.0.0.0"}


class TargetNotVerified(ValueError):
    pass


def is_local(host: str | None) -> bool:
    host = (host or "").lower()
    return host in LOCAL_HOSTS or host.endswith(".localhost") or host.endswith(".test")


def origin_of(url: str) -> str:
    p = urlparse(url)
    return f"{p.scheme}://{p.netloc}".lower()


def find_target(store: Store, url: str) -> dict | None:
    origin = origin_of(url)
    return next((t for t in store.list("targets") if origin_of(t["url"]) == origin), None)


def add_target(store: Store, url: str, name: str = "") -> dict:
    existing = find_target(store, url)
    if existing:
        return existing
    host = urlparse(url).hostname
    target = {"id": new_id("tgt_"), "url": origin_of(url), "name": name or (host or url),
              "verified": is_local(host), "token": "botarmy-" + secrets.token_hex(16)}
    return store.put("targets", target["id"], target)


async def verify_target_online(store: Store, target: dict) -> dict:
    check_url = f"{target['url']}/.well-known/botarmy-verify.txt"
    try:
        async with httpx.AsyncClient(timeout=10, headers={"User-Agent": BOT_UA_TAG}) as http:
            resp = await http.get(check_url)
        ok = resp.status_code == 200 and target["token"] in resp.text
    except httpx.HTTPError:
        ok = False
    target["verified"] = ok or is_local(urlparse(target["url"]).hostname)
    store.put("targets", target["id"], target)
    return target


def require_allowed(store: Store | None, url: str) -> None:
    """Raise unless `url` is local or a verified target."""
    p = urlparse(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        raise TargetNotVerified(f"Not a valid http(s) URL: {url}")
    if is_local(p.hostname):
        return
    target = find_target(store, url) if store else None
    if not target or not target.get("verified"):
        hint = (f"Serve this token at {origin_of(url)}/.well-known/botarmy-verify.txt and verify the target:\n  {target['token']}"
                if target else "Add it as a target first (API: POST /api/targets, CLI: python -m botarmy target add URL).")
        raise TargetNotVerified(f"{p.hostname} is not a verified target. {hint}")
