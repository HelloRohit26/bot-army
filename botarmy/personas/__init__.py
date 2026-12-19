"""Persona library: built-in personas, your custom ones, and squad building."""

import json
import random
from pathlib import Path

from botarmy.db import Store, new_id
from botarmy.models import Persona

BUILTIN_FILE = Path(__file__).with_name("builtin.json")


def builtin_personas() -> list[Persona]:
    raw = json.loads(BUILTIN_FILE.read_text(encoding="utf-8"))
    out = []
    for i, p in enumerate(raw, start=1):
        out.append(Persona(**p, id=f"builtin_{i:02d}", builtin=True))
    return out


def seed_builtins(store: Store, force: bool = False) -> int:
    """Copy built-in personas into the library (once, or again with force)."""
    added = 0
    for p in builtin_personas():
        if force or not store.get("personas", p.id):
            store.put("personas", p.id, p.model_dump())
            added += 1
    return added


def list_personas(store: Store) -> list[Persona]:
    return [Persona(**d) for d in store.list("personas")]


def save_persona(store: Store, persona: Persona) -> Persona:
    if not persona.id:
        persona.id = new_id("per_")
    store.put("personas", persona.id, persona.model_dump())
    return persona


def build_squad(count: int, pool: list[Persona], distribution: str = "even", seed: int | None = None) -> list[dict]:
    """Return `count` bots. 'even' spreads them over the personas, 'random' samples."""
    if not pool:
        raise ValueError("No personas to build a squad from")
    rng = random.Random(seed)
    if distribution == "random":
        chosen = [rng.choice(pool) for _ in range(count)]
    else:
        order = pool[:]
        rng.shuffle(order)
        chosen = [order[i % len(order)] for i in range(count)]
    return [{"bot_id": f"bot-{i + 1:04d}", "persona": p} for i, p in enumerate(chosen)]


def resolve_pool(store: Store | None, persona_ids: list[str], extra: list[Persona]) -> list[Persona]:
    library = list_personas(store) if store else builtin_personas()
    if not library:
        library = builtin_personas()
    pool = [p for p in library if p.id in persona_ids] if persona_ids else library
    missing = set(persona_ids) - {p.id for p in pool}
    if missing:
        raise ValueError(f"Unknown persona ids: {sorted(missing)}")
    return pool + list(extra)


def describe(p: Persona) -> str:
    """Persona as text for the brain's system prompt."""
    scale = {1: "very low", 2: "low", 3: "medium", 4: "high", 5: "very high"}
    lines = [
        f"- Who: {p.name}, age {p.age}" + (f", {p.occupation}" if p.occupation else "") + (f", from {p.country}" if p.country else ""),
        f"- Language you think and type in: {p.language}",
        f"- Tech skill: {scale[p.tech_skill]}. Patience: {scale[p.patience]}. Reading style: {p.reading}.",
    ]
    if p.goals:
        lines.append(f"- What you want: {p.goals}")
    if p.behavior:
        lines.append(f"- How you behave: {p.behavior}")
    if p.frustrations:
        lines.append(f"- What frustrates you: {p.frustrations}")
    if p.accessibility:
        lines.append(f"- Accessibility needs: {p.accessibility}")
    if p.chaos:
        lines.append(f"- Edge-case tendency: {p.chaos}/5. At higher levels you deliberately try odd inputs "
                     "(empty fields, very long text, emoji, negative numbers, double submits).")
    return "\n".join(lines)
