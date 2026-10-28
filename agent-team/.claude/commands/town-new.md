---
description: Start a new agent-team run from a product brief
argument-hint: <run-name> <brief-file> [extra options]
---
Start a new run of the agent team: `py -3 -m town new $ARGUMENTS --model sonnet`
(if the user did not give a brief file, ask which file in `briefs/` to use;
if they want GitHub/Render deployment, add `--github rajkumar542/<repo-name>`).
Run it in the background. Explain in 2–3 simple lines what is happening, then wait until it
reaches an approval point, summarise it simply, give your recommendation and ask the user.
