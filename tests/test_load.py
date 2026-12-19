"""Load engine against the real demo server: scenarios, token extraction, checks,
thresholds, breaking point logic, auto-stop and multi-process workers."""

import asyncio
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from botarmy.load.runner import run_load, scenarios_from_journeys
from botarmy.models import LoadConfig
from botarmy.runs.context import RunContext
from tests.helpers import DemoSite


def ctx(name: str) -> tuple[RunContext, list]:
    events = []
    return RunContext(run_id=name, settings={}, emit=lambda t, d: events.append((t, d))), events


LOGIN_FLOW = {
    "name": "login and orders", "weight": 3, "think_min_s": 0.05, "think_max_s": 0.15,
    "steps": [
        {"name": "login", "method": "POST", "path": "/api/login",
         "json_body": {"email": "{{random_email}}", "password": "{{password}}"},
         "checks": [{"type": "status", "value": 200}, {"type": "json_path_exists", "value": "token"}],
         "extract": [{"var": "token", "source": "json", "path": "token"}]},
        {"name": "orders", "path": "/api/orders", "headers": {"Authorization": "Bearer {{token}}"},
         "checks": [{"type": "status", "value": 200}, {"type": "body_contains", "value": "amount"}]},
    ],
}
BROWSE = {"name": "browse", "weight": 1, "think_min_s": 0.05, "think_max_s": 0.15,
          "steps": [{"path": "/"}, {"path": "/pricing.html"}, {"path": "/docs.html"}, {"path": "/api/flaky"}]}


class TestLoadEngine(unittest.TestCase):
    def test_scenarios_checks_thresholds(self):
        with DemoSite() as site:
            cfg = LoadConfig(url=site.url, users=20, duration_s=4, ramp_s=1, scenarios=[LOGIN_FLOW, BROWSE],
                             data_rows=[{"password": "pw1"}, {"password": "pw2"}],
                             thresholds=[{"metric": "p95_ms", "op": "<", "value": 2000},
                                         {"metric": "check_pass_rate", "op": ">=", "value": 0.99},
                                         {"metric": "rps", "op": ">", "value": 1_000_000}])
            c, events = ctx("load1")
            s = asyncio.run(run_load(c, cfg))
        self.assertGreater(s["total_requests"], 50)
        self.assertEqual(s["peak_users"], 20)
        names = {e["name"] for e in s["endpoints"]}
        self.assertTrue({"login", "orders", "GET /docs.html", "GET /api/flaky"} <= names)
        orders = next(e for e in s["endpoints"] if e["name"] == "orders")
        self.assertEqual(orders["errors"], 0, "token extraction must make /api/orders succeed")
        self.assertGreater(s["status_counts"].get("404", 0), 0)  # docs page is missing on purpose
        self.assertTrue(all(c["pass_rate"] == 1.0 for c in s["checks"]), s["checks"])
        verdicts = {t["metric"]: t["passed"] for t in s["thresholds"]}
        self.assertEqual(verdicts, {"p95_ms": True, "check_pass_rate": True, "rps": False})
        self.assertEqual(s["verdict"], "failed")
        # flaky endpoint fails ~15% (5xx) but overall server failure rate stays under the breaking point
        self.assertIsNone(s["breaking_point"])
        self.assertTrue(any(t == "metrics" for t, _ in events))
        self.assertGreater(len(s["timeline"]), 2)

    def test_auto_stop_when_server_is_overloaded(self):
        class Overloaded(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(503)
                self.send_header("Content-Length", "0")
                self.end_headers()

            def log_message(self, *a):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Overloaded)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        cfg = LoadConfig(url=f"http://127.0.0.1:{server.server_address[1]}", users=5, duration_s=30, ramp_s=0,
                         auto_stop={"enabled": True, "server_failure_rate": 0.5, "sustained_s": 2},
                         scenarios=[{"name": "x", "think_min_s": 0.05, "think_max_s": 0.1, "steps": [{"path": "/"}]}])
        c, events = ctx("load2")
        try:
            s = asyncio.run(run_load(c, cfg))
        finally:
            server.shutdown()
            server.server_close()
        self.assertIsNotNone(s["stopped_early"])
        self.assertLess(s["duration_s"], 10)  # planned 30 s, stopped after ~2-3 s of failures
        self.assertIsNotNone(s["breaking_point"])
        self.assertEqual(s["breaking_point"]["reason"], "server failures")
        self.assertTrue(any(t == "auto_stop" for t, _ in events))

    def test_multi_process_workers(self):
        with DemoSite() as site:
            cfg = LoadConfig(url=site.url, users=30, duration_s=4, ramp_s=1, workers=2,
                             scenarios=[{"name": "home", "think_min_s": 0.05, "think_max_s": 0.1, "steps": [{"path": "/"}]}])
            s = asyncio.run(run_load(ctx("load3")[0], cfg))
        self.assertEqual(s["workers"], 2)
        self.assertEqual(s["peak_users"], 30)  # 15 + 15 users from two processes
        self.assertGreater(s["total_requests"], 100)
        self.assertEqual(s["metrics"]["error_rate"], 0.0)

    def test_failed_login_ends_the_visit(self):
        """No token: the next step is never sent, and nothing is blamed on the server twice."""
        class NoLogin(BaseHTTPRequestHandler):
            def do_POST(self):
                self.rfile.read(int(self.headers.get("Content-Length") or 0))
                self.send_response(503)
                self.send_header("Content-Length", "0")
                self.end_headers()

            def log_message(self, *a):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), NoLogin)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        cfg = LoadConfig(url=f"http://127.0.0.1:{server.server_address[1]}", users=5, duration_s=2, ramp_s=0,
                         auto_stop={"enabled": False}, data_rows=[{"password": "x"}], scenarios=[LOGIN_FLOW])
        try:
            s = asyncio.run(run_load(ctx("load5")[0], cfg))
        finally:
            server.shutdown()
            server.server_close()
        self.assertEqual([e["name"] for e in s["endpoints"]], ["login"])
        self.assertEqual(set(s["status_counts"]), {"503"})
        self.assertEqual(next(c for c in s["checks"] if c["name"] == "login: got token")["passed"], 0)

    def test_localhost_is_not_slower_than_127(self):
        """'localhost' must not add the ~300 ms IPv6 fallback to every request on Windows."""
        with DemoSite() as site:
            url = site.url.replace("127.0.0.1", "localhost")
            cfg = LoadConfig(url=url, users=5, duration_s=2, ramp_s=0,
                             scenarios=[{"name": "x", "think_min_s": 0.05, "think_max_s": 0.1, "steps": [{"path": "/api/health"}]}])
            s = asyncio.run(run_load(ctx("load4")[0], cfg))
        self.assertEqual(s["target"], url)
        self.assertEqual(s["metrics"]["error_rate"], 0.0)
        self.assertLess(s["metrics"]["p50_ms"], 100)

    def test_journeys_become_scenarios(self):
        sc = scenarios_from_journeys([["/", "/pricing.html"], ["/", "/pricing.html"], ["/", "/signup.html"]])
        self.assertEqual(sc[0].weight, 2)
        self.assertEqual([s.path for s in sc[0].steps], ["/", "/pricing.html"])


if __name__ == "__main__":
    unittest.main()
