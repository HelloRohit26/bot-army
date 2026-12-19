"""Brain adapters, tested against fake clients (no network, no API cost)."""

import asyncio
import unittest
from types import SimpleNamespace

from google.genai import types

from botarmy.brains.base import ToolResult, Usage, loose_schema, strict_schema
from botarmy.brains.claude import ClaudeBrain
from botarmy.brains.gemini import GeminiBrain
from botarmy.brains.monkey import MonkeyBrain, fake_value
from botarmy.explore.tools import EXPLORE_TOOLS


class FakeAnthropicMessages:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    async def create(self, **kwargs):
        self.calls.append(kwargs)
        return self.responses.pop(0)


def claude_resp(blocks, stop="tool_use"):
    usage = SimpleNamespace(input_tokens=100, output_tokens=20, cache_read_input_tokens=50, cache_creation_input_tokens=0)
    return SimpleNamespace(content=blocks, stop_reason=stop, usage=usage)


class TestClaudeAdapter(unittest.TestCase):
    def test_tool_loop_and_request_shape(self):
        msgs = FakeAnthropicMessages([
            claude_resp([SimpleNamespace(type="thinking", thinking=""),
                         SimpleNamespace(type="tool_use", id="tu_1", name="click", input={"element_id": 3})]),
            claude_resp([SimpleNamespace(type="text", text="done")], stop="end_turn"),
        ])
        client = SimpleNamespace(beta=SimpleNamespace(messages=msgs))
        brain = ClaudeBrain("claude-opus-5-5", client=client, effort="medium")
        session = brain.start("system prompt", EXPLORE_TOOLS)

        async def go():
            t1 = await session.send_user("start")
            self.assertEqual(t1.tool_calls[0].name, "click")
            self.assertEqual(t1.tool_calls[0].args, {"element_id": 3})
            t2 = await session.send_tool_results([ToolResult(t1.tool_calls[0], "Clicked", image_jpeg=b"\xff\xd8jpg")], note="2 left")
            self.assertEqual(t2.text, "done")
            self.assertEqual(t2.stop, "end")
        asyncio.run(go())

        first = msgs.calls[0]
        self.assertEqual(first["model"], "claude-opus-5-5")
        self.assertEqual(first["output_config"], {"effort": "medium"})
        self.assertEqual(first["fallbacks"], "default")
        self.assertTrue(all(t["strict"] for t in first["tools"]))
        self.assertFalse(first["tools"][0]["input_schema"]["additionalProperties"])
        second = msgs.calls[1]["messages"]
        self.assertEqual(second[1]["role"], "assistant")  # full content kept, thinking included
        self.assertEqual(second[1]["content"][0].type, "thinking")
        result_block = second[2]["content"][0]
        self.assertEqual(result_block["tool_use_id"], "tu_1")
        self.assertEqual(result_block["content"][1]["type"], "image")
        self.assertEqual(second[2]["content"][1], {"type": "text", "text": "2 left"})
        self.assertEqual(brain.cost_usd(Usage(input_tokens=1_000_000)), 4.0)

    def test_haiku_gets_no_fallbacks(self):
        msgs = FakeAnthropicMessages([claude_resp([SimpleNamespace(type="text", text="{\"a\": 1}")], stop="end_turn")])
        brain = ClaudeBrain("claude-haiku-5-5", client=SimpleNamespace(beta=SimpleNamespace(messages=msgs)), effort=None)
        data, _ = asyncio.run(brain.complete_json("s", "p", {"type": "object", "properties": {"a": {"type": "integer"}}}))
        self.assertEqual(data, {"a": 1})
        call = msgs.calls[0]
        self.assertNotIn("fallbacks", call)
        self.assertEqual(call["output_config"]["format"]["type"], "json_schema")


class FakeGeminiModels:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    async def generate_content(self, *, model, contents, config):
        self.calls.append({"model": model, "contents": list(contents) if isinstance(contents, list) else contents, "config": config})
        return self.responses.pop(0)


def gemini_resp(parts, finish="STOP"):
    return types.GenerateContentResponse(
        candidates=[types.Candidate(content=types.Content(role="model", parts=parts), finish_reason=finish)],
        usage_metadata=types.GenerateContentResponseUsageMetadata(prompt_token_count=200, candidates_token_count=30,
                                                                  thoughts_token_count=10, cached_content_token_count=50))


