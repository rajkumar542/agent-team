# Job: DESIGN the system and set up the skeleton (you are the Architect)

Read `docs/brief.md`, `docs/requirements.md` and the planner's draft task list in
`.board/draft-tasks.json`.
{feedback}

Do this, then commit everything to the current branch (`main`):

1. `docs/architecture.md` — components, folder layout, how frontend/backend/database talk,
   authentication flow, configuration via environment variables, how it is deployed.
2. `docs/api-contract.md` — **the contract both sides build against**: every endpoint with
   method, path, auth needs, request JSON, response JSON, status codes and error format.
   Be exact: field names, types, date formats. Frontend and backend agents will build
   against it at the same time without talking to each other.
3. `docs/database.md` — tables, columns, types, keys, indexes, and the migration approach.
4. **Project skeleton**: create the folders and minimal compiling/runnable starting files
   for each part (e.g. `backend/` with module file and an empty server that starts;
   `frontend/` with package manifest and an app that renders), shared config such as
   `.gitignore`, `.env.example`, and a README. The skeleton must install, build and pass an
   (empty or trivial) test run, so every later task starts from green.
5. `town.json` at the repo root, exactly this shape (commands run from the repo root, must work
   in both Windows `cmd` and Linux `bash` — use `cd x && cmd`, no bash-only syntax):
   ```json
   {
     "setup":  ["cd backend && go mod download", "cd frontend && npm install"],
     "test":   ["cd backend && go test ./...", "cd frontend && npm test"],
     "build":  ["cd backend && go build ./...", "cd frontend && npm run build"],
     "lint":   [],
     "run":    "docker compose up -d --build",
     "healthcheck": "http://localhost:8080/health"
   }
   ```
   Tests must run non-interactively and exit (no watch mode).
6. The **final task list**: refine the draft — split, merge or add tasks so each has one owner
   role, a precise description that names the files/folders it owns (`paths`), concrete
   acceptance checks, and only the dependencies it truly needs. Tasks that own the same files
   must depend on each other (never let two parallel tasks edit the same file). Do not include
   tasks for work you already did in the skeleton.

Run the setup and test commands once to prove the skeleton is green before committing.

Your final answer must be the JSON object requested (summary, decisions, tasks).
