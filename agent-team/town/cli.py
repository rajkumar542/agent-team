"""Command line: `python -m town <command>` (or the `town` / `town.cmd` launchers)."""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

from . import board as B
from . import config as C
from .events import EventLog


def _print_gate(run_id: str, gate: dict) -> None:
    name = gate.get("gate")
    print("\n" + "=" * 70)
    print(f"  WAITING FOR YOU — approval point: {name.upper()}")
    print("=" * 70)
    if name == "plan":
        print(gate.get("summary", ""))
        print("\nTasks proposed:")
        for t in gate.get("tasks", []):
            print("  " + t)
        print(f"\nRead the requirements: {gate.get('read')}")
    elif name == "design":
        print(gate.get("board", ""))
        print("\nRead the design:")
        for p in gate.get("read", []):
            print("  " + p)
    elif name == "blocked":
        print("These tasks could not be finished automatically:")
        for t in gate.get("blocked", []):
            print(f"  {t['id']} {t['title']}")
            for n in t.get("notes", []):
                print(f"      {n}")
            if t.get("worktree"):
                print(f"      code: {t['worktree']}")
        print(f"\nRetry them:  town approve {run_id} --retry [--note \"hint for the agent\"]")
        print(f"Skip them:   town approve {run_id} --skip")
        return
    elif name == "release":
        v = gate.get("verify", {})
        print(f"Tests: {v.get('tests_passed')}/{v.get('tests_total')}   "
              f"checks ok: {v.get('checks_ok')}   open issues: {v.get('issues_total')}")
        print(v.get("summary") or "")
        print(f"\nDeploy target: {gate.get('deploy_target')}")
    print(f"\nApprove:  town approve {run_id}")
    print(f"Reject:   town approve {run_id} --reject \"what to change\"")


def _drive(cfg: C.RunConfig, payload=None) -> None:
    from .graph import drive
    try:
        out = drive(cfg, payload)
    except KeyboardInterrupt:
        print(f"\nStopped. Continue later with: town resume {cfg.run_id}")
        sys.exit(130)
    if out["gate"]:
        _print_gate(cfg.run_id, out["gate"])
    else:
        print(f"\nRun '{cfg.run_id}' finished. Report: {cfg.dir / 'report.md'}")
        print((cfg.dir / "report.md").read_text(encoding="utf-8") if (cfg.dir / "report.md").exists() else "")


def cmd_new(a) -> None:
    run_id = re.sub(r"[^A-Za-z0-9_.-]", "-", a.name)
    if (C.RUNS / run_id).exists():
        sys.exit(f"A run called '{run_id}' already exists. Pick another name, or `town resume {run_id}`.")
    brief = Path(a.brief).resolve()
    if not brief.exists():
        sys.exit(f"Brief not found: {brief}")
    cfg = C.RunConfig(run_id=run_id, brief=str(brief), mode=a.mode, max_workers=a.workers,
                      auto=a.auto, chaos=a.chaos, model=a.model, deploy=a.deploy,
                      chaos_window=tuple(float(x) for x in a.chaos_window.split(",")),
                      task_timeout_min=a.timeout, max_budget_usd=a.budget,
                      permission_mode=a.permission_mode,
                      notes={"keep_running": a.keep_running, "github": a.github})
    cfg.save()
    print(f"Run '{run_id}' — mode {cfg.mode}, {cfg.workers()} worker(s), folder {cfg.dir}")
    _drive(cfg)


def cmd_approve(a) -> None:
    from langgraph.types import Command
    cfg = C.RunConfig.load(a.run)
    if a.retry or a.skip:
        ans = {"approved": True, "action": "retry" if a.retry else "skip", "feedback": a.note or ""}
    elif a.reject is not None:
        ans = {"approved": False, "feedback": a.reject, "role": a.role}
    else:
        ans = {"approved": True, "feedback": a.note or ""}
    _drive(cfg, Command(resume=ans))


def cmd_fix(a) -> None:
    from .graph import reopen_run
    cfg = C.RunConfig.load(a.run)
    if a.ci:
        cfg.deploy = "github"
        cfg.save()
    tid = reopen_run(cfg, a.feedback.strip(), a.role)
    print(f"Added fix task {tid} for the {a.role} agent. The team now builds, tests and reviews it, "
          f"then stops at RELEASE again.")
    _drive(cfg)


