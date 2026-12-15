# JasiriHub dashboard

The operator dashboard for JasiriHub tenants (shop owners and their staff): catalogue and stock, assistant FAQs,
payment methods, delivery zones, pickup locations, team and an activity log. React 18 + TypeScript + Vite, plain
CSS, hash routing (works on GitHub Pages with no server rewrites).

## Run it locally

```bash
cd apps/dashboard
cp .env.example .env.local        # VITE_API_BASE_URL=http://localhost:8000, VITE_BASE_PATH=/
npm ci
npm run dev                       # http://localhost:5174
```

The API must allow this origin: start it with `CORS_ORIGINS=http://localhost:5174`. A local API needs
PostgreSQL, a migrated database and `SECRET_KEY` (32+ characters); see the repository README. Create a tenant and
its owner with the platform CLI, then sign in with the one-time temporary password it prints:

```bash
cd apps/api
python -m app.cli create-tenant --name "Demo Shop" --slug demo-shop        # pilot services by default
python -m app.cli create-owner --tenant demo-shop --email you@demo.example.com --name "You"
```

(Use a real-looking domain such as `demo.example.com`; the reserved `.test` TLD is rejected.)

## Configuration

| Variable | Purpose |
|---|---|
| `VITE_API_BASE_URL` | Public base URL of the API, no trailing slash. **Unset = the dashboard shows a "not connected" screen**, never a sign-in form. |
| `VITE_BASE_PATH` | Path the site is served from. Default `/JasiriHub/dashboard/` (GitHub Pages project site); use `/` for local dev or a custom domain. |

Both are public build-time values. Never put a secret in a `VITE_` variable.

## Scripts

| Command | What it does |
|---|---|
| `npm run dev` | Dev server on port 5174 |
| `npm run build` | `tsc -b` (strict type-check) then `vite build` into `dist/` |
| `npm test` | Vitest unit and component tests (no network, no database) |
| `npm run preview` | Serve `dist/` locally on port 5174 |

CI should run: `npm ci && npm run build && npm test && npm audit --omit=dev --audit-level=high`.
The output to publish is `apps/dashboard/dist/`; with the default base it expects to be served at
`/JasiriHub/dashboard/` (for example by copying it into the website's published folder as `dashboard/`).

## Security model

There is no custom domain yet, so the dashboard (GitHub Pages) and the API (another site) are cross-site and
cookies cannot be used. Instead:

- The **access token** (15 minutes) lives **in memory only**. It is never written to storage, URLs, logs or error text.
- The **refresh token** is the only thing persisted, in `localStorage` (every access is wrapped in `try/catch`; if
  storage is blocked the session simply lasts for the current tab). Because any script on the page can read
  `localStorage`, the app uses no third-party scripts, no `dangerouslySetInnerHTML`, and React escapes all
  output. Moving to a custom domain with `HttpOnly` cookies would be a strict improvement and is planned.
- **Refresh is single-flight.** Concurrent 401s share one `POST /auth/refresh`; the original request is retried
  exactly once. The server rotates refresh tokens and treats reuse as theft (revoking the session family), so the
  client always stores the *new* token it receives and never replays an old one. If another browser tab rotated
  the token first, the client falls back to the stored token once before signing out.
- A refresh that is **rejected** (401/403) clears storage and returns to sign-in. A network failure or throttling
  (429/5xx) keeps the tokens and reports the problem instead of signing the person out.
- **Temporary passwords** (new team member, password reset) are shown once in a dismissible panel, held only in
  component state, never stored.
- The server is the real authority for permissions and enabled services. The UI hides what a person cannot use
  (read-only users see no edit controls, staff see no Team/Activity, a tenant only sees services it was granted)
  and still handles a 403 gracefully if the two ever disagree.
- Money is a decimal **string** everywhere ("2500.00"). It is displayed with text formatting and sent back
  unchanged; there is no floating-point arithmetic on amounts.
- API errors are RFC 9457 `application/problem+json`; the dashboard shows the server's `detail`, field errors next to
  fields, and the `request_id` in small print so support can trace a problem.

## Structure

```
src/api/        typed client (single-flight refresh), endpoint functions, problem+json parsing, types
src/auth/       session context (sign-in, MFA step, forced password change), refresh-token storage
src/components/ layout/navigation, form fields, dialogs, notices
src/pages/      one module per screen
src/permissions.ts   routes, navigation and capabilities per role and enabled service
src/__tests__/  unit, component and (opt-in) real-API tests
```

## Checking against a real API

`src/__tests__/real-api.integration.test.tsx` runs the real client, and renders the real screens, against a running
API. It is skipped unless `REAL_API_URL` is set, so it never runs in CI. **It creates data**: point it only at a
scratch database.

```bash
# Terminal 1: API on a scratch database (see the repository README), then create two tenants:
#   a full pilot tenant and one with `--services catalogue`, each with an owner.
# Terminal 2:
cd apps/dashboard
REAL_API_URL=http://localhost:8000 \
REAL_NEW_PASSWORD='<a long scratch password the test sets after the forced change>' \
REAL_OWNER_EMAIL=owner@demo.example.com REAL_OWNER_TEMP='<temporary password>' \
REAL_CAT_EMAIL=catowner@demo.example.com REAL_CAT_TEMP='<temporary password>' \
npx vitest run real-api
```

The API throttles sign-ins per IP (30 per 15 minutes by default); repeated runs against one API process can
trip it. Restart the API, or set `LOGIN_IP_LIMIT` higher on a local scratch server only.
