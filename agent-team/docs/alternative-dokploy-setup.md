# Alternative: your own server (Google Cloud) + Dokploy

> The team now deploys to **Render** by default (see `production-setup.md`). This guide is kept
> for later, if you want an always-on server of your own. Using it needs the devops agent's
> deployment standard in `templates/product-CLAUDE.md` switched back to Dokploy.

Until this is set up, runs deploy with Docker on your own PC (`--deploy docker`).

## How it works once set up

```
Agent team finishes a product
   -> creates a private GitHub repo and pushes the code
GitHub Actions (CI)        : builds the app and runs ALL tests on GitHub's machines
   -> tests fail? stop. Nothing is deployed.
GitHub Actions (CD)        : (optional: waits for your Approve click on GitHub)
   -> tells Dokploy "deploy now" (one web request with your API key)
Dokploy on your server     : pulls the code, builds the Docker containers, starts them,
                             gives the app an https:// address
GitHub Actions             : opens https://your-app/health -> must answer OK
```

After the first setup, every later change works the same way automatically:
merge to main -> tests -> deploy -> health check.

---

## Part 1: Create the server on Google Cloud (once, ~20 min)

1. Go to https://console.cloud.google.com and start the **free trial** ($300 credit for 90 days;
   a card is needed for verification). Start it only when you are ready for production runs.
2. Create a project, e.g. `agent-team`.
3. Menu -> **Compute Engine -> VM instances** -> *Enable API* (first time) -> **Create instance**:
   - Name: `dokploy`
   - Region: `asia-south1 (Mumbai)` (close to you)
   - Machine type: **e2-medium** (2 vCPU, 4 GB). `e2-small` (2 GB) is the minimum Dokploy accepts.
   - Boot disk -> Change -> **Ubuntu 24.04 LTS**, size **40 GB**
   - Firewall: tick **Allow HTTP traffic** and **Allow HTTPS traffic**
   - Create.
4. Give it a fixed address: **VPC network -> IP addresses -> Reserve external static IP**,
   attach it to `dokploy`. Write this IP down.
5. Open port 3000 for the Dokploy dashboard: **VPC network -> Firewall -> Create firewall rule**:
   targets *All instances*, source `0.0.0.0/0`, TCP port `3000`.

## Part 2: Install Dokploy (once, ~10 min)

1. In **VM instances**, click **SSH** next to `dokploy`. A terminal opens in your browser.
2. Run:
   ```
   curl -sSL https://dokploy.com/install.sh | sudo sh
   ```
3. Open `http://<your-IP>:3000` in your browser and create the admin account.
4. In Dokploy: **Settings -> Git -> GitHub** -> connect your GitHub account.
5. In Dokploy: **Settings -> Profile -> API/CLI** -> **Generate** an API key. Copy it.

## Part 3: A web address with HTTPS (once)

Google sign-in only works on `https://` addresses in production, so the app needs a name.

- Use a domain you own (a cheap `.in`/`.xyz` is fine) **or** a free dynamic-DNS subdomain
  (e.g. DuckDNS).
- Create a DNS **A record**, e.g. `expense.yourdomain.com` -> your server IP.
- Dokploy gets the HTTPS certificate automatically (Part 5, Domains).

## Part 4: Connect your PC to GitHub and fill in deploy.env (once)

1. Install the GitHub CLI from https://cli.github.com, then in PowerShell: `gh auth login`.
2. In `D:\agent-team`, copy `deploy.env.example` to `deploy.env` and fill in:
   ```
   DOKPLOY_URL=http://<your-IP>:3000
   DOKPLOY_API_KEY=<the key from Part 2>
   GOOGLE_CLIENT_ID=<from Google Cloud -> APIs & Services -> Credentials>
   DB_PASSWORD=<any long random text>
   JWT_SECRET=<another long random text>
   ```
   `deploy.env` never leaves your PC except into your own repo's GitHub secrets.

## Part 5: For each product (~10 min)

1. **Run the team with GitHub deployment:**
   ```
   .\town new expense --brief briefs\expense-tracker.md --github <your-github-name>/expense-tracker
   ```
   At the release step the team creates the private repo, copies `deploy.env` into its secrets
   and pushes the code. GitHub Actions runs all tests. The deploy step says *"skipped: Dokploy not
   configured yet"*. That is expected the first time.

2. **Tell Dokploy about the product:** in Dokploy -> **Create Project** (`expense`) ->
   **Create Service -> Compose**:
   - Provider: **GitHub**, repository `expense-tracker`, branch `main`,
     compose path `./docker-compose.yml`
   - **Auto Deploy: OFF.** Only GitHub Actions may deploy, and only after tests pass.
   - **Environment** tab: paste the variables from the product's `.env.example` with real
     values (DB password, JWT secret, Google Client ID...).
   - **Domains** tab: add `expense.yourdomain.com`, pick the frontend service and its port,
     enable **HTTPS (Let's Encrypt)**.
   - Copy the **compose ID**: the last part of this service's address in your browser bar.

3. **Give GitHub the last two values:**
   ```
   gh secret set DOKPLOY_COMPOSE_ID -R <your-github-name>/expense-tracker
   gh secret set PRODUCTION_URL -R <your-github-name>/expense-tracker
   ```
   (Each command asks you to paste the value. PRODUCTION_URL is `https://expense.yourdomain.com`.)

4. **Deploy:** GitHub -> your repo -> **Actions** -> the deploy workflow -> **Re-run**.
   It runs the tests, calls Dokploy, and checks `/health`. Open your https address: the app is
   live.

5. **Google sign-in:** Google Cloud -> APIs & Services -> Credentials -> your OAuth client ->
   add `https://expense.yourdomain.com` to **Authorized JavaScript origins**.

## Optional: your approval before every production deploy

GitHub repo -> **Settings -> Environments -> production -> Required reviewers -> add yourself**.
Each deploy then waits until you click **Approve** on GitHub (your approval point 3, on GitHub).

## Saving credit

The server costs credit while it runs. After your experiments and demo you can **Stop** the VM
in Compute Engine (the app goes offline). A reserved static IP still costs a little while the VM
is stopped, so release it when you are completely done.

## Other providers

The same steps work on any Ubuntu server with 2 GB+ RAM: AWS (t3.small/t3.medium), Azure
(student credit), Oracle Cloud Always Free (Ampere). Only Part 1 changes.
