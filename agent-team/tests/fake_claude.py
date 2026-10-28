"""A stand-in for `claude` used to test the orchestrator without spending tokens.

It behaves like each role would, quickly and deterministically:
  planner/architect -> write docs, a skeleton and a task list
  workers           -> write a file for their task and commit (optionally crash / break tests)
  merge             -> resolve conflict markers by keeping both sides
  qa                -> report test counts
Knobs (environment variables):
  FAKE_SLEEP=3         seconds each worker "works"
  FAKE_CRASH=T2,T5     tasks whose first attempt crashes
  FAKE_BREAK=T4        tasks whose first attempt breaks the project checks
  FAKE_CONFLICT=1      T3 and T4 both edit shared.txt (forces a merge conflict)
"""
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path


def arg(name, default=None):
    a = sys.argv
    return a[a.index(name) + 1] if name in a else default


def git(*args, check=True):
    return subprocess.run(["git", *args], capture_output=True, text=True, check=check)


def commit(msg):
    git("add", "-A")
    git("commit", "-q", "-m", msg, check=False)


def answer(structured, sid, cost=0.01):
    print(json.dumps({
        "type": "result", "subtype": "success", "is_error": False, "session_id": sid,
        "total_cost_usd": cost, "num_turns": 3, "result": "done",
        "modelUsage": {"fake-model": {"inputTokens": 1000, "outputTokens": 200,
                                      "cacheReadInputTokens": 500, "cacheCreationInputTokens": 100}},
        "structured_output": structured}))
    sys.exit(0)


role = os.environ.get("TOWN_ROLE", "")
task = os.environ.get("TOWN_TASK", "")
sid = arg("--session-id") or arg("--resume") or "no-session"
resumed = "--resume" in sys.argv
prompt_text = ""
m = re.search(r"instructions are in this file: (\S+)", arg("-p", ""))
if m and Path(m.group(1)).exists():
    prompt_text = Path(m.group(1)).read_text(encoding="utf-8")
state_dir = Path(os.environ.get("FAKE_STATE", "."))
state_dir.mkdir(parents=True, exist_ok=True)


def first_time(key):
    flag = state_dir / f"seen-{key}"
    if flag.exists():
        return False
    flag.write_text("1")
    return True


TASKS = [
    {"id": "T1", "title": "Database tables", "role": "database", "description": "tables",
     "acceptance": ["tables exist"], "depends_on": [], "paths": ["db/"]},
    {"id": "T2", "title": "Login API", "role": "backend", "description": "login",
     "acceptance": ["login works"], "depends_on": ["T1"], "paths": ["backend/auth/"]},
    {"id": "T3", "title": "Expense API", "role": "backend", "description": "expenses",
     "acceptance": ["crud works"], "depends_on": ["T1"], "paths": ["backend/expenses/"]},
    {"id": "T4", "title": "Login screen", "role": "frontend", "description": "screen",
     "acceptance": ["renders"], "depends_on": [], "paths": ["frontend/login/"]},
    {"id": "T5", "title": "Dashboard screen", "role": "frontend", "description": "dash",
     "acceptance": ["renders"], "depends_on": ["T4"], "paths": ["frontend/dash/"]},
    {"id": "T6", "title": "Docker + CI/CD", "role": "devops", "description": "deploy",
     "acceptance": ["compose works"], "depends_on": [], "paths": ["deploy/"]},
]

if role == "planner":
    Path("docs").mkdir(exist_ok=True)
    Path("docs/requirements.md").write_text("# Requirements\n- R1 login\n- R2 expenses\n")
    commit("plan: requirements")
    answer({"summary": "Expense tracker plan", "features": [{"id": "F1", "name": "Login"}],
            "tasks": TASKS, "open_questions": []}, sid, 0.05)

if role == "architect":
    for f in ("architecture", "api-contract", "database"):
        Path(f"docs/{f}.md").write_text(f"# {f}\n")
    Path("check.py").write_text(
        "import pathlib,sys\n"
        "bad=[p for p in pathlib.Path('.').rglob('*.txt') if '.git' not in p.parts and "
        "('<<<<<<<' in p.read_text() or 'BROKEN' in p.read_text())]\n"
        "print('bad files:', bad); sys.exit(1 if bad else 0)\n")
    Path("town.json").write_text(json.dumps({
        "setup": [], "build": [], "test": [f'"{sys.executable}" check.py'], "lint": [],
        "run": "echo run", "healthcheck": ""}))
    Path("shared.txt").write_text("shared\n")
    commit("design")
    answer({"summary": "design", "decisions": ["REST"], "tasks": TASKS}, sid, 0.08)

if role == "merge":
    git("merge", "main", check=False)
    for f in git("diff", "--name-only", "--diff-filter=U").stdout.split():
        txt = Path(f).read_text()
        txt = re.sub(r"^(<<<<<<<.*|=======|>>>>>>>.*)\n", "", txt, flags=re.M)
        Path(f).write_text(txt)
        git("add", f)
    git("commit", "--no-edit", "-q", check=False)
    answer({"resolved": True, "summary": "kept both sides"}, sid, 0.02)

if role == "qa":
    answer({"tests_total": 12, "tests_passed": 12, "build_ok": True, "app_started": True,
            "criteria_total": 5, "criteria_passed": 5, "issues": [], "summary": "all good"}, sid, 0.03)

if role in ("review", "security"):
    findings = []
    if os.environ.get("FAKE_REVIEW_FINDING") and first_time(f"review-{role}"):
        findings = [{"title": "Missing auth check", "role": "backend", "severity": "high",
                     "files": ["backend/auth/x.txt"], "details": "add check"}]
    answer({"findings": findings, "summary": "reviewed"}, sid, 0.02)

if role == "solo":
    for t in TASKS:
        Path(f"{t['id']}.txt").write_text(t["title"] + "\n")
    Path("check.py").write_text("print('ok')\n")
    Path("town.json").write_text(json.dumps({"setup": [], "build": [], "test": [], "lint": []}))
    time.sleep(float(os.environ.get("FAKE_SLEEP", "0")) * 3)
    commit("solo build")
    answer({"status": "done", "summary": "built everything"}, sid, 0.3)

# ---- workers ----
time.sleep(float(os.environ.get("FAKE_SLEEP", "0")))
crash = task in os.environ.get("FAKE_CRASH", "").split(",")
if crash and not resumed and first_time(f"crash-{task}"):
    Path(f"{task}-partial.txt").write_text("half done\n")
    sys.stderr.write("simulated crash\n")
    sys.exit(1)

fixing = "project checks **failed**" in prompt_text
fname = f"{task}.txt"
if task in os.environ.get("FAKE_BREAK", "").split(",") and first_time(f"break-{task}"):
    Path(fname).write_text("BROKEN\n")
else:
    Path(fname).write_text(f"{task} done\n")
if os.environ.get("FAKE_CONFLICT") and task in ("T3", "T4") and not fixing:
    Path("shared.txt").write_text(f"shared\nedited by {task}\n")
commit(f"{task}: work")
answer({"status": "done", "summary": f"{task} implemented", "files_changed": [fname],
        "tests": "ok", "notes": ""}, sid, 0.02)
