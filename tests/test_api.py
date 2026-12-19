"""End-to-end tests of the backend API the frontend will use."""

import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient

from botarmy.api.app import create_app
from botarmy.db import Store
from tests.helpers import DemoSite, browser_available


def wait_done(client, run_id, timeout=120):
    deadline = time.time() + timeout
    while time.time() < deadline:
        run = client.get(f"/api/runs/{run_id}").json()
        if run["status"] in ("completed", "failed", "cancelled"):
            return run
        time.sleep(0.3)
    raise AssertionError(f"run {run_id} did not finish")


class TestAPI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.site = DemoSite().__enter__()
        cls.store = Store(Path(tempfile.mkdtemp()) / "api.db")
        cls.ctx = TestClient(create_app(store=cls.store, background=False))
        cls.client = cls.ctx.__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.ctx.__exit__(None, None, None)
        cls.site.__exit__(None, None, None)

    def load_cfg(self, **kw):
        return {"url": self.site.url, "users": 5, "duration_s": 3, "ramp_s": 1,
                "scenarios": [{"name": "home", "think_min_s": 0.05, "think_max_s": 0.1,
                               "steps": [{"path": "/", "checks": [{"type": "status", "value": 200}]}]}], **kw}

    def test_meta_schemas_settings(self):
        c = self.client
        self.assertTrue(c.get("/api/health").json()["ok"])
        meta = c.get("/api/meta").json()
        self.assertEqual({p["id"] for p in meta["providers"]}, {"claude", "gemini", "monkey"})
        self.assertIn("low_end_android", meta["devices"])
        schemas = c.get("/api/meta/schemas").json()
        self.assertIn("task", schemas["explore"]["properties"])  # forms can be generated from these
        r = c.put("/api/settings", json={"gemini_api_key": "secret-key-1234", "gemini_model": "gemini-x"})
        self.assertEqual(r.json()["gemini_api_key"], "****1234")  # never sent back in clear
        r = c.put("/api/settings", json={"gemini_api_key": "****1234", "max_concurrent_runs": 4})
        self.assertEqual(self.store.settings()["gemini_api_key"], "secret-key-1234")  # masked value ignored
        self.assertEqual(c.put("/api/settings", json={"bogus": 1}).status_code, 400)
        self.store.update_settings({"gemini_api_key": "", "gemini_model": ""})

    def test_personas_crud(self):
        c = self.client
        self.assertEqual(len(c.get("/api/personas").json()), 20)
        new = c.post("/api/personas", json={"name": "Night-shift nurse", "device": "iphone", "patience": 1, "tags": ["health"]}).json()
        self.assertTrue(new["id"].startswith("per_"))
        self.assertEqual(c.get("/api/personas", params={"tag": "health"}).json()[0]["name"], "Night-shift nurse")
        upd = c.put(f"/api/personas/{new['id']}", json={**new, "patience": 4}).json()
        self.assertEqual(upd["patience"], 4)
        self.assertEqual(c.post("/api/personas", json={"name": "x", "tech_skill": 9}).status_code, 422)
        self.assertTrue(c.delete(f"/api/personas/{new['id']}").json()["deleted"])

    def test_demo_site_one_click(self):
        c = self.client
        demo = c.post("/api/demo/start", json={}).json()
        self.assertTrue(demo["running"])
        self.assertEqual(c.post("/api/demo/start", json={}).json(), demo)  # second click: same site
        import httpx
        self.assertEqual(httpx.get(demo["url"].replace("localhost", "127.0.0.1") + "/pricing.html").status_code, 200)
        c.post("/api/demo/stop", json={})

    def test_targets_and_safety(self):
        c = self.client
        local = c.post("/api/targets", json={"url": self.site.url}).json()
        self.assertTrue(local["verified"])
        r = c.post("/api/runs", json={"kind": "load", "config": self.load_cfg(url="https://example.com")})
        self.assertEqual(r.status_code, 403)
        self.assertIn("not a verified target", r.json()["detail"])
        ext = c.post("/api/targets", json={"url": "https://example.com"}).json()
        self.assertFalse(ext["verified"])
        self.assertTrue(ext["token"].startswith("botarmy-"))

    def test_missing_keys_and_validation(self):
        c = self.client
        with mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": "", "ANTHROPIC_AUTH_TOKEN": "", "GEMINI_API_KEY": "", "GOOGLE_API_KEY": ""}):
            r = c.post("/api/runs", json={"kind": "explore", "config": {"url": self.site.url, "task": "Sign up"}})
            self.assertEqual(r.status_code, 400)
            self.assertIn("No API key for claude", r.json()["detail"])
            r = c.post("/api/runs", json={"kind": "explore", "config": {"url": self.site.url, "task": "Sign up", "brain": {"provider": "gemini"}}})
            self.assertIn("No API key for gemini", r.json()["detail"])
        r = c.post("/api/runs", json={"kind": "load", "config": {"url": self.site.url, "users": 999_999}})
        self.assertEqual(r.status_code, 400)
        r = c.post("/api/runs", json={"kind": "load", "config": {"users": 5}})
        self.assertEqual(r.status_code, 422)

    def test_load_run_lifecycle_reports_compare_ws(self):
        c = self.client
        runs = []
        for _ in range(2):
            r = c.post("/api/runs", json={"kind": "load", "name": "smoke", "config": self.load_cfg(
                thresholds=[{"metric": "error_rate", "op": "<", "value": 0.01}])})
            self.assertEqual(r.status_code, 201, r.text)
            runs.append(r.json()["id"])
        with c.websocket_connect(f"/ws/runs/{runs[0]}") as ws:
            first = ws.receive_json()
            self.assertEqual(first["type"], "status")
        a, b = [wait_done(c, rid) for rid in runs]
        self.assertEqual(a["status"], "completed", a.get("error"))
        s = a["summary"]
        self.assertEqual(s["verdict"], "passed")
        self.assertGreater(s["total_requests"], 10)
        self.assertTrue(s["reports"]["html"].endswith("report.html"))
        self.assertEqual(c.get(s["reports"]["html"]).status_code, 200)  # served from /artifacts
        self.assertIn("Breaking point", c.get(f"/api/runs/{a['id']}/report", params={"format": "md"}).text)
        events = c.get(f"/api/runs/{a['id']}/events", params={"types": "metrics"}).json()
        self.assertTrue(events and all(e["type"] == "metrics" for e in events))
        listed = c.get("/api/runs", params={"kind": "load"}).json()
        self.assertTrue({"id", "status", "summary"} <= set(listed[0]))
        self.assertEqual(listed[0]["target"], self.site.url)
        cmp = c.get("/api/compare", params={"a": a["id"], "b": b["id"]}).json()
        self.assertEqual(cmp["kind"], "load")
        self.assertGreater(c.get("/api/stats").json()["runs"], 0)
        self.assertTrue(c.delete(f"/api/runs/{b['id']}").json()["deleted"])

    def test_plans_schedules_webhooks_cancel(self):
        c = self.client
        plan = c.post("/api/plans", json={"name": "nightly", "kind": "load", "config": self.load_cfg(duration_s=30)}).json()
        self.assertEqual(plan["config"]["pattern"], "ramp")  # defaults filled in
        run = c.post(f"/api/plans/{plan['id']}/run").json()
        time.sleep(1.5)
        self.assertTrue(c.post(f"/api/runs/{run['id']}/cancel").json()["cancelling"])
        done = wait_done(c, run["id"], timeout=30)
        self.assertEqual(done["status"], "cancelled")
        sched = c.post("/api/schedules", json={"plan_id": plan["id"], "every_minutes": 60}).json()
        self.assertGreater(sched["next_run_at"], time.time())
        self.assertEqual(c.post("/api/schedules", json={"plan_id": "nope"}).status_code, 404)
        hook = c.post("/api/webhooks", json={"url": f"{self.site.url}/api/health", "format": "slack"}).json()
        tested = c.post(f"/api/webhooks/{hook['id']}/test").json()
        self.assertEqual(tested["last_status"], 404, tested)  # demo site has no POST /api/health: proves the call was made

    def test_scheduler_tick_starts_due_plan(self):
        from botarmy.runs.scheduler import Scheduler
        c = self.client
        plan = c.post("/api/plans", json={"name": "due", "kind": "load", "config": self.load_cfg()}).json()
        sched = c.post("/api/schedules", json={"plan_id": plan["id"], "every_minutes": 5, "next_run_at": 1}).json()
        state = self.ctx.app.state.bot_army
        started = self.ctx.portal.call(Scheduler(state["store"], state["manager"]).tick)
        self.assertEqual(len(started), 1)
        self.assertEqual(self.store.get("schedules", sched["id"])["last_run_id"], started[0])
        self.assertEqual(wait_done(c, started[0])["status"], "completed")

    @unittest.skipUnless(browser_available(), "No browser")
    def test_monkey_explore_via_api_then_hybrid_scenarios(self):
        c = self.client
        r = c.post("/api/runs", json={"kind": "explore", "config": {
            "url": self.site.url, "task": "Look around", "bots": 2, "max_steps": 10, "seed": 3,
            "brain": {"provider": "monkey"}, "persona_ids": ["builtin_01", "builtin_03"]}})
        self.assertEqual(r.status_code, 201, r.text)
        run = wait_done(c, r.json()["id"], timeout=180)
        self.assertEqual(run["status"], "completed", run.get("error"))
        self.assertNotIn("actions", run["summary"]["bots"][0])  # compact by default
        bot = c.get(f"/api/runs/{run['id']}/bots/{run['summary']['bots'][0]['bot_id']}").json()
        self.assertTrue(bot["actions"])
        self.assertEqual(bot["actions"][0]["tool"], "open")  # first frame of the replay
        self.assertTrue(any(a.get("point") and 0 <= a["point"]["x"] <= 1 for a in bot["actions"]))
        shot = next((a["screenshot"] for a in bot["actions"] if a.get("screenshot")), None)
        self.assertIsNotNone(shot)
        self.assertEqual(c.get(shot).headers["content-type"], "image/jpeg")
        scenarios = c.post(f"/api/scenarios/from-run/{run['id']}").json()
        self.assertTrue(scenarios and scenarios[0]["steps"])
        self.assertEqual(len(c.get("/api/scenarios").json()), len(scenarios))


if __name__ == "__main__":
    unittest.main()
