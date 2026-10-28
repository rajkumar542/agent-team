# Agent Team — multi-agent AI team for end-to-end software delivery

You give it a **product brief**. A team of AI agents plans it, designs it, builds the frontend,
backend and database **in parallel**, tests it, reviews it for quality and security, and
deploys it, stopping at **three points for your approval**. Every step is logged, so each run
produces the evaluation metrics for the paper.

Part of the M.Tech project *"Multi-Agent AI Team for End-to-End Software Product Development"*.

```
You (human supervisor)
        │  approve plan · approve design · approve release
Orchestrator (LangGraph state machine, saved to SQLite after every step)
        │
Planner → Architect → Developers in parallel → Tester → Reviewers → Deployment
        │
Shared task board (.board/tasks.jsonl) + Git repository
```

Every agent is a **Claude Code** session (`claude -p`) whose instructions are the matching agent
from **dev-team-agents** (the `dev-team-agents/` folder), with its skills library available.

---

## 1. What is in this folder

| Path | What it is |
|---|---|
| `town/` | The orchestrator (Python). `graph.py` is the LangGraph workflow, `workshop.py` the parallel build + merge queue + watcher, `report.py` the metrics. |
| `prompts/` | The job description each agent gets (planner, architect, worker, merge, QA, review…). |
| `dev-team-agents/` | Your downloaded agent team: `agents/` (role guides) and `skills/` (knowledge they load). |
| `templates/product-brief.md` | Fill this in for every new product. |
| `templates/product-CLAUDE.md` | Team rules copied into every product (incl. the Docker + CI/CD + Render deployment standard). |
| `briefs/` | Put your product briefs here. |
| `runs/` | Created automatically. One folder per run (code, logs, metrics). |
| `deploy.env.example` | Production settings (Render address, Google Client ID). Copy to `deploy.env`. |
| `docs/` | How it works, mapped to the paper, plus server setup. |
| `tests/` | Simulated end-to-end tests (use a fake Claude, cost nothing). |
| `town.cmd` / `town.sh` | Launchers for Windows / Git Bash. |

## 2. One-time setup (Windows)

You need:

| Tool | Why | Check |
|---|---|---|
| Python 3.10+ | runs the orchestrator | `py -3 --version` |
| Git for Windows | code, branches, worktrees | `git --version` |
| Claude Code (native installer), signed in | every agent is a Claude Code session | `claude --version`, then run `claude` once to sign in |
| Docker Desktop | local deployment of the products | `docker --version` |
| Go and Node.js | only if your product uses them (the default stack does) | `go version`, `node --version` |
| GitHub CLI `gh` (optional) | real deployment through GitHub Actions + Render | `gh auth status` |

Then, in a terminal inside this folder:

```
py -3 -m pip install -r requirements.txt
town doctor
```

`town doctor` lists anything missing. It runs no agents.

Tip: enable long paths in Git once: `git config --global core.longpaths true`.

## 3. How a run works

```
town new expense --brief briefs\expense-tracker.md
```

1. **Setup.** Creates `runs\expense\repo` (a new Git repo) and copies your brief to `docs/brief.md`.
2. **Plan.** The *product-analyst* agent writes `docs/requirements.md` and a draft task list.
   → **Approval point 1.** The run stops and shows the tasks. Approve, or reject with feedback.
3. **Design.** The *software-architect* agent writes the architecture, the **API contract** and
   the database design, creates a skeleton that builds and passes tests, writes `town.json`
   (how to set up, build, test and run), and makes the final task board.
   → **Approval point 2.**
4. **Parallel build.** Every task whose dependencies are done starts at once, up to
   `--workers` (default 4). Each runs in **its own Git worktree** (a private copy of the code on
   branch `task/<id>`), with its task written to `.town/hook.md`.
   - The **watcher** restarts a crashed or stuck agent with `claude --resume` in the same
     worktree, so nothing is lost. After 3 failed tries the task is escalated to you.
   - The **merge queue** merges finished branches **one at a time**: it brings the latest
     `main` into the branch, lets the *code-reviewer* agent resolve any conflict, runs the
     project checks, and only then moves `main` forward. If the checks fail, the work goes back
     to the same agent with the error output.
5. **Test.** The *qa-specialist* agent runs everything, exercises the main user flows, and
   reports bugs. Serious bugs become new tasks (back to step 4, at most 2 rounds).
6. **Review.** *code-reviewer* (which uses the frontend/backend reviewer checklists) and
   *security-specialist* review the whole code base in parallel. Critical/high findings become
   fix tasks.
   → **Approval point 3: release.**
7. **Deploy.** `docker compose up` + health check on your PC, or push to GitHub, where the
   product's pipeline tests it and **Render** deploys it after the tests pass (see `docs/production-setup.md`).
8. **Report.** `runs\expense\report.md` and `metrics.json`.

While it runs, open a second terminal and use `town status expense` to watch the task board.

## 4. Commands

