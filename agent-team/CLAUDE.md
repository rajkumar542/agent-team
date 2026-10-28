# Agent Team — how to operate it from Claude Code

This folder is a multi-agent AI team. The orchestrator is the Python program `town`.
The user is learning: explain everything in plain, simple language, short and step by step.

## How to run town commands
- Always run from this folder with: `py -3 -m town <command>` (works in PowerShell and Git Bash).
  If `py` is missing, use `python -m town <command>`.
- **Long commands** (`new`, `resume`, `approve` that continues a build, `experiment`) can run
  for 30–120 minutes. Run them **in the background** (Bash tool with run_in_background) so
  this chat stays usable, then check progress with `py -3 -m town status <run>` and by reading
  the background command's output.
- **Short commands** (`status`, `report`, `list`, `doctor`, `log`) run normally.

## Approval points (very important)
- A run stops at approval points: PLAN, DESIGN, BLOCKED, RELEASE. When the output shows
  "WAITING FOR YOU", summarise what it shows in simple words, give your recommendation,
  and **ask the user**. Never approve, reject, retry or skip on your own.
- Only after the user agrees, run `py -3 -m town approve <run>` (or `--reject "..."`,
  `--retry`, `--skip`) in the background.
- To help the user decide, you may read: `runs/<run>/repo/docs/*.md`, `runs/<run>/repo/.board/`,
  `runs/<run>/events.jsonl`, `runs/<run>/logs/` (newest `.json`/`.err` files explain failures).

## Common problems
- "You've hit your session limit" in logs = the Claude plan's usage limit, not a bug.
  Tell the user the reset time; after it, retry with `approve <run> --retry` or `resume <run>`.
- Never edit files inside `runs/<run>/repo` or `runs/<run>/wt/` while a run is going.
- Never delete `runs/`. Never print the contents of `deploy.env` back to the user unasked.
