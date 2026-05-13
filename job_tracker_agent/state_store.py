from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path


@dataclass
class TrackerState:
    last_completed_day: str | None = None
    last_run_finished_at: str | None = None


class StateStore:
    def __init__(self, path: Path) -> None:
        self._path = path

    def load(self) -> TrackerState:
        if not self._path.exists():
            return TrackerState()

        data = json.loads(self._path.read_text(encoding="utf-8"))
        return TrackerState(
            last_completed_day=data.get("last_completed_day"),
            last_run_finished_at=data.get("last_run_finished_at"),
        )

    def save(self, state: TrackerState) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._path.write_text(
            json.dumps(asdict(state), indent=2),
            encoding="utf-8",
        )

