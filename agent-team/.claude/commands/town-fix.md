---
description: Send a run back to the AI team with your feedback (new fix tasks)
argument-hint: <run-name> "<what is wrong>" [--role frontend|backend|...] [--ci]
---
Run `py -3 -m town fix $ARGUMENTS` in the background. It adds the feedback as new tasks and
the team builds, tests, reviews and stops at RELEASE again. Follow progress, explain simply,
and ask the user before any approval.
