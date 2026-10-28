"""Turns events.jsonl into the evaluation metrics from the paper.

Every number is computed from timestamped events, so it can be audited.
"""
from __future__ import annotations

import csv
import json
from pathlib import Path

from . import board as B
from . import config as C
from .events import EventLog


def compute(cfg: C.RunConfig) -> dict:
    evs = EventLog(cfg.dir / "events.jsonl").read()
    by = lambda t: [e for e in evs if e["type"] == t]  # noqa: E731
    if not evs:
        return {"run": cfg.run_id, "error": "no events yet"}

    start = by("run_start")[0]["ts"] if by("run_start") else evs[0]["ts"]
    end = by("run_end")[-1]["ts"] if by("run_end") else evs[-1]["ts"]
    human_wait = sum(e.get("waited_s", 0) or 0 for e in by("gate_decision"))
    dev_time_min = max(0.0, (end - start - human_wait) / 60)

    # Build phase wall-clock vs. total agent working time inside it -> parallelism achieved
    build_wall = 0.0
    open_ts = None
    for e in evs:
        if e["type"] == "phase_start" and e.get("phase") in ("build", "solo"):
            open_ts = open_ts or e["ts"]
        if e["type"] == "phase_end" and e.get("phase") in ("build", "solo") and open_ts:
            build_wall += e["ts"] - open_ts
            open_ts = None
    worker_secs = sum(e.get("duration_s") or 0 for e in by("agent_end")
                      if e.get("role") not in ("planner", "architect", "qa", "review", "security"))

    # Cost & tokens: the JSON receipt is cumulative per session, so keep the last one per session
    last: dict[str, dict] = {}
    for e in by("agent_end"):
        sid = e.get("session_id") or e.get("label")
        last[sid] = e
    cost = sum((e.get("cost_usd") or 0) for e in last.values())
    tokens = {"input": 0, "output": 0, "cache_read": 0, "cache_write": 0}
    for e in last.values():
        for m in (e.get("model_usage") or {}).values():
            tokens["input"] += m.get("inputTokens", 0)
            tokens["output"] += m.get("outputTokens", 0)
            tokens["cache_read"] += m.get("cacheReadInputTokens", 0)
            tokens["cache_write"] += m.get("cacheCreationInputTokens", 0)
    by_role: dict[str, float] = {}
    for e in last.values():
        by_role[e.get("role", "?")] = by_role.get(e.get("role", "?"), 0) + (e.get("cost_usd") or 0)

    created = {e["task"] for e in by("task_created")}
    done = by("task_done")
    first_try = [e for e in done if e.get("first_try")]
    failed_tasks = {e["task"] for e in by("task_failed")}
    recovered = {e["task"] for e in by("task_recovered")}
    try:
        board = B.Board(cfg.repo)
        blocked = [t["id"] for t in board.by_status(B.BLOCKED)]
        n_tasks = len(board.tasks) or len(created)
    except Exception:
        blocked, n_tasks = [], len(created)

    verify = by("verify_result")[-1] if by("verify_result") else {}
    deploy = by("deploy_result")[-1] if by("deploy_result") else {}
    t_total = verify.get("tests_total") or 0
    t_pass = verify.get("tests_passed") or 0

    reviews = by("review_result")
    first_review = reviews[0].get("by_severity", {}) if reviews else {}
    last_review = reviews[-1].get("by_severity", {}) if reviews else {}

    gates = [e for e in by("gate_decision") if not e.get("auto")]
    interventions = by("intervention")
    run_end = by("run_end")[-1] if by("run_end") else {}

    return {
        "run": cfg.run_id, "mode": cfg.mode, "workers": cfg.workers(), "chaos": cfg.chaos,
        "finished": bool(run_end),
        # Effectiveness
        "task_success": 1 if (deploy.get("ok") and verify.get("checks_ok", True)
                              and not verify.get("serious")) else 0,
        "deployed": bool(deploy.get("ok")), "deploy_target": deploy.get("target"),
        "test_pass_rate": round(100 * t_pass / t_total, 1) if t_total else None,
        "tests": f"{t_pass}/{t_total}",
        "criteria": f"{verify.get('criteria_passed')}/{verify.get('criteria_total')}",
        "pass_at_1": round(len(first_try) / n_tasks, 3) if n_tasks and cfg.mode != "single" else None,
        # Efficiency
        "dev_time_min": round(dev_time_min, 2),
        "human_wait_min": round(human_wait / 60, 1),
        "build_wall_min": round(build_wall / 60, 1),
        "worker_time_min": round(worker_secs / 60, 1),
        "parallelism": round(worker_secs / build_wall, 2) if build_wall else None,
        "cost_usd": round(cost, 2), "tokens": tokens,
        "tokens_total": sum(tokens.values()), "cost_by_role": {k: round(v, 2) for k, v in by_role.items()},
        "agent_sessions": len(last),
        # Coordination
        "tasks_total": n_tasks, "tasks_done": len(done), "tasks_blocked": len(blocked),
        "merge_conflicts": len(by("merge_conflict")),
        "conflicts_auto_resolved": len(by("merge_resolved")),
        "merge_test_failures": len(by("merge_test_fail")),
        "failures": len(by("task_failed")), "chaos_kills": len(by("chaos_kill")),
        "tasks_failed": len(failed_tasks), "tasks_recovered": len(recovered),
        "task_recovery_rate": round(100 * len(recovered) / len(failed_tasks), 1) if failed_tasks else None,
        # Human effort
        "human_approvals": len([g for g in gates if g.get("approved")]),
        "human_rejections": len([g for g in gates if not g.get("approved")]),
        "human_interventions": len(interventions),
        "fix_rounds": max([e.get("round", 0) for e in by("verify_result")] or [0]),
        # Quality (AI review; add SonarQube for the paper's static-analysis score)
        "review_first": first_review, "review_final": last_review,
    }


