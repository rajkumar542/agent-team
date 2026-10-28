"""Settings and fixed paths for the agent team.

Everything a run needs lives in one folder: runs/<run-id>/
    repo/            the product's Git repository (main branch)
    wt/<task-id>/    one Git worktree per worker (a private copy of the code)
    logs/            raw output of every Claude Code session
    events.jsonl     the metrics log (one JSON object per line)
    run.json         the settings this run was started with
    checkpoints.sqlite  LangGraph's saved state (lets a run pause and resume)
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

TEAM_ROOT = Path(__file__).resolve().parent.parent
PROMPTS = TEAM_ROOT / "prompts"
TEMPLATES = TEAM_ROOT / "templates"
DEV_TEAM = TEAM_ROOT / "dev-team-agents"
RUNS = Path(os.environ.get("TOWN_RUNS_DIR", TEAM_ROOT / "runs"))

# Which dev-team agent plays each role. The agent's markdown file becomes the
# worker's role guide; its `model:` line picks the model.
ROLE_AGENT = {
    "planner": "product-analyst",
    "architect": "software-architect",
    "frontend": "frontend-developer",
    "backend": "backend-developer",
    "database": "database-specialist",
    "mobile": "mobile-developer",
    "test": "qa-specialist",
    "test-backend": "backend-test-specialist",
    "test-frontend": "frontend-test-specialist",
    "devops": "devops-specialist",
    "docs": "technical-writer",
    "design": "ui-ux-designer",
    "security": "security-specialist",
    "merge": "code-reviewer",
    "review": "code-reviewer",      # routes to frontend-reviewer / backend-reviewer itself
    "qa": "qa-specialist",
    "seo": "seo-specialist",        # optional, for public websites
    "solo": None,  # single-agent baseline: no role guide, one generalist
}
WORKER_ROLES = [r for r in ROLE_AGENT
                if r not in ("planner", "architect", "merge", "review", "qa", "solo", "security")]


@dataclass
class RunConfig:
    run_id: str
    brief: str                      # path to the product brief (markdown)
    mode: str = "parallel"          # parallel | sequential | single
    max_workers: int = 4            # how many workers may run at the same time
    auto: bool = False              # True = skip the three human approval gates
    chaos: float = 0.0              # chance (0-1) that a worker is killed on purpose
    chaos_window: tuple = (30, 120)  # kill happens this many seconds after start
    model: str | None = None        # force one model for every agent (e.g. "sonnet")
    permission_mode: str = "bypassPermissions"
    task_timeout_min: int = 45      # a worker running longer than this is treated as stuck
    max_attempts: int = 3           # tries per task before it is escalated to you
    max_fix_rounds: int = 2         # test -> fix -> test loops before release
    max_budget_usd: float | None = None  # optional spending cap per agent session
    deploy: str = "auto"            # auto | github | docker | none
    notes: dict = field(default_factory=dict)

    @property
    def dir(self) -> Path:
        return RUNS / self.run_id

    @property
    def repo(self) -> Path:
        return self.dir / "repo"

    @property
    def wt_root(self) -> Path:
        return self.dir / "wt"

    @property
    def logs(self) -> Path:
        return self.dir / "logs"

    @property
    def checkpoint_db(self) -> Path:
        return self.dir / "checkpoints.sqlite"

    def workers(self) -> int:
        return 1 if self.mode == "sequential" else max(1, self.max_workers)

    def save(self) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        d = asdict(self)
        d["chaos_window"] = list(self.chaos_window)
        (self.dir / "run.json").write_text(json.dumps(d, indent=2), encoding="utf-8")

    @classmethod
    def load(cls, run_id: str) -> "RunConfig":
        p = RUNS / run_id / "run.json"
        if not p.exists():
            raise SystemExit(f"No run called '{run_id}' in {RUNS}")
        d = json.loads(p.read_text(encoding="utf-8"))
        d["chaos_window"] = tuple(d.get("chaos_window", (30, 120)))
        return cls(**d)


def agent_file(role: str) -> Path | None:
    name = ROLE_AGENT.get(role)
    if not name:
        return None
    p = DEV_TEAM / "agents" / f"{name}.md"
    return p if p.exists() else None


def agent_model(role: str) -> str | None:
    p = agent_file(role)
    if not p:
        return None
    m = re.search(r"^model:\s*(\S+)", p.read_text(encoding="utf-8"), re.M)
    return m.group(1) if m else None


def agent_body(role: str) -> str:
    """The dev-team agent's instructions without the YAML header."""
    p = agent_file(role)
    if not p:
        return ""
    text = p.read_text(encoding="utf-8")
    if text.startswith("---"):
        end = text.find("\n---", 3)
        if end != -1:
            text = text[end + 4:]
    return text.strip()
