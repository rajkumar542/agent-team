# Team conventions for this product

This repository is built by a team of AI agents coordinated by an orchestrator. Every agent
reads this file.

## Where things are
- `docs/brief.md` — what the human asked for (source of truth for scope)
- `docs/requirements.md` — requirements and acceptance criteria (planner)
- `docs/architecture.md`, `docs/api-contract.md`, `docs/database.md` — the design (architect)
- `town.json` — the commands to set up, build, test, lint and run the project
- `.board/tasks.jsonl` — the task board. Written only by the orchestrator. Do not edit.

## Rules
- The API contract is the agreement between frontend and backend. Build to it exactly.
- Configuration and secrets come from environment variables. Never commit real secrets;
  keep examples in `.env.example`.
- Every feature ships with automated tests. Tests must run non-interactively and exit.
- Small, clear commits. Never push, never rewrite history, never switch branches.

## Deployment standard (devops tasks follow this)
Production runs on **Render** (render.com), deployed from GitHub. Local runs use Docker Compose.

- **One production container.** A single multi-stage `Dockerfile` at the repo root:
  build the frontend → build the backend → small runtime image (non-root user) in which the
  backend serves the API under `/api/...` **and** the built frontend files (with a fallback to
  `index.html` for client-side routes). One container means one Render web service.
  (If the product has no separate frontend, just the backend.)
- The server listens on the port in the `PORT` environment variable (Render sets it; default
  `8080` locally). All settings come from environment variables.
- **Database migrations run automatically at startup**, before the server accepts requests.
- `GET /health` returns HTTP 200 when the app can reach the database.
- `docker-compose.yml` at the root runs the same image plus a PostgreSQL container (named
  volume) for local use, reading settings from `.env`. `.env.example` lists every setting.
- `render.yaml` at the repo root (a Render **Blueprint**):
  ```yaml
  services:
    - type: web
      name: <product-name>
      runtime: docker
      plan: free
      dockerfilePath: ./Dockerfile
      healthCheckPath: /health
      autoDeployTrigger: checksPass     # deploy only after GitHub CI checks pass
      envVars:
        - key: DATABASE_URL
          fromDatabase: { name: <product-name>-db, property: connectionString }
        - key: SESSION_SECRET            # or JWT_SECRET, whatever the app uses
          generateValue: true
        - key: GOOGLE_CLIENT_ID          # only if the product uses Google sign-in
          sync: false                    # Render asks the human for the value once
        - key: APP_URL
          sync: false
  databases:
    - name: <product-name>-db
      plan: free
      databaseName: <product_name>
      user: <product_name>_user
  ```
  Never put test-only switches (such as `AUTH_TEST_MODE`) in `render.yaml`.
- `.github/workflows/ci.yml`: on every push and pull request, set up, build, run **all**
  tests (start a PostgreSQL service container in the workflow if tests need one). Render
  deploys a commit on `main` only when these checks pass, so **no deploy workflow and no
  deploy secrets are needed**.
- Document in `docs/deployment.md`: how to run locally, how to connect the repo to Render
  (New → Blueprint), which values to enter, and the production URL pattern.
