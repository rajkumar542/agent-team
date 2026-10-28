"""The metrics log. Every important moment of a run is one line in events.jsonl.

The report (report.py) reads only this file, so every number in the paper can be
traced back to a timestamped line.
"""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path

_lock = threading.Lock()


class EventLog:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)

    def emit(self, type_: str, **fields) -> dict:
        ev = {"ts": round(time.time(), 3), "type": type_, **fields}
        line = json.dumps(ev, default=str)
        with _lock, open(self.path, "a", encoding="utf-8") as f:
            f.write(line + "\n")
        return ev

    def read(self) -> list[dict]:
        if not self.path.exists():
            return []
        out = []
        for line in self.path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line:
                try:
                    out.append(json.loads(line))
                except json.JSONDecodeError:
                    pass
        return out


# Event types used across the code base (kept here so the report and the code agree):
#   run_start, run_end, phase_start, phase_end
#   gate_wait, gate_decision                 (human approval points)
#   agent_start, agent_end                   (one Claude Code session/run)
#   task_created, task_started, task_failed, task_recovered, task_escalated, task_done
#   chaos_kill                               (failure injected on purpose)
#   merge_conflict, merge_resolved, merge_test_fail, merged
#   verify_result, deploy_result, intervention
