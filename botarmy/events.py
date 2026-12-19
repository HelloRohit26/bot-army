"""Live event stream. Every run emits events (bot step, issue found, metrics tick...).

Events are saved to the database and pushed to subscribers (WebSocket clients, the CLI
printer). A subscriber of "*" receives the events of every run.
"""

import asyncio
from typing import Callable

from botarmy.db import Store


class EventBus:
    def __init__(self, store: Store):
        self.store = store
        self._subs: dict[str, set[asyncio.Queue]] = {}
        self._listeners: list[Callable[[dict], None]] = []

    def subscribe(self, run_id: str = "*", maxsize: int = 2000) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=maxsize)
        self._subs.setdefault(run_id, set()).add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue, run_id: str = "*") -> None:
        self._subs.get(run_id, set()).discard(q)

    def add_listener(self, fn: Callable[[dict], None]) -> None:
        """Synchronous callback for every event (used by the CLI)."""
        self._listeners.append(fn)

    def publish(self, run_id: str, type_: str, data: dict, persist: bool = True) -> dict:
        event = (self.store.add_event(run_id, type_, data) if persist
                 else {"run_id": run_id, "seq": 0, "type": type_, "data": data})
        for key in (run_id, "*"):
            for q in list(self._subs.get(key, ())):
                try:
                    q.put_nowait(event)
                except asyncio.QueueFull:
                    pass  # a slow client misses live ticks; it can re-read history
        for fn in self._listeners:
            try:
                fn(event)
            except Exception:
                pass
        return event
