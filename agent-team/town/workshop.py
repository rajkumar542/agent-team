"""The parallel build: workers, the watcher and the merge queue.

Gas Town names in brackets.

  Dispatcher  [Mayor slinging work]  starts every *ready* task (all dependencies done) in its
              own Git worktree, up to `max_workers` at a time. The task is written into the
              worktree as `.town/hook.md` [the hook] and the worker must finish it.
  Watcher     [Witness]  checks every running worker. Crashed, timed-out or killed workers are
              restarted with `claude --resume`, continuing in the same worktree, so no work is
              lost [GUPP + durable state]. After `max_attempts` the task is escalated to you.
  Merge queue [Refinery]  merges finished branches into main ONE AT A TIME: bring in latest
              main -> resolve conflicts (merge agent) -> run the project's checks -> fast-forward
              main. Failing checks go back to the same worker with the error output.
"""
from __future__ import annotations

import json
import random
import time
from pathlib import Path

from . import board as B
from . import config as C
from . import gitops as G
from . import schemas as S
from .claude import Session
from .events import EventLog

# Live worker sessions, by task id. Not saved: after an orchestrator restart, any task still
# marked in_progress has no live session and is recovered by the watcher.
LIVE: dict[str, Session] = {}
CHAOS: dict[str, float] = {}   # task id -> time at which the chaos monkey kills it


def load_project(repo: Path) -> dict:
    p = repo / "town.json"
    if p.exists():
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            pass
    return {"setup": [], "test": [], "build": [], "lint": []}


