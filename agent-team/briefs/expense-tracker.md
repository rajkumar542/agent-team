# Product brief: Daily Expense Tracker

## Idea
A web app where a person records what they spend each day and sees where their money goes.

## Users
- One kind of user: a person tracking their own spending.
- Every user sees **only their own** expenses, categories and budget. One user must never be
  able to read or change another user's data, even by changing an ID in a request.
- No admin users in version 1.

## Features (version 1)
1. **Sign in / sign up with Google.** A "Continue with Google" button opens Google's sign-in
   **popup**. The user picks their Google account and the popup closes. The same button
   creates the account the first time and signs in after that. No passwords in this app.
2. **Profile in the top bar.** Shows the user's Google name and picture, and a **Log out** button.
3. **Add an expense:** amount in ₹ (rupees, up to 2 decimals, must be greater than 0), category,
   date (defaults to today, cannot be in the future), and an optional note (up to 200 characters).
4. **Edit or delete** any of the user's expenses (delete asks for confirmation).
5. **Today screen:** today's expenses (newest first) and today's total.
6. **History:** all expenses, newest first, filtered by date range and/or category, with the
   total of the filtered list. Pages of 20.
7. **Categories:** every new user starts with Food, Transport, Shopping, Bills, Health,
   Entertainment and Other. Users can add their own categories and rename or delete the ones
   they added. A category that has expenses cannot be deleted.
8. **Monthly summary:** this month's total, spending per category as a chart, and the last 7
   days' daily totals as a chart.
9. **Monthly budget:** the user can set one monthly limit. The dashboard shows how much is used
   (for example "₹8,200 of ₹10,000 used") and a clear warning when spending goes over it.

## Not in version 1
Bank or UPI sync, receipt photos, multiple currencies, sharing with family, recurring
expenses, CSV export, a mobile app, email/password login.

## Screens
1. **Sign-in page:** app name, one line about what it does, the "Continue with Google" button.
2. **Dashboard** (home after sign-in): today's total and list, this month's total, budget bar,
   a button to add an expense.
3. **Add / Edit expense** (a form; can be a dialog).
4. **History** with filters.
5. **Summary** with the two charts.
6. **Settings:** categories and monthly budget.
The layout must work on a phone screen and on a laptop.

## Look and feel (colour palette — follow exactly)
A calm, earthy, natural look built on this palette:

| Name | Hex | Use it for |
|---|---|---|
| Straw | `#D9D28B` | Highlight surfaces: today's-total card, selected filter/chip, budget bar background |
| Sage | `#B2BD7E` | Soft accents: hover states, budget bar fill (under budget), first chart colour |
| Olive | `#8E9162` | Borders, dividers, icons, secondary (outlined) buttons, second chart colour |
| Moss | `#6A795D` | Primary colour: top bar, primary buttons, links, active navigation |

Supporting colours (needed for readability; keep them exactly as given):

| Name | Hex | Use it for |
|---|---|---|
| Paper | `#F8F6E8` | Page background |
| Ink | `#2B3326` | Main text and headings |
| Alert | `#A4452C` | Over-budget warning, delete buttons and errors only |

Readability rules (these pairs were checked against the WCAG AA contrast standard):
- On **Moss** or **Alert** backgrounds, text is **white** (`#FFFFFF`).
- On **Straw**, **Sage** and **Paper** backgrounds, text is **Ink** (`#2B3326`).
- Never put small text in Olive, Sage or Straw on a light background (too faint). Olive is for
  borders and icons.
- Never show a warning by colour alone. The over-budget warning also has an icon and text.
- Charts: use Moss, Olive, Sage and Straw first, then lighter/darker shades of them for extra
  categories. Always show labels or values, so the chart can be read without telling colours apart.
- Define the colours once as named theme variables (e.g. CSS custom properties) and use the
  names everywhere. No hex codes scattered through components.

## Main user flows
1. New user: open app → Continue with Google → popup → dashboard shows ₹0 and the default categories.
2. Add: dashboard → Add expense → ₹250, Food, today, "lunch" → it appears in today's list and the totals update.
3. Edit: change that expense to ₹300 → totals update. Delete it → it disappears.
4. History: filter last 7 days + Food → only matching expenses and their total.
5. Budget: set ₹1,000 → add expenses over ₹1,000 this month → over-budget warning appears.
6. Log out → back to the sign-in page. Data is still there after signing in again.
7. Privacy: user A's expenses never appear for user B, and B's requests for A's expense IDs fail.

## How Google sign-in must work
- The frontend uses **Google Identity Services** to show the official Google button and the popup.
- Google returns an **ID token** to the browser. The frontend sends it to the backend.
- The backend **verifies the ID token** (signature, issuer, expiry, and that the audience is our
  Google Client ID), then finds or creates the user (Google `sub` ID, email, name, picture).
- The backend then starts its **own session** (a secure, HttpOnly cookie or a short-lived JWT).
  Every API call except sign-in requires this session.
- The Google Client ID comes from the environment variable `GOOGLE_CLIENT_ID`. It is never
  hard-coded.
- **Test-only sign-in:** automated tests cannot use a real Google account. So when the backend
  runs with `AUTH_TEST_MODE=true`, an extra endpoint lets tests sign in as a fake user (e.g.
  `test-user-1@example.com`). This endpoint must **not exist** unless that variable is set, and
  `AUTH_TEST_MODE` must never be set in production.
- The design docs must state which local address (e.g. `http://localhost:5173`) has to be added
  to "Authorized JavaScript origins" in Google Cloud Console.

## Tech stack
- Frontend: React + TypeScript (Vite)
- Backend: Go, REST API with JSON
- Database: PostgreSQL, with migrations
- Authentication: Google Identity Services (popup) + backend session as described above
- Packaging: one Docker image (the Go server also serves the built React app) + Docker Compose
  with PostgreSQL for local use
- Tests: Go tests for the backend (including the privacy rule), React component tests,
  and one end-to-end browser test of flows 1–6 using the test-only sign-in

## Deployment
- Local: the whole app starts with `docker compose up`, using a `.env` file (`.env.example` lists every variable).
- Production: **Render** (free plan), using a `render.yaml` Blueprint with one web service and a
  free PostgreSQL database. Render deploys automatically after the GitHub CI checks pass
  (follow the deployment standard in `CLAUDE.md`).
- Because Render's free plan sleeps when idle, the first page load after a quiet period may take
  up to a minute. Show a friendly loading state instead of an error while the server wakes up.
- Needed settings: `DATABASE_URL` (or DB host/user/password/name), `GOOGLE_CLIENT_ID`,
  `SESSION_SECRET` (or `JWT_SECRET`), `APP_URL`, and `AUTH_TEST_MODE` for tests only.

## Done means
- Every feature and main user flow above works end to end.
- All automated tests pass, including the privacy test and the end-to-end test.
- One user can never see or change another user's data.
- The whole app starts with one `docker compose up`, and `GET /health` answers OK.
- No secrets in the code. `.env.example` documents every setting.
- The CI pipeline runs all tests on every push, and `render.yaml` deploys to Render only after
  those checks pass.
