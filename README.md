# JasiriHub

**Dare to automate**

JasiriHub is a business automation project starting with WhatsApp customer enquiries and order capture for retail businesses. The initial pilot is a clothing shop. Each business will connect its **own WhatsApp Business number**; customer data and configuration will be isolated by tenant.

This repository currently contains the **Phase 1 foundation**. The website and API scaffold are present; authentication, tenant management, WhatsApp processing, orders and owner notifications are later-phase work and are not represented as completed features.

## Repository structure

```text
JasiriHub/
├── apps/
│   ├── api/                 # FastAPI service and tests
│   └── website/             # Public React + TypeScript website
├── docs/
│   └── TECHNICAL_SPEC.md    # Full architecture and five-phase plan
├── .github/workflows/       # Continuous integration
├── docker-compose.yml       # Local PostgreSQL
└── .env.example             # Local API configuration template
```

## Prerequisites

- Git
- Python 3.11 or newer
- Node.js 20 or newer (npm included)
- Docker Desktop (optional for Phase 1; required when database-backed work begins)

## 1. Clone the repository

```bash
git clone https://github.com/sheilabett/JasiriHub.git
cd JasiriHub
```

## 2. Run the website

```bash
cd apps/website
npm install
cp .env.example .env.local
npm run dev
```

Open the local URL printed by Vite, normally http://localhost:5173.

The website can run without contact details. Before publishing, edit `apps/website/.env.local`:

```dotenv
VITE_PUBLIC_WHATSAPP_NUMBER=2547XXXXXXXX
VITE_PUBLIC_CONTACT_EMAIL=your-business-email@example.com
VITE_API_BASE_URL=http://localhost:8000
VITE_BASE_PATH=/
```

With `VITE_API_BASE_URL` empty, the contact form shows a friendly "not available yet" message with direct contact details instead of submitting. For the published site, set the same three names as **repository variables** (Settings > Secrets and variables > Actions > Variables); the Pages workflow passes them to the build.

Use a real business-owned contact number and email. The WhatsApp value must contain digits only, including the country code. Do not put API secrets in Vite variables: `VITE_` values are public in the browser bundle.

## 3. Run the API

Open a second terminal at the repository root:

```bash
cp .env.example .env
cd apps/api
python -m venv .venv
```

Activate the virtual environment:

**macOS/Linux**
```bash
source .venv/bin/activate
```

**Windows PowerShell**
```powershell
.venv\Scripts\Activate.ps1
```

Install and start:

```bash
python -m pip install --upgrade pip
pip install -r requirements-dev.txt
uvicorn app.main:app --reload --port 8000
```

- API health: http://localhost:8000/health
- API documentation: http://localhost:8000/docs

- `/health` is liveness only. `/ready` checks the database (returns 503 if it is not configured or unreachable).
- `POST /api/v1/enquiries` receives the website's consultation form. It is validated, rate-limited per IP (5/hour per process), protected by a honeypot field and stored in the `enquiries` table.

### Database and enquiries

With PostgreSQL running (section 6) and `DATABASE_URL` set in `.env`:

```bash
cd apps/api
alembic upgrade head                 # create/upgrade tables
python -m app.cli list               # read enquiries (until the Phase 2 dashboard exists)
python -m app.cli mark <id> contacted
```

**Hosted database (Supabase):** the API runs as a limited role, `jasirihub_app`, which can only select, insert and update `enquiries`. Migrations use the admin login via `MIGRATION_DATABASE_URL`. After a migration adds a table the API needs, add it to `TABLES` in `apps/api/scripts/provision_app_role.py` and re-run:

```bash
cd apps/api
MIGRATION_DATABASE_URL='<admin url>' APP_DB_PASSWORD='<new strong password>' python scripts/provision_app_role.py
```

Tests never use a real database; they ignore `DATABASE_URL`.

Enquiries contain personal data (name, email, phone). Do not log or share them casually.

## 4. Run the tests

From `apps/api` with the virtual environment active:

```bash
python -m pytest -q
ruff check . && ruff format --check .
```

## 5. Build the website for deployment

From `apps/website`:

```bash
npm run build
npm run preview
```

The production build is written to `apps/website/dist/`.

## 6. Start local PostgreSQL (optional in Phase 1)

From the repository root, with Docker Desktop running:

```bash
docker compose up -d db
docker compose ps
```

Stop it with:

```bash
docker compose down
```

To remove the local database volume as well (this permanently deletes local database data):

```bash
docker compose down -v
```

## 7. Push this project to GitHub

If the GitHub repository is empty, from the repository root run:

```bash
git init
git add .
git status
git commit -m "Build JasiriHub Phase 1 foundation"
git branch -M main
git remote add origin https://github.com/sheilabett/JasiriHub.git
git push -u origin main
```

If `origin` already exists, do not add it again. Check it with `git remote -v`; if it points to the correct repository, run only:

```bash
git add .
git commit -m "Improve JasiriHub Phase 1 foundation"
git push -u origin main
```

