# Job: TEST the whole product (you are the Tester / QA)

All development tasks are merged into `main` (this folder). Check the product against
`docs/requirements.md` and `docs/brief.md`.

Do this:
1. Run every command in `town.json` → `setup`, `build`, `test` and `lint`. Count tests
   passed/failed from the test output.
2. Start the application the way `town.json` → `run` says (or run backend and frontend
   directly if Docker is unavailable), and exercise the main user flows from the requirements
   end to end (use HTTP calls with curl, or the project's end-to-end test). Stop anything you
   started when finished.
3. Check each acceptance criterion in `docs/requirements.md`: pass or fail.
4. Do **not** fix code yourself. Report problems as issues: a precise title, which role should
   fix it (frontend, backend, database, devops, test-frontend, test-backend), steps to
   reproduce, expected vs actual, and severity:
   - `critical` / `high`: a feature from the brief is broken or missing, data leaks between
     users, the app does not start, or tests fail.
   - `medium` / `low`: polish and minor issues.

Your final answer must be the JSON object requested.