class TestGeminiAdapter(unittest.TestCase):
    def test_function_calling_roundtrip(self):
        models = FakeGeminiModels([
            gemini_resp([types.Part(function_call=types.FunctionCall(name="type_text", id="fc1",
                                                                     args={"element_id": 2, "text": "hi", "press_enter": True}))]),
            gemini_resp([types.Part(text="All done")]),
        ])
        client = SimpleNamespace(aio=SimpleNamespace(models=models))
        brain = GeminiBrain("my-gemini-model", client=client, price_in=1, price_out=2)
        session = brain.start("be a user", EXPLORE_TOOLS)

        async def go():
            t1 = await session.send_user("Your task")
            self.assertEqual(t1.stop, "tool_use")
            self.assertEqual(t1.tool_calls[0].args["text"], "hi")
            self.assertEqual(t1.usage.input_tokens, 150)
            self.assertEqual(t1.usage.output_tokens, 40)
            t2 = await session.send_tool_results([ToolResult(t1.tool_calls[0], "Typed", image_jpeg=b"img")])
            self.assertEqual(t2.text, "All done")
        asyncio.run(go())

        cfg = models.calls[0]["config"]
        self.assertTrue(cfg.automatic_function_calling.disable)
        decl = cfg.tools[0].function_declarations[0]
        self.assertEqual(decl.name, "get_page")
        self.assertNotIn("additionalProperties", decl.parameters_json_schema)
        history = models.calls[1]["contents"]
        self.assertEqual([c.role for c in history], ["user", "model", "user"])
        fr = history[2].parts[0].function_response
        self.assertEqual((fr.name, fr.id, fr.response), ("type_text", "fc1", {"result": "Typed"}))
        self.assertEqual(history[2].parts[1].inline_data.mime_type, "image/jpeg")

    def test_blocked_is_refusal_and_json(self):
        models = FakeGeminiModels([gemini_resp([types.Part(text="")], finish="SAFETY"),
                                   gemini_resp([types.Part(text='{"x": "y"}')])])
        brain = GeminiBrain("m", client=SimpleNamespace(aio=SimpleNamespace(models=models)))
        turn = asyncio.run(brain.start("s", EXPLORE_TOOLS).send_user("hi"))
        self.assertEqual(turn.stop, "refusal")
        data, _ = asyncio.run(brain.complete_json("s", "p", {"type": "object", "properties": {"x": {"type": "string"}}}))
        self.assertEqual(data, {"x": "y"})
        self.assertEqual(models.calls[1]["config"].response_mime_type, "application/json")

    def _busy(self, failures, code=503, message="high demand"):
        from google.genai import errors

        class Busy(FakeGeminiModels):
            async def generate_content(self, **kw):
                self.tries = getattr(self, "tries", 0) + 1
                if self.tries <= failures:
                    raise errors.APIError(code, {"error": {"message": message, "status": "X"}})
                return await super().generate_content(**kw)
        models = Busy([gemini_resp([types.Part(text="OK")])])
        brain = GeminiBrain("m", client=SimpleNamespace(aio=SimpleNamespace(models=models)))
        self.assertGreaterEqual(sum(brain.retry_waits), 60)  # long enough for a spike to pass
        brain.retry_waits = (0,) * len(brain.retry_waits)
        return brain, models

    def test_waits_out_a_busy_model(self):
        brain, models = self._busy(failures=5)
        self.assertEqual(asyncio.run(brain.complete_text("s", "p"))[0], "OK")
        self.assertEqual(models.tries, 6)

    def test_gives_up_with_a_clear_message(self):
        from botarmy.brains.base import BrainError
        brain, models = self._busy(failures=99)
        with self.assertRaisesRegex(BrainError, "overloaded"):
            asyncio.run(brain.complete_text("s", "p"))
        self.assertEqual(models.tries, 7)
        brain, models = self._busy(99, 429, "Quota exceeded: GenerateRequestsPerDayPerProject")
        with self.assertRaisesRegex(BrainError, "today's quota"):
            asyncio.run(brain.complete_text("s", "p"))
        self.assertEqual(models.tries, 1)

    def test_stop_button_wins_over_a_waiting_brain(self):
        from botarmy.explore.runner import Stopped, _think
        from botarmy.runs.context import RunContext

        async def go():
            ctx = RunContext(run_id="x", settings={})
            asyncio.get_running_loop().call_later(0.05, ctx.cancelled.set)
            with self.assertRaises(Stopped):
                await asyncio.wait_for(_think(ctx, asyncio.sleep(60)), 2)
        asyncio.run(go())

    def test_needs_model(self):
        from botarmy.brains.base import BrainError
        with self.assertRaises(BrainError):
            GeminiBrain("", client=object())


class TestMonkey(unittest.TestCase):
    PAGE = ("URL: http://localhost/signup.html\nTitle: Sign up\n\nInteractive elements:\n"
            '  [1] a "Home" -> /index.html\n  [2] input "Email" (empty)\n  [3] input[password] "Password" (empty)\n'
            '  [4] select "Plan" options: Free | Pro\n  [5] button[submit] "Create account"\n')

    def test_fills_form_then_submits_then_finishes(self):
        session = MonkeyBrain(seed=3).start("", EXPLORE_TOOLS, hints={"max_steps": 12, "chaos": 0})

        async def go():
            calls = []
            turn = await session.send_user("go")
            for _ in range(40):
                call = turn.tool_calls[0]
                calls.append(call)
                if call.name == "finish":
                    break
                content = self.PAGE if call.name == "get_page" else "ok"
                turn = await session.send_tool_results([ToolResult(call, content)])
            return calls
        calls = asyncio.run(go())
        names = [c.name for c in calls]
        typed = [c.args["element_id"] for c in calls if c.name == "type_text"]
        self.assertEqual(typed[:2], [2, 3])
        self.assertIn("select_option", names)
        self.assertIn({"element_id": 5}, [c.args for c in calls if c.name == "click"])
        self.assertEqual(names[-1], "finish")
        self.assertLessEqual(len([c for c in calls if c.name != "get_page"]), 12)

    def test_fake_values(self):
        import random
        rng = random.Random(1)
        self.assertIn("@example.com", fake_value("email", "Email", rng, 0, {}))
        self.assertEqual(fake_value("text", "Coupon", rng, 0, {"coupon": "SAVE10"}), "SAVE10")

    def test_schema_helpers(self):
        s = strict_schema({"type": "object", "properties": {"a": {"type": "object", "properties": {"b": {"type": "string"}}}}})
        self.assertEqual(s["required"], ["a"])
        self.assertFalse(s["properties"]["a"]["additionalProperties"])
        self.assertNotIn("additionalProperties", loose_schema(s)["properties"]["a"])


if __name__ == "__main__":
    unittest.main()
