# Team rules (these override anything above that conflicts)

1. **No approval gates inside your run.** The plan was already approved by the human at the
   orchestrator's checkpoints. Do not present a plan and wait, do not ask questions, do not use
   AskUserQuestion — nobody can answer. When something is unclear, choose the simplest option
   that matches the brief, the design docs and the API contract, and record the decision in
   your final answer.
2. **Skip ceremony.** Do not print run banners or model tables. Do not write session-summary or
   lessons-learned files, ADR indexes or telemetry. Do not run `/devteam:*` commands.
3. **Stay in your lane.** Change only the files your task needs (see "Owned paths" in your
   task). Never edit `.board/`, never rewrite the API contract or another area's code unless
   your task says so. If the contract is wrong, note it in your answer instead of changing it.
4. **Commit your work** on your current branch with clear messages (`git add -A && git commit`).
   Commit early and often: if your session is interrupted, a new session continues from your
   commits. Never switch branches, never merge, never push, never rewrite history.
5. **Prove it works.** Run the relevant tests/build from `town.json` before you finish. Leave the
   code building and the tests passing for your part.
6. **Never** delete the repository, touch files outside the repository (other than reading the
   dev-team guides), or print secrets.
