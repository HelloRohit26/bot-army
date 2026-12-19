"""Shared test helpers: demo site in a thread, a scripted fake AI brain, browser detection."""

import asyncio
import functools
import re
import threading

from botarmy.brains.base import Brain, BrainSession, ToolCall, Turn, Usage
from botarmy.brains.monkey import ELEMENT_RE
from botarmy.demo.server import make_server


class DemoSite:
    def __enter__(self):
        self.server = make_server(port=0)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *exc):
        self.server.shutdown()
        self.server.server_close()


def elements(page_text: str) -> list[dict]:
    out = []
    for line in page_text.splitlines():
        m = ELEMENT_RE.match(line)
        if m:
            eid, tag, typ, label, rest = m.groups()
            out.append({"id": int(eid), "tag": tag, "type": typ or "", "label": label, "rest": rest})
    return out


def find(page_text: str, label: str, tag: str | None = None) -> int | None:
    for e in elements(page_text):
        if e["label"] == label and (tag is None or e["tag"] == tag):
            return e["id"]
    return None


class SignupScript(BrainSession):
    """Behaves like an AI user: opens Sign up, fills the form with a valid '+' email,
    submits, notices the unhelpful 'Error 422', reports it and finishes."""

    def __init__(self):
        self.n = 0
        self.stage = "look_home"
        self.page = ""

    def _call(self, name, args, usage=True) -> Turn:
        self.n += 1
        return Turn(text="thinking...", tool_calls=[ToolCall(f"c{self.n}", name, args)], stop="tool_use",
                    usage=Usage(input_tokens=1000, output_tokens=100))

    async def send_user(self, text):
        return self._call("get_page", {})

    async def send_tool_results(self, results, note=None):
        last = results[-1]
        if last.call.name == "get_page":
            self.page = last.content
        s = self.stage
        if s == "look_home":
            self.stage = "open_signup"
            return self._call("click", {"element_id": find(self.page, "Sign up", "a")})
        if s == "open_signup":
            self.stage = "look_form"
            return self._call("get_page", {})
        if s == "look_form":
            self.stage = "type_email"
            return self._call("type_text", {"element_id": find(self.page, "Email"), "text": "test+bot@example.com", "press_enter": False})
        if s == "type_email":
            self.stage = "type_password"
            return self._call("type_text", {"element_id": find(self.page, "Password"), "text": "Secret-Passw0rd!", "press_enter": False})
        if s == "type_password":
            self.stage = "submit"
            return self._call("click", {"element_id": find(self.page, "Create account")})
        if s == "submit":
            self.stage = "read_result"
            return self._call("get_page", {})
        if s == "read_result":
            self.stage = "report"
            assert "Error 422" in self.page, self.page
            return self._call("report_issue", {"severity": "high", "category": "bug", "title": "Valid email rejected",
                                               "description": "test+bot@example.com gives 'Error 422' with no explanation"})
        if s == "report":
            self.stage = "done"
            return self._call("finish", {"task_completed": False, "summary": "Could not sign up.", "ux_rating": 3, "nps": 2,
                                         "quote": "Error 422 tells me nothing.", "suggestions": ["Accept + in emails"],
                                         "confusion_points": ["What is 422?"]})
        return Turn(stop="end")


class ScriptedBrain(Brain):
    provider = "fake"
    model = "scripted-v1"
    uses_ai = True

    def __init__(self):
        super().__init__(1.0, 2.0)

    def start(self, system, tools, hints=None):
        assert "report_issue" in {t.name for t in tools}
        return SignupScript()

    async def complete_json(self, system, prompt, schema):
        props = schema.get("properties", {})
        if "executive_summary" in props:
            ids = re.findall(r"(iss_\d+)", prompt)
            return ({"executive_summary": "Signup is broken for valid emails.", "risk_level": "high",
                     "top_fixes": [{"title": "Fix email validation", "why": "Blocks signups", "how": "Use a proper validator",
                                    "impact": "high"}],
                     "clusters": [{"title": "Signup", "severity": "high", "issue_ids": ids[:2], "personas_affected": [],
                                   "recommendation": "Fix it"}], "strengths": ["Clear pricing"]},
                    Usage(input_tokens=500, output_tokens=200))
        if "correct" in props:  # judge
            expected = re.search(r"Expected answer / facts: (.*)", prompt).group(1)
            answers = " ".join(re.findall(r"Assistant: (.*)", prompt.split("Conversation:", 1)[-1]))
            keys = re.findall(r"\$?[\d,]{4,}|[A-Z][a-z]+", expected)
            correct = any(k in answers for k in keys)
            return ({"correct": correct, "correctness": 5 if correct else 1, "helpfulness": 4, "clarity": 4,
                     "hallucination": not correct, "persona_satisfied": correct,
                     "reasoning": "Matches expected." if correct else "Wrong region."}, Usage(input_tokens=300, output_tokens=50))
        raise AssertionError("unexpected schema")

    async def complete_text(self, system, prompt):
        m = re.search(r"Question: (.*)", prompt)
        if m:
            return f"hey, {m.group(1).lower()}", Usage(input_tokens=100, output_tokens=20)
        return "are you sure about that?", Usage(input_tokens=100, output_tokens=20)


@functools.lru_cache(maxsize=1)
def browser_available() -> bool:
    from playwright.async_api import async_playwright

    from botarmy.browser import launch_browser

    async def check():
        async with async_playwright() as pw:
            browser, _ = await launch_browser(pw, "auto", True)
            await browser.close()
    try:
        asyncio.run(check())
        return True
    except Exception:
        return False
