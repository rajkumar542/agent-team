# Job: resolve a merge conflict (you are the Merge agent / Refinery)

This worktree is on branch `{branch}` for task {id} — "{title}".
Bringing the latest `main` into this branch caused conflicts in:
{files}

Do this:
1. Run `git merge main` (it will stop with conflicts again).
2. For each conflicted file, read both sides. Keep **both** intentions: the work already on
   `main` from other developers and this task's work. Follow `docs/api-contract.md` when the
   two sides disagree about an interface.
3. Remove all conflict markers, `git add` the files, and complete the merge with
   `git commit --no-edit`.
4. Run the build and test commands from `town.json`. Fix small integration problems if needed
   and commit.

If you truly cannot reconcile the two sides, run `git merge --abort` and explain why.

Your final answer must be the JSON object requested.
