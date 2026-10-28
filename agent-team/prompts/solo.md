# Job: build the WHOLE product alone (single-agent baseline)

You are the only developer. Read the product brief at `docs/brief.md` and build the complete
product it describes, end to end: requirements, design, frontend, backend, database, tests,
Dockerfiles, docker-compose and the CI/CD pipeline.

Also create `town.json` at the repo root in exactly this shape (commands must work in Windows
`cmd` and Linux `bash`; tests must exit, no watch mode):
```json
{
  "setup": ["..."], "test": ["..."], "build": ["..."], "lint": [],
  "run": "docker compose up -d --build", "healthcheck": "http://localhost:8080/health"
}
```

Work in small steps and commit often (`git add -A && git commit -m "..."`) on this branch.
Run the build and tests before you finish.

Your final answer must be the JSON object requested.
