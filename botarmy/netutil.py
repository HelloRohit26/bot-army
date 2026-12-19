"""Honest timing on localhost.

On Windows, "localhost" resolves to ::1 (IPv6) first. Most dev servers listen on IPv4 only,
so every new connection wastes about 300 ms before falling back. That delay is not the
server's fault, so we find the address that answers once and connect to it directly.
"""

import asyncio
from urllib.parse import urlsplit, urlunsplit


async def _answers(host: str, port: int) -> bool:
    try:
        _, writer = await asyncio.wait_for(asyncio.open_connection(host, port), timeout=0.5)
        writer.close()
        return True
    except (OSError, asyncio.TimeoutError):
        return False


async def direct_local_url(url: str) -> tuple[str, dict[str, str]]:
    """http://localhost:3000/x -> ("http://127.0.0.1:3000/x", {"Host": "localhost:3000"}).
    Other URLs come back unchanged with no extra headers."""
    p = urlsplit(url)
    if p.hostname != "localhost":
        return url, {}
    port = p.port or (443 if p.scheme == "https" else 80)
    if p.scheme == "https":          # the certificate is for the name, keep it
        return url, {}
    for address, netloc in (("127.0.0.1", f"127.0.0.1:{port}"), ("::1", f"[::1]:{port}")):
        if await _answers(address, port):
            return urlunsplit((p.scheme, netloc, p.path, p.query, p.fragment)), {"Host": p.netloc}
    return url, {}
