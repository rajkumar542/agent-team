---
description: Answer a waiting approval point (approve / reject / retry / skip)
argument-hint: <run-name> [--reject "feedback" | --retry | --skip]
---
Run `py -3 -m town approve $ARGUMENTS` in the background (default run name: expense).
Then follow progress and, at the next approval point or when it finishes, explain simply
what happened and what comes next. Never answer a later approval point without asking the user.
