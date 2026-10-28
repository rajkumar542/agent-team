"""End-to-end tests of the orchestrator with the fake Claude (no tokens spent).

    python tests/run_tests.py
"""
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BRIEF = ROOT / "tests" / "test-brief.md"


def env(tmp, **extra):
    e = {**os.environ, "TOWN_RUNS_DIR": str(tmp / "runs"), "FAKE_STATE": str(tmp / "fake"),
         "TOWN_CLAUDE_CMD": f'"{sys.executable}" "{ROOT / "tests" / "fake_claude.py"}"',
         "FAKE_SLEEP": "1"}
    e.update({k: str(v) for k, v in extra.items()})
    return e


def town(tmp, *args, check=True, **extra):
    p = subprocess.run([sys.executable, "-m", "town", *args], cwd=ROOT, env=env(tmp, **extra),
                       capture_output=True, text=True, timeout=600)
    if check and p.returncode != 0:
        print(p.stdout, p.stderr)
        raise AssertionError(f"town {args} failed")
    return p.stdout + p.stderr


def metrics(tmp, run):
    return json.loads((tmp / "runs" / run / "metrics.json").read_text())


def scenario(name):
    def deco(fn):
        def wrapper():
            tmp = Path(tempfile.mkdtemp(prefix="town-test-"))
            ok = False
            t0 = time.time()
            try:
                fn(tmp)
                print(f"PASS  {name}  ({time.time() - t0:.0f}s)")
                ok = True
                return True
            except AssertionError as e:
                print(f"FAIL  {name}: {e}  (files kept in {tmp})")
                return False
            finally:
                if ok and os.environ.get("KEEP") is None:
                    shutil.rmtree(tmp, ignore_errors=True)
        wrapper.__name__ = name
        return wrapper
    return deco


@scenario("parallel: crash + broken checks + conflict + review fixes")
def t_parallel(tmp):
    town(tmp, "new", "p", "--brief", str(BRIEF), "--auto", "--deploy", "none",
         FAKE_CRASH="T2", FAKE_BREAK="T4", FAKE_CONFLICT=1, FAKE_REVIEW_FINDING=1)
    m = metrics(tmp, "p")
    assert m["finished"] and m["task_success"] == 1, m
    assert m["tasks_done"] == m["tasks_total"] == 8, m
    assert m["merge_conflicts"] == 1 and m["conflicts_auto_resolved"] == 1, m
    assert m["merge_test_failures"] == 1, m
    assert m["task_recovery_rate"] == 100.0, m
    shared = (tmp / "runs" / "p" / "repo" / "shared.txt").read_text()
    assert "edited by T3" in shared and "edited by T4" in shared, shared


@scenario("human gates: reject plan, approve, approve, approve")
def t_gates(tmp):
    out = town(tmp, "new", "g", "--brief", str(BRIEF), "--deploy", "none")
    assert "approval point: PLAN" in out, out
    out = town(tmp, "approve", "g", "--reject", "add budgets")
    assert "approval point: PLAN" in out, out          # planner ran again
    out = town(tmp, "approve", "g")
    assert "approval point: DESIGN" in out, out
    out = town(tmp, "status", "g")
    assert "T1" in out
    out = town(tmp, "approve", "g")
    assert "approval point: RELEASE" in out, out
    out = town(tmp, "approve", "g")
    assert "finished" in out, out
    m = metrics(tmp, "g")
    assert m["human_approvals"] == 3 and m["human_rejections"] == 1, m
    assert m["human_interventions"] == 1, m
    evs = [json.loads(l) for l in (tmp / "runs" / "g" / "events.jsonl").read_text().splitlines()]
    assert sum(1 for e in evs if e["type"] == "agent_end" and e["role"] == "planner") == 2


@scenario("chaos: every first attempt killed, all recovered")
def t_chaos(tmp):
    os.makedirs(tmp / "runs", exist_ok=True)
    town(tmp, "new", "c", "--brief", str(BRIEF), "--auto", "--deploy", "none", "--chaos", "1.0",
         "--chaos-window", "1,2", FAKE_SLEEP=4)
    m = metrics(tmp, "c")
    assert m["finished"] and m["tasks_done"] == m["tasks_total"], m
    assert m["chaos_kills"] == m["tasks_total"], m
    assert m["task_recovery_rate"] == 100.0, m


@scenario("orchestrator killed mid-build, then resumed")
def t_resume(tmp):
    e = env(tmp, FAKE_SLEEP=3)
    p = subprocess.Popen([sys.executable, "-m", "town", "new", "r", "--brief", str(BRIEF), "--auto",
                          "--deploy", "none"], cwd=ROOT, env=e, stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, start_new_session=True)
    events = tmp / "runs" / "r" / "events.jsonl"
    deadline = time.time() + 120
    while time.time() < deadline:
        if events.exists() and '"task_started"' in events.read_text():
            break
        time.sleep(0.3)
    time.sleep(0.5)
    os.killpg(p.pid, signal.SIGKILL)       # kill orchestrator AND its workers
    p.wait()
    out = town(tmp, "resume", "r", FAKE_SLEEP=1)
    assert "finished" in out, out
    m = metrics(tmp, "r")
    assert m["tasks_done"] == m["tasks_total"], m
    assert m["tasks_recovered"] >= 1 and m["task_recovery_rate"] == 100.0, m


@scenario("sequential + single baselines, then compare")
def t_baselines(tmp):
    town(tmp, "new", "s", "--brief", str(BRIEF), "--auto", "--deploy", "none", "--mode", "sequential")
    town(tmp, "new", "one", "--brief", str(BRIEF), "--auto", "--deploy", "none", "--mode", "single")
    town(tmp, "new", "p", "--brief", str(BRIEF), "--auto", "--deploy", "none")
    out = town(tmp, "compare", "one", "s", "p")
    assert "Speed-up vs sequential" in out, out
    ms, mp = metrics(tmp, "s"), metrics(tmp, "p")
    assert ms["workers"] == 1 and ms["tasks_done"] == ms["tasks_total"], ms
    assert mp["build_wall_min"] < ms["build_wall_min"], (mp["build_wall_min"], ms["build_wall_min"])
    assert metrics(tmp, "one")["finished"], metrics(tmp, "one")
    print("\n" + out)


if __name__ == "__main__":
    tests = [t_parallel, t_gates, t_chaos, t_resume, t_baselines]
    only = sys.argv[1:]
    results = [t() for t in tests if not only or any(o in t.__name__ for o in only)]
    sys.exit(0 if all(results) else 1)