ROWS = [
    ("Effectiveness", "Task success (deployed + tests green)", "task_success"),
    ("Effectiveness", "Test pass rate (%)", "test_pass_rate"),
    ("Effectiveness", "Tests passed / total", "tests"),
    ("Effectiveness", "Acceptance criteria passed", "criteria"),
    ("Effectiveness", "Pass@1 (tasks right first time)", "pass_at_1"),
    ("Efficiency", "Development time (min, excl. human wait)", "dev_time_min"),
    ("Efficiency", "Build phase wall-clock (min)", "build_wall_min"),
    ("Efficiency", "Total agent working time (min)", "worker_time_min"),
    ("Efficiency", "Parallelism achieved (agent time / wall time)", "parallelism"),
    ("Efficiency", "Cost (USD, Claude Code estimate)", "cost_usd"),
    ("Efficiency", "Tokens (all)", "tokens_total"),
    ("Coordination", "Tasks total / done / blocked", None),
    ("Coordination", "Merge conflicts (auto-resolved)", None),
    ("Coordination", "Checks failed at merge (sent back)", "merge_test_failures"),
    ("Coordination", "Agent failures (incl. injected)", "failures"),
    ("Coordination", "Task recovery rate (%)", "task_recovery_rate"),
    ("Human effort", "Approvals / rejections", None),
    ("Human effort", "Human interventions", "human_interventions"),
    ("Quality", "Review findings first pass (crit/high/med/low)", None),
    ("Quality", "Review findings at release (crit/high/med/low)", None),
    ("Quality", "Static analysis score (SonarQube)", None),
]


def _cell(m: dict, key: str | None, label: str):
    if key:
        v = m.get(key)
        return "–" if v is None else v
    if label.startswith("Tasks total"):
        return f"{m.get('tasks_total')} / {m.get('tasks_done')} / {m.get('tasks_blocked')}"
    if label.startswith("Merge conflicts"):
        return f"{m.get('merge_conflicts')} ({m.get('conflicts_auto_resolved')})"
    if label.startswith("Approvals"):
        return f"{m.get('human_approvals')} / {m.get('human_rejections')}"
    if label.startswith("Review findings"):
        r = m.get("review_first" if "first" in label else "review_final") or {}
        return "/".join(str(r.get(s, 0)) for s in ("critical", "high", "medium", "low")) if r else "–"
    if label.startswith("Static analysis"):
        return "run SonarQube on repo/"
    return "–"


def write_report(cfg: C.RunConfig) -> Path:
    m = compute(cfg)
    (cfg.dir / "metrics.json").write_text(json.dumps(m, indent=2), encoding="utf-8")
    lines = [f"# Run report: {cfg.run_id}", "",
             f"Mode **{cfg.mode}**, up to **{cfg.workers()}** workers at once, "
             f"failure injection **{cfg.chaos:.0%}**. Deployment: {m.get('deploy_target')} "
             f"({'ok' if m.get('deployed') else 'not deployed'}).", "",
             "| Category | Metric | Value |", "|---|---|---|"]
    for cat, label, key in ROWS:
        lines.append(f"| {cat} | {label} | {_cell(m, key, label)} |")
    lines += ["", "## Cost by role (USD)", ""]
    for r, c in sorted(m.get("cost_by_role", {}).items(), key=lambda x: -x[1]):
        lines.append(f"- {r}: {c}")
    try:
        lines += ["", "## Final task board", "", B.Board(cfg.repo).table()]
    except Exception:
        pass
    p = cfg.dir / "report.md"
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return p


def compare(run_ids: list[str], out_dir: Path | None = None) -> str:
    ms = [compute(C.RunConfig.load(r)) for r in run_ids]
    seq = next((m for m in ms if m["mode"] == "sequential"), None)
    head = "| Metric | " + " | ".join(f"{m['run']} ({m['mode']})" for m in ms) + " |"
    lines = [head, "|---|" + "---|" * len(ms)]
    for cat, label, key in ROWS:
        lines.append(f"| {label} | " + " | ".join(str(_cell(m, key, label)) for m in ms) + " |")
    if seq:
        sp = []
        for m in ms:
            sp.append(f"{seq['dev_time_min'] / m['dev_time_min']:.2f}x" if m["dev_time_min"] else "–")
        lines.append("| **Speed-up vs sequential** (sequential time ÷ this time) | " + " | ".join(sp) + " |")
    text = "\n".join(lines)
    out_dir = out_dir or C.RUNS
    (out_dir / "comparison.md").write_text(text + "\n", encoding="utf-8")
    with open(out_dir / "comparison.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        keys = [k for k in ms[0] if not isinstance(ms[0][k], dict)]
        w.writerow(keys)
        for m in ms:
            w.writerow([m.get(k) for k in keys])
    return text
