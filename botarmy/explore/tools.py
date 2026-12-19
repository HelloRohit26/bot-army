"""The tools a smart bot can use, described once in neutral JSON Schema.
Each brain adapter translates them for its provider."""

from botarmy.brains.base import ToolSpec


def _obj(props: dict) -> dict:
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


EL = {"type": "integer", "description": "Element number from get_page"}

EXPLORE_TOOLS = [
    ToolSpec("get_page", "Look at the current page: URL, title, visible text and a numbered list of things you can "
             "click or type into. Call it first and after any action that may change the page.", _obj({})),
    ToolSpec("click", "Click (tap) an element by its number from get_page.", _obj({"element_id": EL})),
    ToolSpec("type_text", "Clear a text field and type into it the way you would. Set press_enter to submit.",
             _obj({"element_id": EL, "text": {"type": "string"}, "press_enter": {"type": "boolean"}})),
    ToolSpec("select_option", "Choose an option in a dropdown by its visible label.",
             _obj({"element_id": EL, "label": {"type": "string"}})),
    ToolSpec("press_key", "Press a keyboard key (useful for keyboard-only navigation).",
             _obj({"key": {"type": "string", "enum": ["Enter", "Tab", "Shift+Tab", "Escape", "ArrowDown",
                                                       "ArrowUp", "Space", "Backspace"]}})),
    ToolSpec("hover", "Move the pointer over an element (menus, tooltips).", _obj({"element_id": EL})),
    ToolSpec("go_to", "Open a path or URL on the same website, e.g. /pricing.", _obj({"url": {"type": "string"}})),
    ToolSpec("go_back", "Press the browser back button.", _obj({})),
    ToolSpec("scroll", "Scroll the page.", _obj({"direction": {"type": "string", "enum": ["up", "down"]}})),
    ToolSpec("wait", "Wait for something to load (1-5 seconds).", _obj({"seconds": {"type": "number"}})),
    ToolSpec("report_issue", "Report a problem the moment you notice it: a bug, confusing text, slow step, missing "
             "feedback, layout, accessibility or trust problem. A screenshot is attached automatically.",
             _obj({"severity": {"type": "string", "enum": ["low", "medium", "high", "critical"]},
                   "category": {"type": "string", "enum": ["bug", "ux", "content", "accessibility", "performance",
                                                           "trust", "other"]},
                   "title": {"type": "string", "description": "Short title, under 12 words"},
                   "description": {"type": "string", "description": "What happened and what you expected"}})),
    ToolSpec("finish", "Stop and hand in your final feedback. Call it once: when the task is done, you give up, "
             "or you are stuck.",
             _obj({"task_completed": {"type": "boolean"},
                   "summary": {"type": "string", "description": "What you did and what happened, 2-4 sentences"},
                   "ux_rating": {"type": "integer", "description": "1 (awful) to 10 (excellent), as this persona"},
                   "nps": {"type": "integer", "description": "0-10: how likely you would recommend this to a friend"},
                   "quote": {"type": "string", "description": "One sentence of feedback in your own voice"},
                   "suggestions": {"type": "array", "items": {"type": "string"}},
                   "confusion_points": {"type": "array", "items": {"type": "string"},
                                        "description": "Moments you were unsure what to do"}})),
]

BROWSER_TOOL_NAMES = {"get_page", "click", "type_text", "select_option", "press_key", "hover", "go_to",
                      "go_back", "scroll", "wait"}
