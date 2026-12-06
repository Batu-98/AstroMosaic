"""Live status of an agy-team run, for the agy-monitor pane.

The runner and the reviewer write `runs/status.json` at every stage change;
each finished run is appended to `runs/history.jsonl`. Writes are atomic
(temp file then replace) so a reader never sees half a file.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any

RUNS = Path(__file__).resolve().parents[1] / "runs"
STATUS = RUNS / "status.json"
HISTORY = RUNS / "history.jsonl"
USAGE_KEYS = ("input_tokens", "output_tokens", "thinking_tokens", "cache_read_tokens")


def _now_ms() -> int:
    return int(time.time() * 1000)


def _empty_usage() -> dict[str, int]:
    return dict.fromkeys(USAGE_KEYS, 0)


class Tracker:
    """Collects one run's stages, checks and Gemini usage and mirrors them to disk."""

    def __init__(self, task: str, kind: str, max_rounds: int = 0) -> None:
        self.state: dict[str, Any] = {
            "task": task,
            "kind": kind,
            "stage": "starting",
            "round": 0,
            "maxRounds": max_rounds,
            "startedAt": _now_ms(),
            "updatedAt": _now_ms(),
            "checks": [],
            "verdict": None,
            "done": False,
            "ok": None,
            "coder": _empty_usage(),
            "reviewer": _empty_usage(),
            "pid": os.getpid(),
        }
        self._write()

    def stage(self, name: str, **fields: Any) -> None:
        self.state["stage"] = name
        self.state.update(fields)
        self._write()

    def add_usage(self, role: str, reply: dict[str, Any]) -> None:
        usage = reply.get("usage") or {}
        totals = self.state[role]
        for key in USAGE_KEYS:
            totals[key] += int(usage.get(key, 0) or 0)
        self._write()

    def checks(self, results: list[tuple[str, bool, str]]) -> None:
        self.state["checks"] = [{"cmd": cmd, "ok": ok} for cmd, ok, _ in results]
        self._write()

    def finish(self, ok: bool, verdict: str | None = None) -> None:
        self.state.update(stage="done", done=True, ok=ok)
        if verdict:
            self.state["verdict"] = verdict
        self._write()
        with HISTORY.open("a", encoding="utf-8") as history:
            history.write(json.dumps(self.state) + "\n")

    def _write(self) -> None:
        RUNS.mkdir(exist_ok=True)
        self.state["updatedAt"] = _now_ms()
        temp = STATUS.with_suffix(".tmp")
        temp.write_text(json.dumps(self.state), encoding="utf-8")
        os.replace(temp, STATUS)
