"""The orchestrator: a LangGraph state machine.

  setup -> plan -> [gate: plan] -> design -> [gate: design] -> build (loops) -> verify
        -> (bugs? back to build) -> [gate: release] -> release -> report

Single-agent baseline replaces plan/design/build with one `solo` node.

LangGraph saves the state after every node in checkpoints.sqlite, so a run can stop at a
human gate (`interrupt`) or crash, and later continue exactly where it was.
"""
from __future__ import annotations

import json
import shutil
import sqlite3
import time
import urllib.request
from pathlib import Path
from typing import TypedDict

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from . import board as B
from . import config as C
from . import gitops as G
from . import schemas as S
from .claude import Session, run_with_retry
from .events import EventLog
from .workshop import Workshop, load_project


RESUME_GENERIC = ("You were interrupted before you finished. Check `git status` and "
                  "`git log --oneline -10`, then continue the same job until it is complete, "
                  "commit, and reply with the same JSON as requested before.")


class State(TypedDict, total=False):
    round: int                 # 0 = first build, 1.. = bug-fix rounds after testing
    plan_feedback: str
    design_feedback: str
    solo_feedback: str
    verify: dict
    deploy: dict
    stop_reason: str


def build_graph(cfg: C.RunConfig, events: EventLog, checkpointer):
    repo = cfg.repo

    # ------------------------------------------------------------------ helpers
    def gate(name: str, info: dict) -> dict:
        """A human approval point. Auto mode approves instantly (and logs it)."""
        if cfg.auto:
            events.emit("gate_decision", gate=name, approved=True, auto=True, waited_s=0)
            return {"approved": True}
        evs = events.read()
        opened = [e for e in evs if e["type"] == "gate_open" and e["gate"] == name]
        decided = [e for e in evs if e["type"] == "gate_decision" and e["gate"] == name]
        if not opened or (decided and decided[-1]["ts"] > opened[-1]["ts"]):
            events.emit("gate_open", gate=name)
            opened_ts = time.time()
        else:
            opened_ts = opened[-1]["ts"]
        answer = interrupt({"gate": name, **info})
        answer = answer if isinstance(answer, dict) else {"approved": bool(answer)}
        events.emit("gate_decision", gate=name, approved=answer.get("approved", False),
                    feedback=answer.get("feedback", ""), auto=False,
                    waited_s=round(time.time() - opened_ts, 1))
        if not answer.get("approved", False):
            events.emit("intervention", kind="gate_rejected", gate=name,
                        text=answer.get("feedback", ""))
        return answer

    def agent(role: str, prompt: str, label: str, schema: dict, timeout_min: int | None = None):
        def make(sid, n):
            return Session(cfg, events, role=role, cwd=repo,
                           prompt=prompt if not sid else RESUME_GENERIC,
                           label=f"{label}-{n}", schema=schema, resume_session=sid, attempt=n)
        res = run_with_retry(make, attempts=2) if not timeout_min else _long(make, timeout_min)
        if not res["ok"]:
            events.emit("phase_error", phase=label, error=res.get("error_tail", "")[-800:])
            raise RuntimeError(f"The {label} agent failed twice. See {cfg.logs}. "
                               f"Fix the cause, then run: town resume {cfg.run_id}")
        return res

    def _long(make, timeout_min):
        res, sid = {}, None
        for n in (1, 2):
            s = make(sid, n)
            res = s.run(timeout_s=timeout_min * 60)
            if res["ok"]:
                return res
            sid = res.get("session_id")
        return res

    def phase(name):
        events.emit("phase_start", phase=name)

    def phase_end(name, **kw):
        events.emit("phase_end", phase=name, **kw)

    # ------------------------------------------------------------------ nodes
    def setup(state: State) -> State:
        if (repo / ".git").exists():
            return {}
        phase("setup")
        G.init_repo(repo)
        (repo / "docs").mkdir(parents=True, exist_ok=True)
        shutil.copyfile(cfg.brief, repo / "docs" / "brief.md")
        tpl = C.TEMPLATES / "product-CLAUDE.md"
        if tpl.exists():
            shutil.copyfile(tpl, repo / "CLAUDE.md")
        (repo / ".board").mkdir(exist_ok=True)
        (repo / ".board" / "tasks.jsonl").write_text("", encoding="utf-8")
        G.commit_all(repo, "start: product brief")
        phase_end("setup")
        return {"round": 0}

    def plan(state: State) -> State:
        phase("plan")
        fb = state.get("plan_feedback") or ""
        prompt = S.render("planner", feedback=f"\n**Human feedback on the last plan:** {fb}\n" if fb else "")
        res = agent("planner", prompt, "planner", S.PLAN)
        out = res["structured"] or {}
        (repo / ".board" / "draft-tasks.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
        G.commit_all(repo, "plan: draft task list")
        phase_end("plan", tasks=len(out.get("tasks", [])))
        return {"plan_feedback": ""}

    def gate_plan(state: State):
        draft = json.loads(S.read_text(repo / ".board" / "draft-tasks.json", "{}"))
        ans = gate("plan", {"summary": draft.get("summary", ""),
                            "tasks": [f"{t['id']} [{t['role']}] {t['title']}" for t in draft.get("tasks", [])],
                            "read": str(repo / "docs" / "requirements.md")})
        if ans.get("approved"):
            return Command(goto="design")
        return Command(goto="plan", update={"plan_feedback": ans.get("feedback", "")})

    def design(state: State) -> State:
        phase("design")
        fb = state.get("design_feedback") or ""
        prompt = S.render("architect", feedback=f"\n**Human feedback on the last design:** {fb}\n" if fb else "")
        res = agent("architect", prompt, "architect", S.DESIGN)
        out = res["structured"] or {}
        G.commit_all(repo, "design: architecture, contract, skeleton")
        board = B.Board(repo)
        board.tasks = {}
        for t in out.get("tasks", []):
            board.add({**t, "kind": "feature", "round": 0})
            events.emit("task_created", task=t["id"], role=t["role"], round=0,
                        depends_on=t.get("depends_on", []))
        board.save()
        G.commit_paths(repo, "board: tasks from architect", ".board")
        phase_end("design", tasks=len(board.tasks))
        return {"design_feedback": ""}

    def gate_design(state: State):
        board = B.Board(repo)
        ans = gate("design", {"board": board.table(),
                              "read": [str(repo / "docs" / f) for f in
                                       ("architecture.md", "api-contract.md", "database.md")]})
        if ans.get("approved"):
            events.emit("phase_start", phase="build", round=state.get("round", 0))
            return Command(goto="build")
        return Command(goto="design", update={"design_feedback": ans.get("feedback", "")})

    def build(state: State):
        ws = Workshop(cfg, events)
        ws.run(stop_on_change=True)
        if not ws.finished():
            return Command(goto="build")
        blocked = ws.board.by_status(B.BLOCKED)
        events.emit("phase_end", phase="build", round=state.get("round", 0),
                    board=ws.board.summary())
        if blocked and not cfg.auto:
            return Command(goto="gate_blocked")
        return Command(goto="verify")

    def gate_blocked(state: State):
        ws = Workshop(cfg, events)
        blocked = ws.board.by_status(B.BLOCKED)
        if not blocked:
            return Command(goto="verify")
        ans = gate("blocked", {"blocked": [{"id": t["id"], "title": t["title"],
                                            "notes": t["notes"][-3:], "worktree": t.get("worktree")}
                                           for t in blocked],
                               "how": "approve with action 'retry' (after fixing/adding a note) or 'skip'"})
        events.emit("intervention", kind="escalation", tasks=[t["id"] for t in blocked],
                    action=ans.get("action", "skip"))
        if ans.get("action") == "retry":
            ws.retry_blocked(ans.get("feedback", ""))
            return Command(goto="build")
        return Command(goto="verify")

    def solo(state: State) -> State:
        phase("solo")
        fb = state.get("solo_feedback")
        prompt = S.render("solo")
        if fb:
            prompt = ("The tester found these problems in your product. Fix them all, run the "
                      "checks, commit, and answer with the same JSON.\n\n" + fb)
        agent("solo", prompt, f"solo-r{state.get('round', 0)}", S.WORK,
              timeout_min=cfg.task_timeout_min * 4)
        G.commit_all(repo, "solo: leftover changes")
        phase_end("solo", round=state.get("round", 0))
        return {"solo_feedback": ""}

    def verify(state: State):
        phase("verify")
        rnd = state.get("round", 0)
        ws = Workshop(cfg, events)
        det_ok, det_cmd, det_out = ws.checks(repo, which=("setup", "build", "test"))
        res = agent("qa", S.render("qa"), f"qa-r{rnd}", S.QA)
        qa = res["structured"] or {}
        issues = qa.get("issues", [])
        serious = [i for i in issues if i.get("severity") in ("critical", "high")]
        if not det_ok:
            serious.append({"title": f"Project checks fail: {det_cmd}",
                            "role": "test-backend" if "go " in det_cmd else "test-frontend",
                            "severity": "critical", "details": G.tail(det_out, 40)})
        verdict = {"checks_ok": det_ok, "failed_command": det_cmd, **{k: qa.get(k) for k in (
            "tests_total", "tests_passed", "build_ok", "app_started", "criteria_total",
            "criteria_passed", "summary")}, "issues_total": len(issues), "serious": len(serious)}
        events.emit("verify_result", round=rnd, **verdict)
        G.commit_all(repo, f"verify: round {rnd}")
        phase_end("verify", round=rnd)
        back = route_issues(serious, rnd, "bug", {"verify": verdict})
        return back or Command(goto="review", update={"verify": verdict})

    def route_issues(serious: list, rnd: int, kind: str, update: dict):
        """Turn serious findings into fix work (new tasks, or feedback for the solo agent)."""
        if not serious or rnd >= cfg.max_fix_rounds:
            return None
        if cfg.mode == "single":
            fb = "\n".join(f"- [{i['severity']}] {i['title']}: {i['details']}" for i in serious)
            return Command(goto="solo", update={**update, "round": rnd + 1, "solo_feedback": fb})
        board = B.Board(repo)
        prefix = {"bug": "B", "review": "R"}.get(kind, "X")
        for i in serious:
            tid = board.next_id(prefix)
            files = ", ".join(i.get("files") or [])
            board.add({"id": tid, "title": i["title"][:120], "role": i["role"],
                       "description": i["details"] + (f"\nFiles: {files}" if files else ""),
                       "acceptance": ["The problem described is fixed", "All project checks pass"],
                       "paths": i.get("files") or [], "depends_on": [], "kind": kind,
                       "round": rnd + 1})
            events.emit("task_created", task=tid, role=i["role"], round=rnd + 1, kind=kind)
        board.save()
        G.commit_paths(repo, f"board: {kind} fixes (round {rnd + 1})", ".board")
        events.emit("phase_start", phase="build", round=rnd + 1)
        return Command(goto="build", update={**update, "round": rnd + 1})

    def review(state: State):
        """Code-quality and security review (code-reviewer + security-specialist, in parallel)."""
        phase("review")
        rnd = state.get("round", 0)
        jobs = [("review", "CODE QUALITY", "Focus: correctness, design, SOLID, duplication, race "
                 "conditions, error handling, test quality, and that the code follows the API "
                 "contract. Route frontend files to the frontend-reviewer checklist and backend "
                 "files to the backend-reviewer checklist, as your role guide describes."),
                ("security", "SECURITY", "Focus: OWASP Top 10 and OWASP API Top 10, "
                 "authentication and session handling, authorization (one user must never reach "
                 "another user's data), input validation, secrets in code or history, Docker and "
                 "CI/CD hardening.")]
        sessions = [Session(cfg, events, role=role, cwd=repo,
                            prompt=S.render("review", kind=kind, focus=focus),
                            label=f"{role}-r{rnd}", schema=S.REVIEW).start()
                    for role, kind, focus in jobs]
        while any(s.running() for s in sessions):
            for s in sessions:
                if s.running() and s.elapsed() > cfg.task_timeout_min * 60:
                    s.kill("timeout")
            time.sleep(2)
        findings = []
        for s in sessions:
            res = s.finish()
            for f in (res.get("structured") or {}).get("findings", []):
                findings.append({**f, "reviewer": s.role})
        G.git(repo, "checkout", "--", ".", check=False)   # reviewers are read-only
        serious = [f for f in findings if f.get("severity") in ("critical", "high")]
        events.emit("review_result", round=rnd, findings=len(findings), serious=len(serious),
                    by_severity={s: len([f for f in findings if f.get("severity") == s])
                                 for s in ("critical", "high", "medium", "low")})
        (cfg.dir / f"review-r{rnd}.json").write_text(json.dumps(findings, indent=2), encoding="utf-8")
        phase_end("review", round=rnd)
        back = route_issues(serious, rnd, "review", {})
        return back or Command(goto="gate_release")

    def gate_release(state: State):
        v = state.get("verify", {})
        ans = gate("release", {"verify": v, "deploy_target": _deploy_target()})
        if ans.get("approved"):
            return Command(goto="release")
        fb = (ans.get("feedback") or "").strip()
        if fb:
            # Human found a problem: it becomes a fix task, then build -> test -> review -> release again.
            rnd = state.get("round", 0)
            add_human_task(cfg, events, fb, ans.get("role") or "frontend", rnd + 1, when="before release")
            return Command(goto="build", update={"round": rnd + 1})
        events.emit("run_end", outcome="release_rejected")
        return Command(goto="report", update={"stop_reason": "release rejected by human"})

    def _deploy_target() -> str:
        if cfg.deploy != "auto":
            return cfg.deploy
        if cfg.notes.get("github") or G.git(repo, "remote", "get-url", "origin", check=False).returncode == 0:
            return "github"
        if shutil.which("docker"):
            return "docker"
        return "none"

    def release(state: State):
        phase("release")
        target = _deploy_target()
        project = load_project(repo)
        result = {"target": target, "ok": False, "detail": ""}
        if target == "none":
            result.update(ok=True, detail="deployment skipped (no target)")
        elif target == "docker":
            rc, outp = G.run_shell(project.get("run") or "docker compose up -d --build", repo, timeout=1800)
            if rc == 0:
                ok = _wait_healthy(project.get("healthcheck"))
                result.update(ok=ok, detail="health check passed" if ok else "health check failed")
            else:
                result.update(detail=G.tail(outp, 30))
            if not cfg.notes.get("keep_running"):
                G.run_shell("docker compose down", repo, timeout=600)
        elif target == "github":
            _ensure_github_repo()
            p = G.git(repo, "push", "-u", "origin", "main", check=False)
            if p.returncode != 0:
                result.update(detail=p.stderr[-800:])
            else:
                result.update(**_wait_github_pipeline())
                if result["ok"]:
                    result.update(**_check_render())
        events.emit("deploy_result", **result)
        phase_end("release", ok=result["ok"])
        rnd = state.get("round", 0)
        if not result["ok"] and rnd < cfg.max_fix_rounds and cfg.mode != "single":
            board = B.Board(repo)
            tid = board.next_id("D")
            board.add({"id": tid, "title": f"Fix deployment ({target})", "role": "devops",
                       "description": f"Deployment to {target} failed:\n{result['detail']}",
                       "acceptance": ["Deployment succeeds and the health check passes"],
                       "kind": "deploy", "round": rnd + 1})
            board.save()
            G.commit_paths(repo, "board: deployment fix", ".board")
            events.emit("task_created", task=tid, role="devops", round=rnd + 1, kind="deploy")
            return Command(goto="build", update={"round": rnd + 1, "deploy": result})
        return Command(goto="report", update={"deploy": result})

    def _ensure_github_repo() -> None:
        """Create the product's private GitHub repo (if asked) and connect it as `origin`."""
        name = cfg.notes.get("github")
        has_origin = G.git(repo, "remote", "get-url", "origin", check=False).returncode == 0
        if name and not has_origin and shutil.which("gh"):
            rc, outp = G.run_shell(f"gh repo create {name} --private --source . --remote origin", repo)
            events.emit("github_repo", repo=name, ok=rc == 0, detail=G.tail(outp, 5))

    def _deploy_env() -> dict:
        vals = {}
        p = C.TEAM_ROOT / "deploy.env"
        if p.exists():
            for line in p.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    vals[k.strip()] = v.strip().strip('"')
        return vals

    def _check_render() -> dict:
        """After CI passes, Render deploys by itself (autoDeployTrigger: checksPass).
        Confirm the live app answers /health, if we know its address."""
        url = cfg.notes.get("production_url") or _deploy_env().get("PRODUCTION_URL")
        if not url:
            return {"ok": True, "detail": "CI passed. First time? Connect the repo to Render once "
                    "(New -> Blueprint), then set PRODUCTION_URL in deploy.env. See docs/production-setup.md"}
        health = url.rstrip("/") + "/health"
        ok = _wait_healthy(health, timeout=900)   # Render builds + wakes the free instance
        return {"ok": ok, "detail": f"{health} {'answered OK' if ok else 'did not answer within 15 min'}",
                "url": url}

    def _wait_healthy(url: str | None, timeout: int = 180) -> bool:
        if not url:
            return True
        end = time.time() + timeout
        while time.time() < end:
            try:
                with urllib.request.urlopen(url, timeout=5) as r:
                    if 200 <= r.status < 300:
                        return True
            except Exception:
                pass
            time.sleep(3)
        return False

    def _wait_github_pipeline(timeout: int = 1800) -> dict:
        if not shutil.which("gh"):
            return {"ok": True, "detail": "pushed to GitHub (install `gh` to also wait for the pipeline result)"}
        time.sleep(10)
        end = time.time() + timeout
        while time.time() < end:
            rc, outp = G.run_shell("gh run list --branch main --limit 1 --json status,conclusion,url", repo)
            try:
                runs = json.loads(outp)
            except json.JSONDecodeError:
                runs = []
            if runs and runs[0].get("status") == "completed":
                ok = runs[0].get("conclusion") == "success"
                return {"ok": ok, "detail": f"GitHub Actions: {runs[0].get('conclusion')} {runs[0].get('url')}"}
            time.sleep(20)
        return {"ok": False, "detail": "timed out waiting for GitHub Actions"}

    def report(state: State) -> State:
        from .report import write_report
        events.emit("run_end", outcome=state.get("stop_reason") or "completed",
                    deployed=(state.get("deploy") or {}).get("ok", False))
        write_report(cfg)
        return {}

    def reopen(state: State) -> State:
        """Entry point for `town fix`: never runs itself, reopen_run() writes state as this node."""
        return {}

    # ------------------------------------------------------------------ wiring
    g = StateGraph(State)
    for name, fn in [("setup", setup), ("plan", plan), ("gate_plan", gate_plan), ("design", design),
                     ("gate_design", gate_design), ("build", build), ("gate_blocked", gate_blocked),
                     ("solo", solo), ("verify", verify), ("review", review),
                     ("gate_release", gate_release),
                     ("release", release), ("report", report), ("reopen", reopen)]:
        g.add_node(name, fn)
    g.add_edge(START, "setup")
    g.add_edge("reopen", "solo" if cfg.mode == "single" else "build")
    if cfg.mode == "single":
        g.add_edge("setup", "solo")
        g.add_edge("solo", "verify")
    else:
        g.add_edge("setup", "plan")
        g.add_edge("plan", "gate_plan")
        g.add_edge("design", "gate_design")
    g.add_edge("report", END)
    return g.compile(checkpointer=checkpointer)


def add_human_task(cfg: C.RunConfig, events: EventLog, feedback: str, role: str, rnd: int,
                   when: str) -> str:
    """Turn human feedback into a fix task on the board (used at RELEASE and by `town fix`)."""
    board = B.Board(cfg.repo)
    tid = board.next_id("H")
    board.add({"id": tid, "title": f"Human feedback: {feedback[:80]}", "role": role,
               "description": f"The human supervisor tried the app {when} and "
                              f"found this problem. Fix it completely:\n\n{feedback}",
               "acceptance": ["The problem described by the human is fixed",
                              "A test covers it", "All project checks pass"],
               "depends_on": [], "kind": "human", "round": rnd})
    board.save()
    G.commit_paths(cfg.repo, f"board: fix from human feedback ({tid})", ".board")
    events.emit("task_created", task=tid, role=role, round=rnd, kind="human")
    events.emit("phase_start", phase="build", round=rnd)
    return tid


# ---------------------------------------------------------------------- running
def reopen_run(cfg: C.RunConfig, feedback: str, role: str) -> str:
    """Send a finished run back to the team: add a fix task and point the graph at build.

    The next drive() continues build -> verify -> review -> RELEASE gate, as after a rejection.
    """
    events = EventLog(cfg.dir / "events.jsonl")
    graph = build_graph(cfg, events, open_checkpointer(cfg))
    run_conf = {"configurable": {"thread_id": cfg.run_id}}
    snapshot = graph.get_state(run_conf)
    if not snapshot.values:
        raise SystemExit(f"Run '{cfg.run_id}' has not started yet.")
    if snapshot.next:
        if snapshot.interrupts or "gate_release" in snapshot.next:
            raise SystemExit(f"Run '{cfg.run_id}' is waiting at an approval point. Use: "
                             f"town approve {cfg.run_id} --reject \"...\" --role {role}")
        raise SystemExit(f"Run '{cfg.run_id}' is not finished. Continue it first: town resume {cfg.run_id}")
    rnd = snapshot.values.get("round", 0) + 1
    # A human fix starts a fresh set of test -> fix loops instead of using up the old ones.
    cfg.max_fix_rounds = max(cfg.max_fix_rounds, rnd + C.RunConfig.max_fix_rounds)
    cfg.save()
    events.emit("intervention", kind="fix_request", text=feedback, role=role)
    tid = add_human_task(cfg, events, feedback, role, rnd, when="after the run finished")
    update = {"round": rnd, "stop_reason": ""}
    if cfg.mode == "single":     # the solo agent reads feedback, not the board
        update["solo_feedback"] = feedback
    graph.update_state(run_conf, update, as_node="reopen")
    return tid


def open_checkpointer(cfg: C.RunConfig) -> SqliteSaver:
    cfg.dir.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(cfg.checkpoint_db), check_same_thread=False)
    return SqliteSaver(conn)


def drive(cfg: C.RunConfig, payload=None) -> dict:
    """Run the graph until it finishes or stops at a human gate.

    payload: None = start or continue after a crash; Command(resume=...) = answer a gate.
    Returns {"done": bool, "gate": {...} | None}.
    """
    events = EventLog(cfg.dir / "events.jsonl")
    saver = open_checkpointer(cfg)
    graph = build_graph(cfg, events, saver)
    run_conf = {"configurable": {"thread_id": cfg.run_id}, "recursion_limit": 100000}
    snapshot = graph.get_state(run_conf)
    first = not snapshot.values and not snapshot.next
    if first:
        events.emit("run_start", run=cfg.run_id, mode=cfg.mode, workers=cfg.workers(),
                    auto=cfg.auto, chaos=cfg.chaos, model=cfg.model, brief=cfg.brief)
    elif payload is None:
        events.emit("orchestrator_resume", next=list(snapshot.next))
    result = graph.invoke({} if first else payload, run_conf)
    intr = result.get("__interrupt__") if isinstance(result, dict) else None
    if intr:
        return {"done": False, "gate": intr[0].value}
    return {"done": True, "gate": None}
