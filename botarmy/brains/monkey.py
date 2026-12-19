"""Monkey brain: no AI, no cost. Explores randomly like a curious (or chaotic) user:
fills forms with fake or odd data, presses buttons, follows links, goes back.

It cannot judge UX, but combined with the automatic audits (404s, console errors,
accessibility, slow pages, layout overflow) it finds a lot of bugs for free, and it is
how Bot Army tests itself without API keys.
"""

import random
import re

from botarmy.brains.base import Brain, BrainError, BrainSession, ToolCall, ToolResult, ToolSpec, Turn, Usage

ELEMENT_RE = re.compile(r'^\s*\[(\d+)\]\s+(\w+)(?:\[([\w-]+)\])?\s+"(.*?)"(.*)$')
SUBMIT_WORDS = ("submit", "create", "sign", "send", "save", "continue", "next", "ask", "search", "go", "login",
                "log in", "register", "buy", "checkout", "➤")

CHAOS_VALUES = ["", " ", "a" * 300, "😀🔥💯", "-1", "0", "99999999999", "<b>bold</b>", "' OR '1'='1",
                "null", "Ünïcödé tëst", "test@", "@example.com"]


def fake_value(kind: str, label: str, rng: random.Random, chaos: int, test_data: dict) -> str:
    label_l = label.lower()
    for key, value in test_data.items():
        if key.lower() in label_l or key.lower() == kind:
            return value
    if chaos and rng.random() < chaos / 8:
        return rng.choice(CHAOS_VALUES)
    if kind == "email" or "email" in label_l:
        return f"test+monkey{rng.randint(1, 9999)}@example.com"
    if kind == "password" or "password" in label_l:
        return "Test!Passw0rd-123"
    if kind in ("tel",) or "phone" in label_l or "mobile" in label_l:
        return "5550100" + str(rng.randint(100, 999))
    if kind in ("number", "range"):
        return str(rng.randint(1, 100))
    if kind == "url":
        return "https://example.com"
    if kind == "date":
        return "2026-01-15"
    if "name" in label_l:
        return rng.choice(["Asha Verma", "John Test", "Maria Lopez", "Ravi Kumar"])
    if kind == "search" or "search" in label_l or "?" in label:
        return rng.choice(["total sales", "which region sold the most?", "pricing", "help"])
    return rng.choice(["hello", "test input", "Which region sold the most?", "123 Main Street"])


class MonkeyBrain(Brain):
    provider = "monkey"
    model = "monkey-v1"
    uses_ai = False

    def __init__(self, seed: int | None = None):
        super().__init__(0.0, 0.0)
        self.seed = seed

    def start(self, system: str, tools: list[ToolSpec], hints=None) -> BrainSession:
        hints = hints or {}
        seed = hints.get("seed", self.seed)
        return MonkeySession(random.Random(seed), int(hints.get("max_steps", 20)),
                             int(hints.get("chaos", 1)), hints.get("test_data") or {})

    async def complete_json(self, system: str, prompt: str, schema: dict) -> tuple[dict, Usage]:
        raise BrainError("The monkey brain has no AI. Pick Claude or Gemini for this feature.")

    async def complete_text(self, system: str, prompt: str) -> tuple[str, Usage]:
        raise BrainError("The monkey brain has no AI. Pick Claude or Gemini for this feature.")


class MonkeySession(BrainSession):
    def __init__(self, rng: random.Random, max_steps: int, chaos: int, test_data: dict):
        self.rng = rng
        self.max_steps = max_steps
        self.chaos = chaos
        self.test_data = test_data
        self.actions = 0
        self.n = 0
        self.url = ""
        self.elements: list[dict] = []
        self.filled: set[tuple[str, int]] = set()
        self.submitted: set[str] = set()
        self.clicked: set[str] = set()
        self.pages: set[str] = set()
        self.errors = 0

    def _call(self, name: str, args: dict) -> Turn:
        self.n += 1
        self.actions += name != "get_page"  # looking is free, as in the runner
        return Turn(tool_calls=[ToolCall(id=f"monkey_{self.n}", name=name, args=args)], stop="tool_use")

    def _parse(self, text: str) -> None:
        self.elements = []
        for line in text.splitlines():
            if line.startswith("URL: "):
                self.url = line[5:].strip()
                self.pages.add(self.url.split("#")[0])
            m = ELEMENT_RE.match(line)
            if m:
                eid, tag, typ, label, rest = m.groups()
                self.elements.append({"id": int(eid), "tag": tag, "type": typ or "", "label": label, "rest": rest})

    def _finish(self) -> Turn:
        return self._call("finish", {
            "task_completed": False,
            "summary": f"Monkey explored {len(self.pages)} page(s) with {self.actions} actions "
                       f"and hit {self.errors} failed action(s). See automatic findings for errors.",
            "ux_rating": 0, "nps": 0, "quote": "(monkey bot: no opinion)", "suggestions": []})

    def _next_action(self) -> Turn:
        if self.actions >= self.max_steps - 1:
            return self._finish()
        url = self.url
        inputs = [e for e in self.elements if e["tag"] in ("input", "textarea")
                  and e["type"] not in ("checkbox", "radio", "submit", "button", "file", "hidden")
                  and (url, e["id"]) not in self.filled and "(disabled)" not in e["rest"]]
        if inputs:
            e = inputs[0]
            self.filled.add((url, e["id"]))
            value = fake_value(e["type"], e["label"], self.rng, self.chaos, self.test_data)
            return self._call("type_text", {"element_id": e["id"], "text": value, "press_enter": False})
        selects = [e for e in self.elements if e["tag"] == "select" and (url, e["id"]) not in self.filled]
        if selects:
            e = selects[0]
            self.filled.add((url, e["id"]))
            options = [o.strip() for o in e["rest"].split("options:", 1)[-1].split("|") if o.strip()] if "options:" in e["rest"] else []
            if options:
                return self._call("select_option", {"element_id": e["id"], "label": self.rng.choice(options)})
        buttons = [e for e in self.elements if e["tag"] == "button" or e["type"] in ("submit", "button")]
        submit = [e for e in buttons if any(w in e["label"].lower() for w in SUBMIT_WORDS)]
        if submit and url not in self.submitted and any(k[0] == url for k in self.filled):
            self.submitted.add(url)
            return self._call("click", {"element_id": submit[0]["id"]})
        roll = self.rng.random()
        if roll < 0.08 and len(self.pages) > 1:
            return self._call("go_back", {})
        if roll < 0.16:
            return self._call("scroll", {"direction": self.rng.choice(["down", "down", "up"])})
        clickable = [e for e in self.elements if e["tag"] in ("a", "button") or e["type"] in ("submit", "button")]
        if not clickable:
            return self._call("go_back", {}) if len(self.pages) > 1 else self._finish()
        fresh = [e for e in clickable if f"{url}|{e['label']}|{e['rest']}" not in self.clicked]
        target = self.rng.choice(fresh or clickable)
        self.clicked.add(f"{url}|{target['label']}|{target['rest']}")
        return self._call("click", {"element_id": target["id"]})

    async def send_user(self, text: str) -> Turn:
        return self._call("get_page", {})

    async def send_tool_results(self, results: list[ToolResult], note: str | None = None) -> Turn:
        last = results[-1]
        if last.is_error:
            self.errors += 1
        if last.call.name == "get_page" and not last.is_error:
            self._parse(last.content)
            return self._next_action()
        if last.call.name == "finish":
            return Turn(stop="end")
        if self.actions >= self.max_steps - 1:
            return self._finish()
        return self._call("get_page", {})
