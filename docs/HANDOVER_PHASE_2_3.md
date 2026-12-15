# Phase 2 and 3: handover and morning checklist

Built overnight on two stacked branches so each can be reviewed on its own:

| Branch | Contains | Merge order |
|---|---|---|
| `phase-2` | tenants, sign-in, roles, service entitlements, catalogue, payment methods, FAQs, audit log, operator dashboard | first |
| `phase-3` | WhatsApp channel: webhook, inbox/outbox worker, deterministic assistant, conversations API | second (it is based on `phase-2`) |

**Nothing has been merged, pushed to `main`, deployed or applied to the Supabase database.** The live site and
API are exactly as you left them. Everything below is what you do, in order, to switch it on.

## What was verified, and how
- API test suite: SQLite **and** real PostgreSQL with the least-privilege role and row-level security (CI now runs both).
- A live smoke test: API process as the limited database role, signed webhook, worker thread, reply built from real catalogue data.
- **Not verified:** anything against Meta's real servers (no credentials), the Supabase database (not touched), the dashboard
  in a real browser unless stated in the dashboard section below, and the Render free-plan behaviour of the inline worker.

## Local leftovers on this Mac
I installed PostgreSQL 16 with Homebrew for testing (`brew services stop postgresql@16` to stop it, `brew uninstall postgresql@16`
to remove it). It holds scratch databases only (`jasirihub_dev`, `jasirihub_test`, `jasirihub_scratch3`); Supabase was never touched.

## Morning steps

### 1. Review and merge `phase-2` (PR #16)
CI runs ruff, pytest on SQLite + PostgreSQL, a migration up/down check, the website and dashboard builds, and gitleaks.
`api`, `dashboard` and `website` are green. The `secrets` check is red on this PR only because an *earlier commit* once held a fake
sample password in a dashboard test (already removed from the code; see the PR comment). **Squash-merge** so the history on `main`
is clean. Then retarget PR #17 (`phase-3`) to `main`.

### 2. Apply the new database schema to Supabase (admin login, from `apps/api`)
```bash
alembic upgrade head                                    # adds tenants, users, catalogue, audit, RLS (0003-0004)
APP_DB_PASSWORD='<the existing limited-role password>' python scripts/provision_app_role.py
```
The provisioning step is required: it grants the API's limited role access to the new tables. If the role password
should change, set a new one here and update `DATABASE_URL` on Render.

### 3. Render settings
Render redeploys on merge. Then in the service's **Environment**:
- `SECRET_KEY` appears automatically (generated from `render.yaml`). **Without it sign-in returns 503.**
- Nothing else is needed for Phase 2.

### 4. Create your first business and owner
```bash
python -m app.cli create-tenant --name "Milo Salon" --slug milo
python -m app.cli create-owner --tenant milo --email you@example.com --name "Your Name"   # prints a one-time password
```
Sign in at `https://sheilabett.github.io/JasiriHub/dashboard/`, set a new password (min 12 characters), then add
products, payment methods and FAQs. Create a staff user and sign in as them to see the role limits.
To see service entitlements work: `python -m app.cli set-services --tenant milo --disable orders` and refresh.

### 5. Merge `phase-3` (PR #17) and connect WhatsApp (optional, needs Meta)
Follow [`WHATSAPP_SETUP.md`](WHATSAPP_SETUP.md). Merge `phase-3`, apply migrations `0005`-`0006` and re-run the provisioning script
(same commands as step 2), set `META_APP_SECRET` on Render, and copy the generated `META_VERIFY_TOKEN` into Meta's webhook screen.
The system stays in `dry_run` (replies recorded, not sent) until you set `WHATSAPP_SEND_MODE=live`.

## Decisions I made that you may want to change
- **Login tokens:** no custom domain, so a short-lived access token lives in memory and a rotating refresh token in browser local storage
  (cross-site cookies are blocked between GitHub Pages and Render). Weaker than cookies; revisit when you have a domain (spec 30).
- **Staff accounts:** owner-issued one-time temporary passwords; no invitation emails until a sending domain exists.
- **Owners are created only by you (CLI)**; owners cannot create other owners.
- **Money rules:** prices are stored with two decimals; stock changes only through a ledger; reservation/oversell protection is
  built for Phase 4 orders but orders themselves are not built yet.
- **Assistant:** deterministic only (no AI). It answers menu, products/prices/stock, delivery/pickup, payment methods and FAQs from the
  business's own records, in English and Swahili, hands over to a person when unsure, and honours STOP/START.
- **Free Render plan:** the inline worker only runs while the service is awake. Fine for testing; the real pilot needs an always-on instance.

## Known gaps (tracked in `PROJECT_TRACKER.md`)
- No live Meta test yet (P3-13); no message templates, so staff cannot reply after the 24-hour window (P3-09).
- Orders, stock reservation, owner order alerts and AI are Phase 4. Email invitations/verification wait for a domain.
- Tablet/accessibility audit deferred to Phase 5 acceptance testing.
- Admin database password rotation (P1-09) is still yours to do.
