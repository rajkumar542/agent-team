# Job: {kind} REVIEW of the finished product (read-only)

All tasks are merged into `main` (this folder) and the tester has run the product.
Review the whole code base against `docs/requirements.md`, `docs/architecture.md`,
`docs/api-contract.md` and your role guide.

{focus}

Rules for this job:
- **Read only.** Do not edit, create or delete files, and do not commit. Another reviewer may
  be reading the same folder at the same time.
- Report only real problems with a concrete fix — no style nitpicks.
- Severity: `critical` (exploitable security hole, data of one user visible to another,
  data loss, app cannot work), `high` (serious bug or security weakness that must be fixed
  before release), `medium`, `low`.
- For each finding name the role that should fix it (frontend, backend, database, devops,
  test-frontend, test-backend), the file(s), and the fix.

Your final answer must be the JSON object requested.