def cmd_resume(a) -> None:
    _drive(C.RunConfig.load(a.run))


def cmd_status(a) -> None:
    cfg = C.RunConfig.load(a.run)
    board = B.Board(cfg.repo)
    print(f"Run {cfg.run_id} ({cfg.mode}, {cfg.workers()} workers)\n")
    print(board.table() if board.tasks else "(no tasks yet)")
    print("\n" + json.dumps(board.summary()))
    evs = EventLog(cfg.dir / "events.jsonl").read()
    if evs:
        last = evs[-1]
        print(f"\nLast event: {time.strftime('%H:%M:%S', time.localtime(last['ts']))} "
              f"{last['type']} {last.get('task') or last.get('phase') or last.get('gate') or ''}")


def cmd_report(a) -> None:
    from .report import write_report
    cfg = C.RunConfig.load(a.run)
    print(write_report(cfg).read_text(encoding="utf-8"))


def cmd_compare(a) -> None:
    from .report import compare
    print(compare(a.runs))
    print(f"\nSaved: {C.RUNS / 'comparison.md'} and comparison.csv")


def cmd_log(a) -> None:
    cfg = C.RunConfig.load(a.run)
    EventLog(cfg.dir / "events.jsonl").emit("intervention", kind="manual", text=a.text)
    print("Logged as a human intervention.")


def cmd_list(a) -> None:
    dirs = sorted(d for d in C.RUNS.iterdir() if (d / "run.json").exists()) if C.RUNS.exists() else []
    if not dirs:
        return print("No runs yet.")
    for d in dirs:
        if (d / "run.json").exists():
            cfg = C.RunConfig.load(d.name)
            done = (d / "report.md").exists()
            print(f"{d.name:30} {cfg.mode:10} {'finished' if done else 'in progress'}")


def cmd_experiment(a) -> None:
    """Run the same brief in all three modes (auto-approved) and compare them."""
    ids = []
    for mode in a.modes.split(","):
        rid = f"{a.name}-{mode}"
        ids.append(rid)
        if (C.RUNS / rid / "report.md").exists():
            print(f"{rid} already finished, skipping.")
            continue
        if (C.RUNS / rid).exists():
            _drive(C.RunConfig.load(rid))
            continue
        cfg = C.RunConfig(run_id=rid, brief=str(Path(a.brief).resolve()), mode=mode,
                          max_workers=a.workers, auto=True, chaos=a.chaos if mode != "single" else 0,
                          chaos_window=tuple(float(x) for x in a.chaos_window.split(",")),
                          model=a.model, deploy=a.deploy, task_timeout_min=a.timeout,
                          max_budget_usd=a.budget, notes={"keep_running": False})
        cfg.save()
        print(f"\n######## {rid} ########")
        _drive(cfg)
    from .report import compare
    print("\n" + compare(ids))


def cmd_doctor(a) -> None:
    ok = True

    def check(name, good, hint=""):
        nonlocal ok
        print(f"  [{'ok' if good else '!!'}] {name}" + ("" if good else f"  -> {hint}"))
        ok = ok and good

    print("Checking what the agent team needs:\n")
    check(f"Python {sys.version.split()[0]}", sys.version_info >= (3, 10), "install Python 3.10+")
    try:
        import langgraph  # noqa: F401
        import langgraph.checkpoint.sqlite  # noqa: F401
        check("LangGraph", True)
    except ImportError:
        check("LangGraph", False, "pip install -r requirements.txt")
    check("Git", bool(shutil.which("git")), "install Git for Windows")
    claude = shutil.which("claude") or shutil.which("claude.exe") or shutil.which("claude.cmd")
    check("Claude Code", bool(claude), "install Claude Code")
    if claude:
        p = subprocess.run([claude, "auth", "status"], capture_output=True, text=True)
        check("Claude Code signed in", '"loggedIn": true' in p.stdout, "run `claude` once and sign in")
    check("Dev-team agents", (C.DEV_TEAM / "agents").exists(), f"copy them into {C.DEV_TEAM}")
    for tool, why in (("docker", "local deployment (Docker Desktop)"), ("go", "Go backends"),
                      ("node", "React frontends"), ("npm", "React frontends"),
                      ("gh", "GitHub deployment (optional)")):
        check(f"{tool} — {why}", bool(shutil.which(tool)), f"install {tool} if your products need it")
    print("\nAll good." if ok else "\nFix the items marked !! (optional ones can wait).")


