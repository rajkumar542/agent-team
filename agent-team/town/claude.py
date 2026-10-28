"""Starting Claude Code sessions in headless mode (`claude -p`).

Every agent in the team is a separate Claude Code session. In Gas Town terms the
*session* is disposable ("cattle"); the *task* on the board is what persists.

Each session:
  * runs in its own folder (a worker gets its own Git worktree),
  * gets the dev-team agent file for its role appended to its system prompt,
  * reports time, tokens and cost as JSON, which goes into the metrics log.

For tests, set TOWN_CLAUDE_CMD to a stand-in command (see tests/fake_claude.py).
"""
from __future__ import annotations

import json
import os
import shlex
import shutil
import signal
import subprocess
import sys
import time
import uuid
from pathlib import Path

from . import config as C
from .events import EventLog

IS_WINDOWS = os.name == "nt"


def claude_cmd() -> list[str]:
    override = os.environ.get("TOWN_CLAUDE_CMD")
    if override:
        return shlex.split(override, posix=not IS_WINDOWS)
    exe = shutil.which("claude") or shutil.which("claude.exe") or shutil.which("claude.cmd")
    if not exe:
        raise SystemExit("Claude Code is not installed or not on PATH. Install it, then run `claude` once to sign in.")
    return [exe]


def system_prompt_file(cfg: C.RunConfig, role: str, extra: str = "") -> Path:
    """Autonomous-mode rules + the role's dev-team agent guide, written to a file."""
    parts = [(C.PROMPTS / "autonomous.md").read_text(encoding="utf-8")]
    body = C.agent_body(role)
    if body:
        parts.append(f"# Your role guide (from dev-team-agents: {C.ROLE_AGENT.get(role)})\n\n"
                     f"Paths in this guide such as `skills/...`, `templates/...` are inside "
                     f"`{C.DEV_TEAM.as_posix()}/`. Read them from there when the guide tells you to.\n\n{body}")
    # Rules that win over the role guide go last.
    parts.append((C.PROMPTS / "overrides.md").read_text(encoding="utf-8"))
    if extra:
        parts.append(extra)
    cfg.logs.mkdir(parents=True, exist_ok=True)
    p = cfg.logs / f"system-{role}.md"
    p.write_text("\n\n---\n\n".join(parts), encoding="utf-8")
    return p