class Workshop:
    def __init__(self, cfg: C.RunConfig, events: EventLog):
        self.cfg, self.events = cfg, events
        self.repo = cfg.repo
        self.board = B.Board(self.repo)

    # =====================================================================
    # Main loop
    # =====================================================================
    def run(self, stop_on_change: bool = True, poll_s: float = 3.0) -> dict:
        """Work until the board can make no more progress (or, with stop_on_change, until at
        least one task reached done/blocked so LangGraph can save a checkpoint)."""
        self.board.load()
        self._recover_orphans()
        start_done = len(self.board.by_status(B.DONE, B.BLOCKED))
        while True:
            self._watch()
            self._refinery()
            self._dispatch()
            self._save()
            if not self._active():
                break
            # Return to LangGraph after progress so it saves a checkpoint. Live workers keep
            # running in the background and are picked up again on the next call.
            if stop_on_change and len(self.board.by_status(B.DONE, B.BLOCKED)) > start_done:
                break
            time.sleep(poll_s)
        return self.board.summary()

    def finished(self) -> bool:
        self.board.load()
        return not self._active()

    def _active(self) -> bool:
        if LIVE or self.board.by_status(B.MERGING):
            return True
        if self.board.by_status(B.FAILED):
            return True  # the dispatcher either retries or escalates it next cycle
        return bool(self.board.ready())

    def _save(self) -> None:
        self.board.save()
        try:
            G.commit_paths(self.repo, "board: update task status", ".board")
        except G.GitError:
            pass

    # =====================================================================
    # Dispatcher
    # =====================================================================
    def _dispatch(self) -> None:
        capacity = self.cfg.workers() - len(LIVE)
        if capacity <= 0:
            return
        # Retries first (the watcher queued them as FAILED), then new ready work.
        retry = [t for t in self.board.by_status(B.FAILED)]
        for t in retry:
            if capacity <= 0:
                return
            if t["attempts"] >= self.cfg.max_attempts:
                self._escalate(t, f"failed {t['attempts']} times")
                continue
            self._start(t, mode="resume")
            capacity -= 1
        for t in self.board.ready():
            if capacity <= 0:
                return
            self._start(t, mode="new")
            capacity -= 1

    def _start(self, t: dict, mode: str, fix_prompt: str | None = None) -> None:
        tid = t["id"]
        branch = t.get("branch") or f"task/{tid}"
        wt = Path(t.get("worktree") or (self.cfg.wt_root / tid))
        G.add_worktree(self.repo, wt, branch)
        hook = wt / ".town" / "hook.md"
        hook.parent.mkdir(parents=True, exist_ok=True)
        hook.write_text(self._task_prompt(t), encoding="utf-8")

        attempt = t["attempts"] + 1
        resume_sid = None
        if fix_prompt:
            prompt = fix_prompt
            resume_sid = t.get("session_id")
        elif mode == "resume":
            # Attempt 2 resumes the old conversation; later attempts start fresh from the hook.
            prompt = S.render("resume", hook=".town/hook.md")
            if t.get("session_id") and t.get("resume_ok", True):
                resume_sid = t["session_id"]
            else:
                prompt = hook.read_text(encoding="utf-8") + "\n\n" + prompt
        else:
            prompt = hook.read_text(encoding="utf-8")

        s = Session(self.cfg, self.events, role=t["role"], cwd=wt, prompt=prompt,
                    label=f"{tid}-a{attempt}", task_id=tid, schema=S.WORK,
                    resume_session=resume_sid, attempt=attempt).start()
        LIVE[tid] = s
        if (self.cfg.chaos > 0 and mode == "new" and not fix_prompt
                and random.random() < self.cfg.chaos):
            lo, hi = self.cfg.chaos_window
            CHAOS[tid] = time.time() + random.uniform(lo, hi)
        self.board.update(tid, status=B.RUNNING, attempts=attempt, branch=branch,
                          worktree=str(wt), session_id=s.session_id, pid=s.pid,
                          started_at=t.get("started_at") or time.time())
        self.events.emit("task_started", task=tid, role=t["role"], attempt=attempt, mode=mode,
                         fix=bool(fix_prompt), session_id=s.session_id)

    def _task_prompt(self, t: dict) -> str:
        notes = ""
        if t.get("notes"):
            notes = "## Notes from earlier attempts / the orchestrator\n" + "\n".join(
                f"- {n}" for n in t["notes"][-8:])
        return S.render("worker", id=t["id"], title=t["title"], role=t["role"],
                        paths=", ".join(t.get("paths") or []) or "(see description)",
                        depends_on=", ".join(t.get("depends_on") or []) or "nothing",
                        description=t["description"], acceptance=t.get("acceptance") or [],
                        notes=notes)

    # =====================================================================
    # Watcher (Witness)
    # =====================================================================
    def _watch(self) -> None:
        for tid, s in list(LIVE.items()):
            if s.running():
                if s.elapsed() > self.cfg.task_timeout_min * 60:
                    s.kill("timeout")
                elif tid in CHAOS and time.time() >= CHAOS[tid]:
                    self.events.emit("chaos_kill", task=tid, after_s=round(s.elapsed(), 1))
                    s.kill("chaos")
                else:
                    continue
            CHAOS.pop(tid, None)
            LIVE.pop(tid)
            self._finished(tid, s)

    def _finished(self, tid: str, s: Session) -> None:
        res = s.finish()
        t = self.board.tasks[tid]
        t["pid"] = None
        if res["session_id"]:
            t["session_id"] = res["session_id"]
        out = res.get("structured") or {}
        if res["ok"] and out.get("status") == "blocked":
            self.board.note(tid, f"worker reported blocked: {out.get('notes') or out.get('summary')}")
            self._escalate(t, "worker reported it is blocked")
            return
        if res["ok"]:
            if out.get("summary"):
                self.board.note(tid, f"worker: {out['summary'][:300]}")
            if out.get("notes"):
                self.board.note(tid, f"worker notes: {out['notes'][:300]}")
            t["status"] = B.MERGING
            return
        # Crash, timeout, chaos kill, API error, or no valid answer -> recover later.
        reason = res["killed"] or (f"exit code {res['rc']}" if res["rc"] else "no valid result")
        quick_resume_fail = s.resume and s.elapsed() < 20 and not res["killed"]
        t["resume_ok"] = not quick_resume_fail
        t["status"] = B.FAILED
        t["failures"] = t.get("failures", 0) + 1
        self.board.note(tid, f"attempt {t['attempts']} failed: {reason}")
        self.events.emit("task_failed", task=tid, attempt=t["attempts"], reason=reason,
                         error=(res.get("error_tail") or "")[-500:])

    def _recover_orphans(self) -> None:
        for t in self.board.by_status(B.RUNNING):
            if t["id"] not in LIVE:
                t["status"] = B.FAILED
                t["failures"] = t.get("failures", 0) + 1
                self.board.note(t["id"], "orchestrator restarted while this task was running")
                self.events.emit("task_failed", task=t["id"], attempt=t["attempts"],
                                 reason="orphaned (orchestrator restart)")

    def _escalate(self, t: dict, why: str) -> None:
        t["status"] = B.BLOCKED
        self.events.emit("task_escalated", task=t["id"], reason=why)
        if t.get("worktree"):
            pass  # keep the worktree so a human (or a retry) can inspect it

    # =====================================================================
    # Merge queue (Refinery) — strictly one branch at a time
    # =====================================================================
    def _refinery(self) -> None:
        for t in sorted(self.board.by_status(B.MERGING), key=lambda x: x.get("started_at") or 0):
            self._merge_one(t)
            self._save()

    def _merge_one(self, t: dict) -> None:
        tid, branch = t["id"], t["branch"]
        wt = Path(t["worktree"])
        G.commit_all(wt, f"{tid}: leftover changes committed by merge queue")

        # 1) bring the latest main into the branch
        p = G.git(wt, "merge", "--no-edit", "main", check=False)
        if p.returncode != 0:
            files = G.conflicted_files(wt)
            G.git(wt, "merge", "--abort", check=False)
            self.events.emit("merge_conflict", task=tid, files=files)
            if not self._resolve_conflict(t, files):
                self.board.note(tid, f"merge conflict could not be resolved: {files}")
                self._escalate(t, "merge conflict could not be resolved")
                return
            self.events.emit("merge_resolved", task=tid, files=files)

        if G.commits_ahead(self.repo, branch) == 0:
            self._mark_done(t, merged=False)
            return

        # 2) run the project's checks on the combined code
        ok, cmd, output = self.checks(wt)
        if not ok:
            t["test_failures"] = t.get("test_failures", 0) + 1
            self.events.emit("merge_test_fail", task=tid, command=cmd,
                             count=t["test_failures"], output=G.tail(output, 15))
            if t["test_failures"] > self.cfg.max_attempts:
                self.board.note(tid, f"checks still failing after {t['test_failures']} fixes: {cmd}")
                self._escalate(t, "checks keep failing")
                return
            fix = S.render("fix", id=tid, command=cmd, output=G.tail(output, 60))
            self.board.note(tid, f"sent back: `{cmd}` failed")
            self._start(t, mode="fix", fix_prompt=fix)
            return

        # 3) fast-forward main (main can't have moved: the queue is the only writer)
        t["main_before"] = G.out(self.repo, "rev-parse", "HEAD")
        p = G.git(self.repo, "merge", "--ff-only", branch, check=False)
        if p.returncode != 0:
            p = G.git(self.repo, "merge", "--no-ff", "--no-edit", branch, check=False)
            if p.returncode != 0:
                G.git(self.repo, "merge", "--abort", check=False)
                self._escalate(t, "fast-forward of main failed")
                return
        self._mark_done(t, merged=True)

    def _resolve_conflict(self, t: dict, files: list[str]) -> bool:
        s = Session(self.cfg, self.events, role="merge", cwd=Path(t["worktree"]),
                    prompt=S.render("merge", id=t["id"], title=t["title"], branch=t["branch"],
                                    files=files),
                    label=f"{t['id']}-merge{t.get('conflicts', 0) + 1}", task_id=t["id"],
                    schema=S.MERGE)
        t["conflicts"] = t.get("conflicts", 0) + 1
        res = s.run()
        wt = Path(t["worktree"])
        if G.merge_in_progress(wt):
            G.git(wt, "merge", "--abort", check=False)
            return False
        # Verify: main must now be fully contained in the branch
        p = G.git(wt, "merge-base", "--is-ancestor", "main", "HEAD", check=False)
        return res["ok"] and p.returncode == 0

    def _mark_done(self, t: dict, merged: bool) -> None:
        tid = t["id"]
        t["status"] = B.DONE
        t["finished_at"] = time.time()
        files = G.changed_files(self.repo, "HEAD", t.pop("main_before")) if merged else []
        self.events.emit("merged" if merged else "merged_noop", task=tid, attempts=t["attempts"],
                         test_failures=t.get("test_failures", 0), files=len(files))
        if t.get("failures", 0) > 0:
            self.events.emit("task_recovered", task=tid, failures=t["failures"])
        self.events.emit("task_done", task=tid, role=t["role"], attempts=t["attempts"],
                         first_try=(t["attempts"] == 1 and t.get("test_failures", 0) == 0
                                    and t.get("conflicts", 0) == 0))
        G.remove_worktree(self.repo, Path(t["worktree"]))

    # =====================================================================
    # Project checks (used by the merge queue and the verify step)
    # =====================================================================
    def checks(self, cwd: Path, which=("setup", "build", "test")) -> tuple[bool, str, str]:
        project = load_project(cwd)
        for key in which:
            for cmd in project.get(key) or []:
                rc, output = G.run_shell(cmd, cwd)
                if rc != 0:
                    return False, cmd, output
        return True, "", ""

    # =====================================================================
    # Human actions
    # =====================================================================
    def retry_blocked(self, note: str = "") -> list[str]:
        ids = []
        for t in self.board.by_status(B.BLOCKED):
            t.update(status=B.FAILED if t.get("worktree") else B.OPEN, attempts=0,
                     test_failures=0, resume_ok=False)
            if note:
                self.board.note(t["id"], f"human: {note}")
            ids.append(t["id"])
        self._save()
        return ids

    def skip_blocked(self) -> list[str]:
        ids = [t["id"] for t in self.board.by_status(B.BLOCKED)]
        self._save()
        return ids
