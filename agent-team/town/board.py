"""The shared task board, stored as .board/tasks.jsonl inside the product repo.

Inspired by Beads (Gas Town's Git-backed issue tracker): one task per line, committed
to Git, so the board survives crashes and anyone (human or agent) can read it.
Only the orchestrator writes to it, which avoids two agents editing it at once.

Task status flow:
    open -> in_progress -> merging -> done
                 |  ^          |
                 v  |          v
               failed (retried by the watcher)  -> blocked (needs you)
"""
from __future__ import annotations

import json
import time
from pathlib import Path

OPEN, RUNNING, MERGING, DONE, FAILED, BLOCKED = (
    "open", "in_progress", "merging", "done", "failed", "blocked")

FIELDS_DEFAULTS = {
    "title": "", "role": "backend", "description": "", "acceptance": [],
    "depends_on": [], "paths": [], "status": OPEN, "attempts": 0,
    "test_failures": 0, "branch": None, "worktree": None, "session_id": None,
    "pid": None, "started_at": None, "finished_at": None, "notes": [],
    "round": 0, "kind": "feature",
}


class Board:
    def __init__(self, repo: Path):
        self.repo = repo
        self.file = repo / ".board" / "tasks.jsonl"
        self.tasks: dict[str, dict] = {}
        self.load()

    # ---- storage -----------------------------------------------------------
    def load(self) -> None:
        self.tasks = {}
        if self.file.exists():
            for line in self.file.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    t = json.loads(line)
                    self.tasks[t["id"]] = {**FIELDS_DEFAULTS, **t}

    def save(self) -> None:
        self.file.parent.mkdir(parents=True, exist_ok=True)
        lines = [json.dumps(t, ensure_ascii=False) for t in self.tasks.values()]
        self.file.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")

    # ---- editing -----------------------------------------------------------
    def add(self, task: dict) -> dict:
        t = {**FIELDS_DEFAULTS, **task}
        t["id"] = str(t["id"])
        t["depends_on"] = [str(d) for d in t.get("depends_on", [])]
        self.tasks[t["id"]] = t
        return t

    def next_id(self, prefix: str = "T") -> str:
        n = 1
        while f"{prefix}{n}" in self.tasks:
            n += 1
        return f"{prefix}{n}"

    def update(self, tid: str, **fields) -> dict:
        t = self.tasks[tid]
        t.update(fields)
        return t

    def note(self, tid: str, text: str) -> None:
        self.tasks[tid]["notes"].append(f"{time.strftime('%H:%M:%S')} {text}")

    # ---- queries -----------------------------------------------------------
    def by_status(self, *statuses: str) -> list[dict]:
        return [t for t in self.tasks.values() if t["status"] in statuses]

    def ready(self) -> list[dict]:
        """Open tasks whose dependencies are all done (Beads calls this `bd ready`)."""
        done = {t["id"] for t in self.by_status(DONE)}
        out = []
        for t in self.by_status(OPEN):
            deps = [d for d in t["depends_on"] if d in self.tasks]
            if all(d in done for d in deps):
                out.append(t)
        return sorted(out, key=lambda t: _id_key(t["id"]))

    def unfinished(self) -> list[dict]:
        return self.by_status(OPEN, RUNNING, MERGING, FAILED)

    def stuck_forever(self) -> list[dict]:
        """Open tasks that can never start because a dependency is blocked."""
        blocked = {t["id"] for t in self.by_status(BLOCKED)}
        return [t for t in self.by_status(OPEN) if any(d in blocked for d in t["depends_on"])]

    def summary(self) -> dict:
        s: dict[str, int] = {}
        for t in self.tasks.values():
            s[t["status"]] = s.get(t["status"], 0) + 1
        return s

    def table(self) -> str:
        rows = ["| ID | Role | Status | Tries | Depends on | Title |", "|---|---|---|---|---|---|"]
        for t in sorted(self.tasks.values(), key=lambda t: _id_key(t["id"])):
            rows.append(f"| {t['id']} | {t['role']} | {t['status']} | {t['attempts']} | "
                        f"{', '.join(t['depends_on']) or '-'} | {t['title']} |")
        return "\n".join(rows)


def _id_key(tid: str):
    head = tid.rstrip("0123456789")
    num = tid[len(head):]
    return (head, int(num) if num else 0)
