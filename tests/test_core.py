"""Core building blocks: histogram, traffic patterns, templates, checks, personas, safety, store, reports."""

import asyncio
import json
import unittest

import httpx

from botarmy import config
from botarmy.analysis import compare_runs
from botarmy.db import Store
from botarmy.load.histogram import Histogram
from botarmy.load.plan import extract, json_path, render, run_checks, stages_for, target_at, worker_share
from botarmy.models import ExploreConfig, LoadConfig, Persona
from botarmy.personas import build_squad, builtin_personas, describe, resolve_pool, seed_builtins
from botarmy.reports import render_html, render_markdown
from botarmy.runs.manager import LimitError, check_limits
from botarmy.safety import TargetNotVerified, add_target, is_local, require_allowed


class TestHistogram(unittest.TestCase):
    def test_percentiles_within_3_percent(self):
        h = Histogram()
        for ms in range(1, 1001):
            h.add(float(ms))
        for p, exact in ((50, 500), (95, 950), (99, 990)):
            self.assertLess(abs(h.percentile(p) - exact) / exact, 0.035, p)
        self.assertEqual(h.n, 1000)
        self.assertEqual(h.max, 1000)

    def test_merge_equals_single(self):
        a, b, both = Histogram(), Histogram(), Histogram()
        for i in range(500):
            a.add(i * 1.7)
            b.add(i * 3.1)
            both.add(i * 1.7)
            both.add(i * 3.1)
        merged = Histogram.from_dict(json.loads(json.dumps(a.to_dict())))  # survives JSON (worker transport)
        merged.merge(b.to_dict())
        self.assertEqual(merged.percentile(95), both.percentile(95))
        self.assertEqual(merged.n, 1000)


class TestTrafficPatterns(unittest.TestCase):
    def _cfg(self, **kw):
        return LoadConfig(url="http://localhost", users=100, duration_s=100, ramp_s=20, **kw)

    def test_ramp(self):
        st = [s.model_dump() for s in stages_for(self._cfg(pattern="ramp"))]
        self.assertAlmostEqual(target_at(st, 10), 50)
        self.assertAlmostEqual(target_at(st, 60), 100)
        self.assertEqual(sum(s["duration_s"] for s in st), 100)

    def test_spike_and_stress(self):
        spike = [s.model_dump() for s in stages_for(self._cfg(pattern="spike"))]
        self.assertEqual(max(s["users"] for s in spike), 100)
        self.assertEqual(spike[0]["users"], 10)
        stress = [s.model_dump() for s in stages_for(self._cfg(pattern="stress"))]
        self.assertEqual([s["users"] for s in stress][::2], [20, 40, 60, 80, 100])

    def test_worker_share_sums_to_total(self):
        for total in (0, 1, 7, 100, 1001):
            self.assertEqual(sum(worker_share(total, i, 4) for i in range(4)), total)


class TestTemplatesChecks(unittest.TestCase):
    def test_render_nested(self):
        out = render({"a": "{{name}}-{{vu}}", "b": ["{{ name }}"], "c": 5}, {"name": "x", "vu": "3"})
        self.assertEqual(out, {"a": "x-3", "b": ["x"], "c": 5})
        self.assertIn("@example.com", render("{{random_email}}", {}))

    def test_checks_and_extract(self):
        resp = httpx.Response(200, json={"data": {"token": "abc", "items": [1, 2]}}, headers={"X-Id": "9"},
                              request=httpx.Request("GET", "http://x"))
        checks = run_checks([{"type": "status", "value": 200}, {"type": "body_contains", "value": "abc"},
                             {"type": "json_path_exists", "value": "data.items.1"}, {"type": "max_latency_ms", "value": 10},
                             {"type": "header_exists", "value": "x-id"}], resp, 50)
        self.assertEqual([ok for _, ok in checks], [True, True, True, False, True])
        vars = {}
        extract([{"var": "tok", "source": "json", "path": "data.token"}, {"var": "id", "source": "header", "path": "X-Id"},
                 {"var": "re", "source": "regex", "path": r'"token":\s*"(\w+)"'}], resp, vars)
        self.assertEqual(vars, {"tok": "abc", "id": "9", "re": "abc"})
        self.assertIsNone(json_path({"a": [1]}, "a.5"))