GitHub authentication is handled by your configured Git credential manager or GitHub CLI. Never put a personal access token in the remote URL or commit it to the repository.

## 8. Deploy the API on Render (free plan)

The repository includes `render.yaml`. One-time setup:

1. In Render, choose **New > Blueprint**, connect `sheilabett/JasiriHub`, and approve the `jasirihub-api` service.
2. When prompted for `DATABASE_URL`, paste the **limited `jasirihub_app`** connection string (never the admin one).
3. After the first deploy, open `https://<your-service>.onrender.com/ready`; it should return `{"status":"ready","database":"ok"}`.
4. In GitHub, set the repository variable `VITE_API_BASE_URL` to that URL (no trailing slash), then re-run **Deploy website to GitHub Pages**.
5. Submit the website form and confirm the row appears (`python -m app.cli list`, or Supabase Table Editor).

**Enquiry email alerts:** create a free [Resend](https://resend.com) account using the email that should receive alerts, create an API key, and add it in Render (service > Environment) as `RESEND_API_KEY`. `NOTIFY_EMAIL_TO` is set in `render.yaml`. With no verified domain, Resend only delivers to the account owner's own address, which is what we need. Sending happens after the enquiry is saved, so an email failure never affects the visitor; failures appear in the Render logs as `enquiry email not sent/rejected` with the enquiry id only.

Free-plan notes: the service sleeps after about 15 idle minutes, so the first request can take up to a minute (the form tells visitors). This is fine for the website form but not for WhatsApp webhooks (Phase 3), which need an always-on paid instance. Migrations are run manually with the admin URL (`alembic upgrade head`).

## 9. Phase 2: tenants, sign-in and the catalogue

Roles, services and permissions: see [`docs/PERMISSIONS.md`](docs/PERMISSIONS.md).

**Platform administrator tasks** (you, with the admin database connection in `MIGRATION_DATABASE_URL`):

```bash
cd apps/api
python -m app.cli create-tenant --name "Milo Salon" --slug milo            # pilot services by default
python -m app.cli create-owner --tenant milo --email owner@example.com --name "Owner Name"
python -m app.cli set-services --tenant milo --enable catalogue,orders --disable whatsapp_ai
python -m app.cli list-tenants
```

`create-owner` prints a one-time temporary password; the owner must change it at first sign-in.

**Required settings** (see `.env.example`): `SECRET_KEY` (32+ characters; Render generates it from `render.yaml`),
plus the database URLs. Without `SECRET_KEY` the sign-in endpoints return 503.

**After pulling new migrations on a hosted database** run, in this order, with the admin URL:

```bash
alembic upgrade head
APP_DB_PASSWORD='<the limited role password>' python scripts/provision_app_role.py   # re-applies grants to new tables
```

**Tests.** `python -m pytest -q` runs on in-memory SQLite. To also run everything on real PostgreSQL with
row-level security as the least-privilege role, point `TEST_PG_ADMIN_URL` at a throwaway database whose
name contains `test` (it is wiped by the tests):

```bash
createdb jasirihub_test
TEST_PG_ADMIN_URL=postgresql+psycopg://$USER@localhost:5432/jasirihub_test python -m pytest -q
```

## 10. Phase 3: WhatsApp channel

Setup and acceptance steps: [`docs/WHATSAPP_SETUP.md`](docs/WHATSAPP_SETUP.md). The webhook is
`POST/GET /api/v1/webhooks/whatsapp`; the worker runs inside the API process when `WORKER_INLINE=true`
(or separately with `python -c "from app.whatsapp.worker import run_forever"`). Sends are recorded but not
delivered until `WHATSAPP_SEND_MODE=live`. Retention: `python -m app.cli purge-events --days 30`.

## Phase 1 exit criteria

- [ ] Website starts locally and is reviewed on desktop and mobile.
- [ ] Real business contact details are configured before public launch.
- [ ] API starts and `/health` returns HTTP 200.
- [ ] API tests pass.
- [ ] Website production build succeeds.
- [ ] GitHub Actions passes on the pushed commit.
- [ ] No `.env`, API key, Meta token or other secret is committed.

## Next phases

1. **Phase 1 — Foundation:** website, API shell, local tooling and CI.
2. **Phase 2 — Business platform:** users, tenant isolation, roles, business profile and clothing catalogue.
3. **Phase 3 — WhatsApp:** each tenant's own connected number, verified webhooks, durable messages and replies.
4. **Phase 4 — Orders:** product/size/colour selection, stock validation, order confirmation, human handover, WhatsApp and email alerts.
5. **Phase 5 — Production:** security, monitoring, recovery, pilot validation and SaaS readiness.

See [`docs/PROJECT_TRACKER.md`](docs/PROJECT_TRACKER.md) for the live delivery status, work items and acceptance evidence. See [`docs/TECHNICAL_SPEC.md`](docs/TECHNICAL_SPEC.md) for the detailed architecture, database model, API contracts and test strategy.