class Session:
    """One Claude Code run. Use start()+poll() for parallel workers, or run() to block."""

    def __init__(self, cfg: C.RunConfig, events: EventLog, *, role: str, cwd: Path, prompt: str,
                 label: str, task_id: str | None = None, schema: dict | None = None,
                 resume_session: str | None = None, attempt: int = 1):
        self.cfg, self.events, self.role, self.cwd = cfg, events, role, cwd
        self.prompt, self.label, self.task_id, self.schema = prompt, label, task_id, schema
        self.attempt = attempt
        self.resume = resume_session
        self.session_id = resume_session or str(uuid.uuid4())
        self.proc: subprocess.Popen | None = None
        self.t0 = 0.0
        stamp = time.strftime("%H%M%S")
        self.out_path = cfg.logs / f"{label}-{stamp}.json"
        self.err_path = cfg.logs / f"{label}-{stamp}.err"
        self.killed_reason: str | None = None
        self._result: dict | None = None

    # ---- command line ------------------------------------------------------
    def argv(self) -> list[str]:
        cfg = self.cfg
        prompt_file = cfg.logs / f"{self.label}-prompt.md"
        prompt_file.write_text(self.prompt, encoding="utf-8")
        short = (f"Your full instructions are in this file: {prompt_file.as_posix()} "
                 f"— read it now and carry them out completely.")
        a = claude_cmd() + ["-p", short, "--output-format", "json",
                            "--permission-mode", cfg.permission_mode,
                            "--permission-prompts", "none",
                            "--add-dir", str(C.DEV_TEAM), "--add-dir", str(cfg.logs),
                            "--append-system-prompt-file", str(system_prompt_file(cfg, self.role))]
        model = cfg.model or C.agent_model(self.role)
        if model:
            a += ["--model", model]
        if self.resume:
            a += ["--resume", self.resume]
        else:
            a += ["--session-id", self.session_id]
        if self.schema:
            a += ["--json-schema", json.dumps(self.schema)]
        if cfg.max_budget_usd:
            a += ["--max-budget-usd", str(cfg.max_budget_usd)]
        return a

    # ---- lifecycle ---------------------------------------------------------
    def start(self) -> "Session":
        self.cfg.logs.mkdir(parents=True, exist_ok=True)
        kw: dict = {}
        if IS_WINDOWS:
            kw["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP  # type: ignore[attr-defined]
        else:
            kw["start_new_session"] = True
        env = {**os.environ, "TOWN_ROLE": self.role, "TOWN_TASK": self.task_id or "",
               "TOWN_RUN": self.cfg.run_id}
        self._out = open(self.out_path, "w", encoding="utf-8")
        self._err = open(self.err_path, "w", encoding="utf-8")
        self.t0 = time.time()
        self.proc = subprocess.Popen(self.argv(), cwd=str(self.cwd), stdin=subprocess.DEVNULL,
                                     stdout=self._out, stderr=self._err, env=env, **kw)
        self.events.emit("agent_start", label=self.label, role=self.role, task=self.task_id,
                         session_id=self.session_id, attempt=self.attempt,
                         resumed=bool(self.resume), pid=self.proc.pid)
        return self

    @property
    def pid(self) -> int | None:
        return self.proc.pid if self.proc else None

    def running(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def elapsed(self) -> float:
        return time.time() - self.t0 if self.t0 else 0.0

    def kill(self, reason: str) -> None:
        self.killed_reason = reason
        if not self.running():
            return
        try:
            if IS_WINDOWS:
                subprocess.run(["taskkill", "/PID", str(self.proc.pid), "/T", "/F"],
                               capture_output=True)
            else:
                os.killpg(self.proc.pid, signal.SIGTERM)
                try:
                    self.proc.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    os.killpg(self.proc.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError, OSError):
            pass

    def finish(self) -> dict:
        """Call once the process has exited. Parses output and logs agent_end."""
        if self._result is not None:
            return self._result
        if self.proc:
            self.proc.wait()
        for f in (getattr(self, "_out", None), getattr(self, "_err", None)):
            if f:
                f.close()
        rc = self.proc.returncode if self.proc else -1
        data: dict = {}
        try:
            raw = self.out_path.read_text(encoding="utf-8").strip()
            if raw:
                data = json.loads(raw.splitlines()[-1] if not raw.startswith("{") else raw)
        except (json.JSONDecodeError, OSError):
            data = {}
        ok = (rc == 0 and bool(data) and not data.get("is_error")
              and self.killed_reason is None)
        res = {
            "ok": ok, "rc": rc, "killed": self.killed_reason,
            "session_id": data.get("session_id", self.session_id),
            "result": data.get("result", ""),
            "structured": data.get("structured_output"),
            "cost_usd": data.get("total_cost_usd"),          # cumulative for the session
            "model_usage": data.get("modelUsage") or {},     # cumulative for the session
            "num_turns": data.get("num_turns"),
            "duration_s": round(time.time() - self.t0, 1),
            "error_tail": "" if ok else _tail_file(self.err_path) or str(data.get("result", ""))[-800:],
        }
        self.events.emit("agent_end", label=self.label, role=self.role, task=self.task_id,
                         session_id=res["session_id"], attempt=self.attempt, ok=ok, rc=rc,
                         killed=self.killed_reason, duration_s=res["duration_s"],
                         cost_usd=res["cost_usd"], model_usage=res["model_usage"],
                         num_turns=res["num_turns"])
        self._result = res
        return res

    def run(self, timeout_s: int | None = None) -> dict:
        """Start and wait (used for planner, architect, merge helper, QA)."""
        self.start()
        limit = timeout_s or self.cfg.task_timeout_min * 60
        while self.running():
            if self.elapsed() > limit:
                self.kill("timeout")
                break
            time.sleep(1)
        return self.finish()


def _tail_file(p: Path, n: int = 30) -> str:
    try:
        return "\n".join(p.read_text(encoding="utf-8", errors="replace").splitlines()[-n:])
    except OSError:
        return ""


def run_with_retry(make_session, attempts: int = 2) -> dict:
    """Blocking agent run that is retried (resumed) once if the session dies."""
    res: dict = {}
    sid = None
    for i in range(attempts):
        s = make_session(sid, i + 1)
        res = s.run()
        if res["ok"]:
            return res
        sid = res.get("session_id")
    return res


if __name__ == "__main__":  # quick manual check: python -m town.claude
    print(" ".join(claude_cmd()), file=sys.stderr)