| Command | What it does |
|---|---|
| `town new <name> --brief <file>` | Start a run. Options below. |
| `town approve <name>` | Approve the waiting approval point. |
| `town approve <name> --reject "what to change"` | Send the plan/design back with your feedback. |
| `town approve <name> --retry --note "hint"` / `--skip` | Handle tasks escalated to you. |
| `town resume <name>` | Continue after closing the window, a crash or Ctrl+C. |
| `town status <name>` | Show the task board. |
| `town report <name>` | Write and show the metrics report. |
| `town log <name> "fixed X by hand"` | Record a manual fix (counts as a human intervention). |
| `town compare <run1> <run2> ...` | Side-by-side metrics → `runs/comparison.md` + `.csv`. |
| `town experiment <name> --brief <file>` | Run the brief as single, sequential and parallel (auto-approved), then compare. |
| `town list` / `town doctor` | List runs / check prerequisites. |

Options for `new` / `experiment`:

| Option | Default | Meaning |
|---|---|---|
| `--mode parallel\|sequential\|single` | parallel | Your system / one-at-a-time team / one agent alone |
| `--workers N` | 4 | Max agents working at once |
| `--auto` | off | Skip the approval points (for experiments) |
| `--chaos 0.3 --chaos-window 30,120` | 0 | Kill 30% of workers on purpose, 30–120 s after they start, to measure recovery |
| `--model sonnet` | per agent | Force one model for every agent (cheaper, fairer comparisons) |
| `--budget 3` | none | Max USD per agent session |
| `--timeout 45` | 45 | Minutes before a worker counts as stuck |
| `--deploy auto\|docker\|github\|none` | auto | Where to deploy |
| `--github owner/repo` | none | Create that private repo and push to it; GitHub tests it, then Render deploys it |
| `--keep-running` | off | Leave the local Docker deployment running |

## 5. Metrics (the paper's evaluation table)

All numbers come from `runs\<name>\events.jsonl`, one timestamped line per event.

| Paper metric | How it is measured |
|---|---|
| Task success rate | Run deployed, checks green, no open critical/high issues |
| Test pass rate | QA agent's passed ÷ total tests |
| Pass@1 | Tasks merged on the first try (no crash, no failed checks, no conflict) ÷ all tasks |
| Development time | First to last event **minus time spent waiting for you** |
| Cost / tokens | Sum of every Claude Code session's own JSON receipt |
| Speed-up | Sequential run's time ÷ this run's time (`town compare`) |
| Merge conflicts | Conflicts found by the merge queue (and how many the merge agent resolved) |
| Task recovery rate | Tasks that finished after a failure ÷ tasks that failed |
| Code quality | Review findings by severity (first pass vs release), and SonarQube (run it on `runs\<name>\repo`) |
| Human interventions | Rejections at approval points + escalations + `town log` entries |

Also reported: **parallelism achieved** (total agent working time ÷ build wall-clock time).

### A fair experiment

```
town experiment expense --brief briefs\expense-tracker.md --model sonnet
town experiment expense-chaos --brief briefs\expense-tracker.md --model sonnet --chaos 0.3 --modes parallel
```

Repeat each a few times (LLM results vary) and report averages.

## 6. Cost and safety

- Each agent uses your Claude plan or API credit. Use `--model sonnet`, `--budget` and a small
  first product to keep costs down. `town report` shows cost per role.
- Worker agents run with `bypassPermissions` (no permission prompts), the same as Gas Town's
  "YOLO" mode. They can only reach your machine through the folders they run in, but that is
  still full shell access. Run it only on products under `runs\`, never on important folders.
  To be stricter, start runs with `--permission-mode acceptEdits` (agents may then be blocked
  from running some commands).
- Secrets live in `deploy.env` (never committed) and in Render's settings. Agents are told never to
  commit or print secrets.

## 7. Where the ideas come from

| Here | Gas Town (Yegge, 2026) | Paper component |
|---|---|---|
| Orchestrator (LangGraph) | Mayor | Orchestrator / manager agent |
| Task board in Git | Beads | Shared task board + Git repository |
| `.town/hook.md` | Hook + GUPP ("if work is on your hook, run it") | Durable state |
| Workers in worktrees | Polecats | Parallel developer agents |
| Merge queue | Refinery | Reviewer / merge agent |
| Watcher + `--resume` | Witness | Task recovery |
| Run | Convoy | One product delivery |

## 8. Testing the orchestrator itself (free)

```
py -3 tests\run_tests.py
```

This uses `tests/fake_claude.py` in place of Claude Code. It checks parallel work, crashes and
recovery, merge conflicts, failed checks, approval points, resuming after the orchestrator
is killed, failure injection, and the baselines.

## 9. Troubleshooting

- **"Claude Code is not installed"** — install it with the native Windows installer, open a
  new terminal, run `claude` once and sign in.
- **A run stopped with an error** — read the last lines of `runs\<name>\logs\*.err`, fix the
  cause, then `town resume <name>`.
- **A task is escalated** — look at its worktree folder (shown by `town status`/the message),
  then `town approve <name> --retry --note "what to try"` or `--skip`.
- **Port already in use on deploy** — stop the previous product: `docker compose down` in its
  `runs\<name>\repo` folder.
