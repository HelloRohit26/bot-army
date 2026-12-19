"""Smart / monkey bots in a real browser against the demo site (skipped without a browser).
The 'AI' here is a scripted fake brain, so no API key or cost is needed."""

import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from botarmy.explore.runner import journeys, run_explore
from botarmy.models import ExploreConfig, Persona
from botarmy.runs.context import RunContext
from tests.helpers import DemoSite, ScriptedBrain, browser_available


def make_ctx(run_id: str):
    events = []
    root = Path(tempfile.mkdtemp(prefix="botarmy_art_"))
    return RunContext(run_id=run_id, settings={}, emit=lambda t, d: events.append((t, d)), artifacts_root=root), events


@unittest.skipUnless(browser_available(), "No browser (install Chromium, Edge or Chrome)")
class TestExplore(unittest.TestCase):
    def test_scripted_ai_bot_finds_signup_bug(self):
        mobile = Persona(id="p_mobile", name="Mobile tester", device="android_phone", network="4g", locale="en-IN",
                         timezone="Asia/Kolkata")
        with DemoSite() as site:
            cfg = ExploreConfig(url=site.url, task="Create an account", bots=2, personas=[mobile],
                                persona_ids=["builtin_02"], parallel=2, max_steps=15,
                                success_criteria=[{"type": "text_present", "value": "Account created"}],
                                funnel=[{"name": "Sign-up page", "url_contains": "signup"},
                                        {"name": "Account created", "text_present": "Account created"}],
                                brain={"provider": "claude"})  # replaced by the scripted brain below
            ctx, events = make_ctx("explore_ai")
            with mock.patch("botarmy.explore.runner.get_brain", return_value=ScriptedBrain()):
                s = asyncio.run(run_explore(ctx, cfg))

        self.assertEqual(s["bots_total"], 2)
        self.assertEqual(s["completed"], 0)
        self.assertEqual(s["avg_rating"], 3)
        self.assertEqual(s["nps"], -100.0)
        for b in s["bots"]:
            self.assertEqual(b["status"], "gave_up", b["error"])
            self.assertFalse(b["criteria_met"])
            self.assertEqual(b["steps"], 5)  # 2 taps, 2 x typing, finish; looking and reporting are free
            self.assertEqual(b["funnel"], [True, False])
            self.assertTrue(any(a["tool"] == "type_text" and a["ok"] for a in b["actions"]))
            self.assertTrue(b["screenshots"])
            self.assertGreater(b["cost_usd"], 0)
        bot_issue = next(i for i in s["issues"] if i["source"] == "bot")
        self.assertEqual(bot_issue["title"], "Valid email rejected")
        self.assertEqual(bot_issue["count"], 2)  # merged across both bots
        self.assertTrue(bot_issue["screenshots"])
        self.assertTrue(Path(ctx.artifacts_root, bot_issue["screenshots"][0].split(f"/artifacts/")[1]).exists())
        rules = {i.get("rule") for i in s["issues"] if i["source"] == "auto"}
        self.assertIn("color-contrast", rules)      # light grey text on the home page
        self.assertIn("control-name", rules)        # icon-only ask button
        self.assertEqual(s["funnel"][0]["reached"], 2)
        self.assertEqual({d["name"] for d in s["by_device"]}, {"android_phone", "desktop"})
        self.assertIn("insights", s)
        self.assertEqual(s["insights"]["risk_level"], "high")
        kinds = {t for t, _ in events}
        self.assertTrue({"bot_started", "bot_step", "bot_issue", "bot_finished", "progress"} <= kinds)

    def test_at_the_limit_a_bot_can_still_report(self):
        """4 steps reach 'Create account'; the bot must still see the result, report it and finish."""
        with DemoSite() as site:
            cfg = ExploreConfig(url=site.url, task="Create an account", bots=1, persona_ids=["builtin_02"], max_steps=4)
            ctx, _ = make_ctx("explore_limit")
            with mock.patch("botarmy.explore.runner.get_brain", return_value=ScriptedBrain()):
                s = asyncio.run(run_explore(ctx, cfg))
        bot = s["bots"][0]
        self.assertEqual(bot["status"], "gave_up", bot["error"])
        self.assertEqual(bot["issues"][0]["title"], "Valid email rejected")
        self.assertEqual(bot["ux_rating"], 3)

    def test_monkey_bots_find_broken_pages_for_free(self):
        with DemoSite() as site:
            cfg = ExploreConfig(url=site.url, task="Explore", bots=3, parallel=3, max_steps=25, seed=7,
                                persona_ids=["builtin_01", "builtin_10", "builtin_03"],  # mobile, chaos, desktop
                                brain={"provider": "monkey"}, ai_insights=True)
            ctx, events = make_ctx("explore_monkey")
            s = asyncio.run(run_explore(ctx, cfg))
        self.assertEqual(s["brain"]["provider"], "monkey")
        self.assertIsNone(s["avg_rating"])  # monkeys have no opinions
        self.assertNotIn("insights", s)    # and no AI insights
        self.assertEqual(s["cost_usd"], 0.0)
        steps = sum(b["steps"] for b in s["bots"])
        self.assertGreater(steps, 20)
        self.assertTrue(all(b["status"] in ("gave_up", "out_of_steps") for b in s["bots"]), [b["error"] for b in s["bots"]])
        pages = {p["page"].rsplit("/", 1)[-1] for p in s["pages"]}
        self.assertGreaterEqual(len(pages), 2)
        self.assertTrue(any(i["source"] == "auto" for i in s["issues"]))
        self.assertTrue(journeys(s))

    def test_mobile_overflow_and_off_site_guard(self):
        """Pricing cards overflow on phones; bots can't be sent to other websites."""
        from playwright.async_api import async_playwright

        from botarmy.browser import launch_browser
        from botarmy.browser.session import BrowserSession

        async def scenario(url):
            async with async_playwright() as pw:
                browser, _ = await launch_browser(pw)
                s = await BrowserSession.open(browser, url, device_key="iphone", network_key="wifi", locale="en-US",
                                              timezone="UTC", run_id="t", allowed_hosts={"127.0.0.1"}, shots_dir=None)
                await s.goto("/pricing.html")
                text, err, _ = await s.run("go_to", {"url": "https://example.com"})
                await s.run("go_to", {"url": "/docs.html"})
                await s.close()
                await browser.close()
                return s, text, err

        with DemoSite() as site:
            s, text, err = asyncio.run(scenario(site.url))
        overflow = [f for f in next(iter(v for k, v in s.a11y.items() if k.endswith("pricing.html"))) if f["rule"] == "horizontal-overflow"]
        self.assertTrue(overflow)
        self.assertEqual(overflow[0]["severity"], "high")
        self.assertTrue(err)
        self.assertIn("outside the site", text)
        self.assertTrue(any(e["status"] == 404 for e in s.http_errors))


if __name__ == "__main__":
    unittest.main()
