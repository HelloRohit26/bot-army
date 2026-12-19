"""Run saved plans on a schedule (every N minutes), e.g. a nightly smoke test of your site."""

import asyncio
import time

from botarmy.db import Store


class Scheduler:
    def __init__(self, store: Store, manager, interval_s: float = 20):
        self.store = store
        self.manager = manager
        self.interval_s = interval_s

    async def loop(self) -> None:
        while True:
            await asyncio.sleep(self.interval_s)
            try:
                await self.tick()
            except Exception:
                pass  # a broken schedule must not kill the loop

    async def tick(self, now: float | None = None) -> list[str]:
        now = now or time.time()
        started = []
        for s in self.store.list("schedules"):
            if not s.get("enabled", True) or (s.get("next_run_at") or 0) > now:
                continue
            plan = self.store.get("plans", s["plan_id"])
            s["next_run_at"] = now + s["every_minutes"] * 60
            if plan:
                try:
                    run = await self.manager.start(plan["kind"], plan["config"], name=f"{plan['name']} (scheduled)")
                    s["last_run_id"] = run["id"]
                    s["last_error"] = None
                    started.append(run["id"])
                except Exception as e:
                    s["last_error"] = str(e)[:300]
            else:
                s["last_error"] = "plan not found"
            self.store.put("schedules", s["id"], s)
        return started
