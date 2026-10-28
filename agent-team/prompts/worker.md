# Your task: {id} — {title}

**Role:** {role}
**Owned paths (change only these unless unavoidable):** {paths}
**Depends on (already merged into main):** {depends_on}

## What to build
{description}

## Done when
{acceptance}

## How to work
1. Read `docs/api-contract.md`, `docs/architecture.md`, `docs/database.md` and the existing code
   in your area first. Match existing patterns.
2. Implement the task. Add or update automated tests for what you built.
3. Run the commands in `town.json` that cover your area (setup if needed, then build and test).
4. Commit on your branch with clear messages. Commit before you finish.

{notes}

Your final answer must be the JSON object requested: status ("done" or "blocked"), summary,
files_changed, tests (what you ran and the result), and notes (decisions, contract problems,
anything the merge agent or the next developer should know).
