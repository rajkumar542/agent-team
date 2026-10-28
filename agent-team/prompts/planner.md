# Job: PLAN the product (you are the Planner)

Read the product brief at `docs/brief.md` in this repository.
{feedback}

Do this:
1. Write `docs/requirements.md`: a clear, business-level requirements document — users, every
   feature with numbered acceptance criteria written as checkable statements
   ("Given … when … then …"), what is out of scope, and non-functional needs (security, data
   isolation between users, performance basics). Keep to what the brief asks for; do not invent
   big extra features.
2. Break the work into a **draft task list** for a team that works in parallel:
   - Roles available: frontend, backend, database, test-frontend, test-backend, devops, docs, design.
   - Each task should be 15–60 minutes of work for one developer and touch one area.
   - Use `depends_on` only for real dependencies (code that must exist first). Fewer
     dependencies = more parallel work. Frontend and backend can run in parallel because the
     architect will fix an API contract first.
   - Always include: a devops task for Dockerfiles + docker-compose + CI/CD pipeline
     (see deployment notes in the brief), a backend health endpoint, automated tests for
     frontend and backend, and one end-to-end test of the main user flow.
   - Use ids T1, T2, … in a sensible build order.
3. Commit `docs/requirements.md` (`git add docs/requirements.md && git commit -m "plan: requirements"`).

Your final answer must be the JSON object requested (summary, features, tasks, open_questions).
