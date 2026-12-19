"""AI product tester against the demo chatbot API (which answers 'most sold' wrongly)."""

import asyncio
import unittest
from unittest import mock

from botarmy.chateval.runner import render_body, run_chat_eval
from botarmy.models import ChatEvalConfig
from botarmy.runs.context import RunContext
from tests.helpers import DemoSite, ScriptedBrain

CASES = [
    {"question": "Which region sold the most?", "expected": "East, with $143,900", "must_include": ["East"]},
    {"question": "What were total sales?", "expected": "$450,250", "must_include": ["450,250"]},
    {"question": "Which region sold the least?", "expected": "West, $87,650", "must_include": ["West"], "follow_ups": 1},
]


class TestChatEval(unittest.TestCase):
    def _cfg(self, url, provider):
        return ChatEvalConfig(endpoint={"url": f"{url}/api/chat", "response_path": "answer"}, cases=CASES,
                              persona_ids=["builtin_04", "builtin_06"], personas_per_case=2, seed=1,
                              brain={"provider": provider}, parallel=3)

    def test_judge_catches_wrong_answer(self):
        events = []
        ctx = RunContext(run_id="chat1", settings={}, emit=lambda t, d: events.append((t, d)))
        with DemoSite() as site, mock.patch("botarmy.chateval.runner.get_brain", return_value=ScriptedBrain()):
            s = asyncio.run(run_chat_eval(ctx, self._cfg(site.url, "claude")))
        self.assertEqual(s["conversations"], 6)
        by_case = {c["question"]: c for c in s["by_case"]}
        self.assertEqual(by_case["Which region sold the most?"]["pass_rate"], 0.0)  # planted bug caught
        self.assertEqual(by_case["What were total sales?"]["pass_rate"], 1.0)
        self.assertEqual(by_case["Which region sold the least?"]["pass_rate"], 1.0)
        self.assertEqual(s["hallucinations"], 2)
        fail = s["failures"][0]
        self.assertIn("North", fail["turns"][0]["answer"])
        self.assertTrue(fail["asked_as"].startswith("hey,"))  # rephrased in persona voice
        least = next(r for r in s["results"] if r["question"].endswith("least?"))
        self.assertEqual(len(least["turns"]), 2)  # one follow-up turn
        self.assertGreater(s["latency_ms"]["p95"], 0)
        self.assertTrue(any(t == "chat_result" for t, _ in events))

    def test_monkey_mode_uses_rules_only(self):
        ctx = RunContext(run_id="chat2", settings={})
        with DemoSite() as site:
            s = asyncio.run(run_chat_eval(ctx, self._cfg(site.url, "monkey")))
        self.assertEqual(s["passed"], 4)  # 'most' fails its must_include rule for both personas
        self.assertIsNone(s["scores"]["correctness"])
        self.assertEqual(s["failures"][0]["missing"], ["East"])

    def test_body_template_escapes(self):
        body = render_body('{"message": "{{message}}", "h": {{history_json}}}', 'say "hi"\n', "s1", [{"role": "user"}])
        self.assertEqual(body, {"message": 'say "hi"\n', "h": [{"role": "user"}]})


if __name__ == "__main__":
    unittest.main()