def main(argv=None) -> None:
    for stream in (sys.stdout, sys.stderr):   # never crash on a Windows console code page
        try:
            stream.reconfigure(errors="replace")
        except (AttributeError, ValueError):
            pass
    p = argparse.ArgumentParser(prog="town", description="Multi-agent AI team for end-to-end software delivery")
    sub = p.add_subparsers(dest="cmd", required=True)

    def common(sp):
        sp.add_argument("--workers", type=int, default=4, help="max agents working at once (parallel mode)")
        sp.add_argument("--model", default=None, help="force one model for all agents, e.g. sonnet")
        sp.add_argument("--deploy", default="auto", choices=["auto", "docker", "github", "none"])
        sp.add_argument("--timeout", type=int, default=45, help="minutes before a worker counts as stuck")
        sp.add_argument("--budget", type=float, default=None, help="max USD per agent session")
        sp.add_argument("--chaos", type=float, default=0.0, help="chance 0-1 to kill a worker on purpose")
        sp.add_argument("--chaos-window", default="30,120",
                        help="kill happens between these many seconds after a worker starts")

    sp = sub.add_parser("new", help="start a new run from a product brief")
    sp.add_argument("name")
    sp.add_argument("--brief", required=True)
    sp.add_argument("--mode", default="parallel", choices=["parallel", "sequential", "single"])
    sp.add_argument("--auto", action="store_true", help="skip the three human approval points")
    sp.add_argument("--keep-running", action="store_true", help="leave the Docker deployment running")
    sp.add_argument("--github", default=None, help="owner/repo to create and deploy through GitHub Actions")
    sp.add_argument("--permission-mode", default="bypassPermissions")
    common(sp)
    sp.set_defaults(fn=cmd_new)

    sp = sub.add_parser("approve", help="answer a waiting approval point")
    sp.add_argument("run")
    sp.add_argument("--reject", default=None, metavar="FEEDBACK")
    sp.add_argument("--retry", action="store_true")
    sp.add_argument("--skip", action="store_true")
    sp.add_argument("--note", default=None)
    sp.add_argument("--role", default=None,
                    help="with --reject at RELEASE: which agent fixes it (frontend, backend, ...)")
    sp.set_defaults(fn=cmd_approve)

    sp = sub.add_parser("fix", help="send a finished run back to the team with your feedback")
    sp.add_argument("run")
    sp.add_argument("feedback", help="what is wrong / what to change")
    sp.add_argument("--role", default="frontend", help="which agent fixes it (frontend, backend, ...)")
    sp.add_argument("--ci", action="store_true",
                    help="release through GitHub and wait for GitHub Actions (CI) to pass")
    sp.set_defaults(fn=cmd_fix)

    for name, fn, h in (("resume", cmd_resume, "continue a stopped run"),
                        ("status", cmd_status, "show the task board"),
                        ("report", cmd_report, "write and show the metrics report")):
        sp = sub.add_parser(name, help=h)
        sp.add_argument("run")
        sp.set_defaults(fn=fn)

    sp = sub.add_parser("compare", help="side-by-side metrics for several runs")
    sp.add_argument("runs", nargs="+")
    sp.set_defaults(fn=cmd_compare)

    sp = sub.add_parser("log", help="record a manual fix you made (counts as a human intervention)")
    sp.add_argument("run")
    sp.add_argument("text")
    sp.set_defaults(fn=cmd_log)

    sp = sub.add_parser("experiment", help="run one brief in several modes and compare")
    sp.add_argument("name")
    sp.add_argument("--brief", required=True)
    sp.add_argument("--modes", default="single,sequential,parallel")
    common(sp)
    sp.set_defaults(fn=cmd_experiment)

    sub.add_parser("list", help="list runs").set_defaults(fn=cmd_list)
    sub.add_parser("doctor", help="check prerequisites").set_defaults(fn=cmd_doctor)

    a = p.parse_args(argv)
    a.fn(a)
