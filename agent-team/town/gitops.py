"""Small Git and shell helpers. Works the same on Windows (Git for Windows) and Linux/macOS."""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

GIT_ENV = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_EDITOR": "true", "GIT_MERGE_AUTOEDIT": "no"}


class GitError(RuntimeError):
    pass


def git(cwd: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    p = subprocess.run(["git", *args], cwd=str(cwd), capture_output=True, text=True,
                       encoding="utf-8", errors="replace", env=GIT_ENV)
    if check and p.returncode != 0:
        raise GitError(f"git {' '.join(args)} failed in {cwd}:\n{p.stdout}\n{p.stderr}")
    return p


def out(cwd: Path, *args: str) -> str:
    return git(cwd, *args).stdout.strip()


def init_repo(repo: Path) -> None:
    repo.mkdir(parents=True, exist_ok=True)
    git(repo, "init", "-q", "-b", "main")
    git(repo, "config", "core.longpaths", "true")
    git(repo, "config", "core.autocrlf", "false")
    # Use the person's global identity when set; otherwise a neutral one for this repo.
    if not git(repo, "config", "user.email", check=False).stdout.strip():
        git(repo, "config", "user.email", "agent-team@localhost")
        git(repo, "config", "user.name", "Agent Team")
    # Private per-worker files (.town/) never get committed.
    excl = repo / ".git" / "info" / "exclude"
    excl.parent.mkdir(parents=True, exist_ok=True)
    with open(excl, "a", encoding="utf-8") as f:
        f.write("\n.town/\n")


def commit_all(cwd: Path, message: str) -> bool:
    """Stage everything and commit. Returns False when there was nothing to commit."""
    git(cwd, "add", "-A")
    if not git(cwd, "status", "--porcelain").stdout.strip():
        return False
    git(cwd, "commit", "-q", "-m", message)
    return True


def commit_paths(cwd: Path, message: str, *paths: str) -> bool:
    git(cwd, "add", "--", *paths)
    if git(cwd, "diff", "--cached", "--quiet", check=False).returncode == 0:
        return False
    git(cwd, "commit", "-q", "-m", message, "--", *paths)
    return True


def add_worktree(repo: Path, wt: Path, branch: str) -> None:
    if wt.exists():
        return  # reuse: a recovered worker continues in the same copy
    wt.parent.mkdir(parents=True, exist_ok=True)
    exists = git(repo, "rev-parse", "--verify", "--quiet", branch, check=False).returncode == 0
    if exists:
        git(repo, "worktree", "add", "-q", str(wt), branch)
    else:
        git(repo, "worktree", "add", "-q", "-b", branch, str(wt), "main")


def remove_worktree(repo: Path, wt: Path) -> None:
    git(repo, "worktree", "remove", "--force", str(wt), check=False)
    if wt.exists():
        shutil.rmtree(wt, ignore_errors=True)
    git(repo, "worktree", "prune", check=False)


def commits_ahead(repo: Path, branch: str, base: str = "main") -> int:
    p = git(repo, "rev-list", "--count", f"{base}..{branch}", check=False)
    return int(p.stdout.strip() or 0) if p.returncode == 0 else 0


def merge_in_progress(cwd: Path) -> bool:
    return git(cwd, "rev-parse", "-q", "--verify", "MERGE_HEAD", check=False).returncode == 0


def conflicted_files(cwd: Path) -> list[str]:
    s = git(cwd, "diff", "--name-only", "--diff-filter=U", check=False).stdout
    return [x for x in s.splitlines() if x.strip()]


def changed_files(repo: Path, branch: str, base: str = "main") -> list[str]:
    s = git(repo, "diff", "--name-only", f"{base}...{branch}", check=False).stdout
    return [x for x in s.splitlines() if x.strip()]


def run_shell(cmd: str, cwd: Path, timeout: int = 1800) -> tuple[int, str]:
    """Run a project command (tests, build...). Returns (exit code, combined output)."""
    try:
        p = subprocess.run(cmd, cwd=str(cwd), shell=True, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=timeout)
        return p.returncode, (p.stdout or "") + (p.stderr or "")
    except subprocess.TimeoutExpired as e:
        return 124, f"Timed out after {timeout}s: {cmd}\n{e.stdout or ''}"


def tail(text: str, n: int = 60) -> str:
    lines = text.strip().splitlines()
    return "\n".join(lines[-n:])
