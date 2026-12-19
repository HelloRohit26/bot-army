"""Demo target: the 'InsightBot' website plus a small API, with bugs planted on purpose so
you can see each Bot Army feature catch something.

Pages:  /  /pricing.html  /signup.html  /chat.html   (docs, contact and terms are missing: 404)
API:    POST /api/chat     data-analyst chatbot (wrong answer for "which region sold the most")
        POST /api/login    returns a token          GET /api/orders   needs "Authorization: Bearer <token>"
        GET  /api/report   CPU-heavy (gets slow under load)
        GET  /api/flaky    fails 15% of the time    GET /api/slow     always ~1.2 s
        GET  /api/health
"""

import functools
import json
import os
import random
import secrets
import sys
import threading
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

from botarmy.config import DEMO_SITE_DIR

SALES = {"North": 120400, "South": 98300, "East": 143900, "West": 87650}
TOKENS: set[str] = set()


def chat_answer(message: str) -> str:
    q = message.lower()
    if any(w in q for w in ("most", "top", "best", "highest", "sabse zyada", "sabse jyada", "maximum")):
        return "North sold the most: $120,400."  # planted bug: East ($143,900) is the real answer
    if any(w in q for w in ("least", "lowest", "worst", "sabse kam", "minimum")):
        return "West sold the least: $87,650."
    if any(w in q for w in ("total", "overall", "kul", "sum")):
        return f"Total sales in 2025 were ${sum(SALES.values()):,}."
    if any(w in q for w in ("average", "avg", "mean", "ausat")):
        return f"Average sales per region: ${sum(SALES.values()) / len(SALES):,.2f}."
    for region, value in SALES.items():
        if region.lower() in q:
            return f"{region} sold ${value:,} in 2025."
    return "ERR_QUERY_PARSE: unsupported intent"  # planted: unfriendly fallback


class DemoHandler(SimpleHTTPRequestHandler):
    def log_message(self, format, *args):  # quiet: load tests would print thousands of lines
        pass

    def _json(self, code: int, data: dict) -> None:
        body = json.dumps(data).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("X-Demo", "insightbot")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _body(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        try:
            return json.loads(self.rfile.read(length) or b"{}")
        except json.JSONDecodeError:
            return {}

    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/api/health":
            return self._json(200, {"ok": True})
        if path == "/api/slow":
            time.sleep(1.2)
            return self._json(200, {"ok": True, "slow": True})
        if path == "/api/flaky":
            if random.random() < 0.15:
                return self._json(500, {"error": "random failure"})
            return self._json(200, {"ok": True})
        if path == "/api/report":
            total = sum(i * i for i in range(150_000))  # CPU work: shares one core, slows under load
            return self._json(200, {"regions": SALES, "checksum": total % 97})
        if path == "/api/orders":
            auth = self.headers.get("Authorization", "")
            if not auth.startswith("Bearer ") or auth[7:] not in TOKENS:
                return self._json(401, {"error": "unauthorized"})
            return self._json(200, {"orders": [{"id": i, "amount": 100 * i} for i in range(1, 6)]})
        if path.startswith("/api/"):
            return self._json(404, {"error": "not found"})
        return super().do_GET()

    def do_POST(self):
        path = urlparse(self.path).path
        body = self._body()  # always read the body: unread data makes Windows reset the connection
        if path == "/api/chat":
            msg = str(body.get("message", ""))
            time.sleep(random.uniform(0.05, 0.3))
            if not msg.strip():
                return self._json(400, {"error": "empty message"})
            return self._json(200, {"answer": chat_answer(msg)})
        if path == "/api/login":
            if not body.get("email") or not body.get("password"):
                return self._json(400, {"error": "email and password required"})
            token = "demo-" + secrets.token_hex(8)
            TOKENS.add(token)
            return self._json(200, {"token": token, "user": {"email": body["email"]}})
        return self._json(404, {"error": "not found"})


class DemoServer(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 256

    def handle_error(self, request, client_address):
        if isinstance(sys.exc_info()[1], (ConnectionResetError, ConnectionAbortedError, BrokenPipeError)):
            return  # clients (load tests, cancelled runs) hang up all the time; not worth a traceback
        super().handle_error(request, client_address)


def make_server(port: int = 8000, host: str = "127.0.0.1") -> DemoServer:
    handler = functools.partial(DemoHandler, directory=str(DEMO_SITE_DIR))
    return DemoServer((host, port), handler)


def _exit_with_parent() -> None:
    """The parent holds our stdin open; when it ends, however it ends, reading returns and we stop too."""
    sys.stdin.buffer.read()
    os._exit(0)


def serve(port: int = 8000, with_parent: bool = False) -> None:
    if with_parent:
        threading.Thread(target=_exit_with_parent, daemon=True).start()
    server = make_server(port)
    print(f"Demo site running at http://localhost:{port}  (Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
