"""Generate realistic personas from a short description of your users, using a brain."""

from botarmy.brains import get_brain
from botarmy.brains.base import Usage
from botarmy.models import Persona, PersonaGenerateRequest

PERSONA_SCHEMA = {
    "type": "object",
    "properties": {
        "personas": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "Short label, e.g. 'Busy pharmacist on mobile'"},
                    "age": {"type": "integer"},
                    "occupation": {"type": "string"},
                    "country": {"type": "string"},
                    "language": {"type": "string"},
                    "locale": {"type": "string", "description": "Browser locale like en-IN"},
                    "timezone": {"type": "string", "description": "IANA timezone"},
                    "device": {"type": "string", "enum": ["desktop", "laptop", "tablet", "iphone", "android_phone", "low_end_android"]},
                    "network": {"type": "string", "enum": ["wifi", "4g", "fast_3g", "slow_3g"]},
                    "tech_skill": {"type": "integer", "description": "1-5"},
                    "patience": {"type": "integer", "description": "1-5"},
                    "reading": {"type": "string", "enum": ["skims", "normal", "careful"]},
                    "chaos": {"type": "integer", "description": "0-5"},
                    "goals": {"type": "string"},
                    "behavior": {"type": "string"},
                    "frustrations": {"type": "string"},
                    "accessibility": {"type": "string"},
                },
            },
        }
    },
}

SYSTEM = ("You design realistic, diverse test-user personas for usability testing. Cover different ages, "
          "skill levels, devices, network quality, languages and accessibility needs that match the product's "
          "real audience. Never use real people's names or private data.")


def _clamp(v, lo, hi, default):
    try:
        return max(lo, min(hi, int(v)))
    except (TypeError, ValueError):
        return default


async def generate_personas(req: PersonaGenerateRequest, settings: dict) -> tuple[list[Persona], Usage, float | None]:
    brain = get_brain(req.brain, settings)
    prompt = f"Create {req.count} personas for this product and audience:\n\n{req.description}"
    data, usage = await brain.complete_json(SYSTEM, prompt, PERSONA_SCHEMA)
    out = []
    for raw in (data.get("personas") or [])[: req.count]:
        raw["tech_skill"] = _clamp(raw.get("tech_skill"), 1, 5, 3)
        raw["patience"] = _clamp(raw.get("patience"), 1, 5, 3)
        raw["chaos"] = _clamp(raw.get("chaos"), 0, 5, 0)
        raw["age"] = _clamp(raw.get("age"), 5, 110, 30)
        raw["tags"] = ["generated"]
        try:
            out.append(Persona(**{k: v for k, v in raw.items() if v is not None}))
        except Exception:
            continue
    return out, usage, brain.cost_usd(usage)
