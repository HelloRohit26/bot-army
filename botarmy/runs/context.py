"""What a running test gets: its id, settings, an event emitter, a cancel flag and a folder."""

import asyncio
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from botarmy import config
from botarmy.db import Store


@dataclass
class RunContext:
    run_id: str
    settings: dict
    emit: Callable[[str, dict], None] = lambda t, d: None
    store: Store | None = None
    cancelled: asyncio.Event = field(default_factory=asyncio.Event)
    artifacts_root: Path = config.ARTIFACTS_DIR

    @property
    def artifacts_dir(self) -> Path:
        path = self.artifacts_root / self.run_id
        path.mkdir(parents=True, exist_ok=True)
        return path

    def url(self, rel: str) -> str:
        """Public URL of a file inside this run's artifact folder."""
        return f"/artifacts/{self.run_id}/{rel}".replace("\\", "/")
