# Making a product live on Render

Until this is set up, runs deploy with Docker on your own PC (`--deploy docker`).

## How it works

```
Agent team finishes the product  ->  pushes the code to a private GitHub repo
GitHub Actions (CI)              :  builds the app and runs ALL tests
   tests fail?  -> stop, nothing goes live (the old version keeps running)
   tests pass?  -> Render sees the green check and deploys by itself
Render                           :  builds the Docker image, starts it, runs the database,
                                    gives the app an https://<name>.onrender.com address
                                    (it only switches to the new version if /health answers OK)
Orchestrator                     :  checks https://<name>.onrender.com/health and records the result
```

The AI devops agent writes everything this needs inside the product: one `Dockerfile`,
`render.yaml` (the Render "Blueprint": app + database), `.github/workflows/ci.yml` (the tests),
and `docs/deployment.md`.

---

## Part 1: Once only (about 15 minutes)

1. **GitHub**
   - Have a GitHub account.
   - Install the GitHub CLI from https://cli.github.com, then in PowerShell run `gh auth login`
     (choose GitHub.com → HTTPS → log in with a web browser).
2. **Render**
   - Go to https://render.com and **sign up with GitHub**. The free plan needs no card.
   - When Render asks for GitHub access, allow it (you can allow all repositories, or pick
     them one by one later).
3. **Google sign-in Client ID** (for products that use Google sign-in)
   - https://console.cloud.google.com → create a project (e.g. `agent-team`).
   - *APIs & Services → OAuth consent screen*: **External**, app name, your email, add yourself
     as a test user.
   - *Credentials → Create credentials → OAuth client ID → Web application*.
   - **Authorized JavaScript origins**: add `http://localhost:5173` and `http://localhost:8080`
     for local runs. (You add the Render address in Part 2.)
   - Copy the **Client ID**. This part is free and needs no card.
4. In the agent-team folder, copy `deploy.env.example` to `deploy.env` and paste the Client ID.

## Part 2: For each product (about 10 minutes, first time only)

1. **Run the team with GitHub:**
   ```
   .\town new expense --brief briefs\expense-tracker.md --github <your-github-name>/expense-tracker
   ```
   At the release step the team creates the private repo `expense-tracker`, pushes the code,
   and waits for GitHub's tests. The first time, the run ends with *"CI passed. Connect the repo
   to Render once"*. That is expected.
2. **Connect it to Render (once per product):**
   Render dashboard → **New → Blueprint** → pick the `expense-tracker` repo → **Apply**.
   - Render reads `render.yaml` and creates the **web service** and the **PostgreSQL database**.
   - It asks for the values marked "sync: false": paste your **GOOGLE_CLIENT_ID**, and for
     **APP_URL** enter the address Render shows (e.g. `https://expense-tracker.onrender.com`).
   - Wait for the first build (5–10 minutes). The service turns **Live**.
3. **Finish Google sign-in:** Google Cloud → Credentials → your OAuth client → add the Render
   address (e.g. `https://expense-tracker.onrender.com`) to **Authorized JavaScript origins**.
4. **Tell the orchestrator the address:** in `deploy.env` set
   `PRODUCTION_URL=https://expense-tracker.onrender.com`.

Open the address: your app is live. 🎉

## From then on: automatic

Every time the code changes on `main` (for example, the team fixes a bug in a later run):
GitHub runs the tests → if they pass, Render deploys the new version → the orchestrator checks
`/health`. You don't have to do anything.

## Free plan limits (fine for a demo and for the paper)

- The app **sleeps after 15 minutes** without visitors. The next visit takes up to about a
  minute while it wakes up. Open it once a minute or two before a demo.
- The free **database is deleted 30 days after it is created** (1 GB maximum). Deploy within
  30 days of your demo/final runs. To keep it longer: upgrade the database in Render, or use a
  free Neon database (change `DATABASE_URL` to Neon's connection link).

## Optional: approve each production deploy yourself

Render deploys automatically after tests pass. To review before going live instead: in Render,
open the service → **Settings → Auto-Deploy → Off**, then press **Manual Deploy** when you're
happy.

## Troubleshooting

| Problem | What to do |
|---|---|
| Render build fails | Render → the service → **Events/Logs** shows the error. Start a fix run: `.\town new expense-fix ...`, or fix it by hand and `.\town log ...` |
| "Sign in with Google" shows an origin error | The exact Render address (with `https://`, no trailing slash) must be in Authorized JavaScript origins |
| The app shows an error after a while | Check the database hasn't expired (30-day free limit) |