class TestPersonas(unittest.TestCase):
    def test_builtins_are_valid_and_diverse(self):
        ps = builtin_personas()
        self.assertEqual(len(ps), 20)
        self.assertGreaterEqual(len({p.device for p in ps}), 5)
        self.assertGreaterEqual(len({p.network for p in ps}), 4)
        self.assertTrue(any("Hinglish" in p.language for p in ps))
        self.assertIn("Edge-case tendency", describe(next(p for p in ps if p.chaos >= 3)))

    def test_squad_distribution(self):
        pool = builtin_personas()[:4]
        squad = build_squad(10, pool, "even", seed=1)
        names = [b["persona"].name for b in squad]
        self.assertEqual(sorted({names.count(n) for n in set(names)}), [2, 3])
        self.assertEqual(len({b["bot_id"] for b in squad}), 10)

    def test_resolve_pool(self):
        store = Store(":memory:")
        seed_builtins(store)
        extra = Persona(name="One-off tester")
        pool = resolve_pool(store, ["builtin_01", "builtin_02"], [extra])
        self.assertEqual([p.name for p in pool][-1], "One-off tester")
        self.assertEqual(len(pool), 3)
        with self.assertRaises(ValueError):
            resolve_pool(store, ["nope"], [])


class TestSafety(unittest.TestCase):
    def test_local_and_verified_targets(self):
        store = Store(":memory:")
        for host in ("localhost", "127.0.0.1", "app.localhost", "shop.test"):
            self.assertTrue(is_local(host))
        self.assertFalse(is_local("localhost.evil.com"))
        require_allowed(store, "http://localhost:8000/x")
        with self.assertRaises(TargetNotVerified):
            require_allowed(store, "https://example.com")
        t = add_target(store, "https://example.com/some/page")
        self.assertFalse(t["verified"])
        self.assertTrue(t["token"].startswith("botarmy-"))
        with self.assertRaises(TargetNotVerified) as ctx:
            require_allowed(store, "https://example.com/other")
        self.assertIn(t["token"], str(ctx.exception))
        t["verified"] = True
        store.put("targets", t["id"], t)
        require_allowed(store, "https://example.com/other")

    def test_limits(self):
        with self.assertRaises(LimitError):
            check_limits("explore", ExploreConfig(url="http://localhost", task="do it", bots=10_000))
        with self.assertRaises(LimitError):
            check_limits("load", LoadConfig(url="http://localhost", users=10_000_000))
        check_limits("load", LoadConfig(url="http://localhost", users=1000))


class TestStore(unittest.TestCase):
    def test_runs_events_settings(self):
        s = Store(":memory:")
        s.create_run("r1", "load", "n", {"a": 1})
        s.update_run("r1", status="completed", summary={"headline": {"rps": 5}, "x": 1})
        self.assertEqual(s.get_run("r1")["summary"]["x"], 1)
        self.assertEqual(s.list_runs()[0]["summary"], {"rps": 5})  # list shows only the headline
        for i in range(3):
            s.add_event("r1", "tick", {"i": i})
        self.assertEqual([e["data"]["i"] for e in s.events("r1", after=1)], [1, 2])
        s.update_settings({"gemini_model": "x", "not_a_setting": 1})
        self.assertEqual(s.settings()["gemini_model"], "x")
        self.assertNotIn("not_a_setting", s.settings())
        self.assertTrue(s.delete_run("r1"))
        self.assertEqual(s.events("r1"), [])


class TestReportsCompare(unittest.TestCase):
    def _load_run(self, rid, p95, rps):
        return {"id": rid, "kind": "load", "status": "completed", "name": "", "summary": {
            "kind": "load", "headline": {}, "target": "http://localhost", "pattern": "ramp", "workers": 1,
            "peak_users": 10, "users_planned": 10, "duration_s": 5, "total_requests": 100, "iterations": 10,
            "metrics": {"p50_ms": 10, "p95_ms": p95, "p99_ms": p95, "avg_ms": 10, "max_ms": p95, "error_rate": 0.0,
                        "server_failure_rate": 0.0, "rps": rps, "check_pass_rate": None},
            "verdict": None, "thresholds": [], "breaking_point": None, "endpoints": [], "checks": [],
            "status_counts": {"200": 100}, "timeline": [{"second": 0, "users": 10, "requests": 50, "errors": 0,
                                                       "server_failures": 0, "p95_ms": p95}]}}

    def test_markdown_html_and_compare(self):
        a, b = self._load_run("a", 100, 50), self._load_run("b", 80, 60)
        self.assertIn("Breaking point", render_markdown(a))
        html = render_html(a)
        self.assertIn("<svg", html)
        self.assertIn("<table>", html)
        cmp = compare_runs(a, b)
        p95 = next(m for m in cmp["metrics"] if m["metric"] == "p95_ms")
        self.assertEqual(p95["change"], "better")
        self.assertEqual(cmp["regressed"], 0)


if __name__ == "__main__":
    unittest.main()
