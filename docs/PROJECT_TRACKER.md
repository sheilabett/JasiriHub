# JasiriHub Project Tracker

**Tracker version:** 1.8  
**Updated:** 15 December 2026  
**Pilot:** One Kenyan clothing retailer  
**Delivery approach:** Managed pilot first; productise repeatable workflows into SaaS.

This is the source-of-truth delivery tracker. Update status only when work and acceptance evidence exist in the repository or have been verified in the pilot.

## Status definitions
- **Done** — implemented and acceptance evidence recorded.
- **In progress** — implementation has started but acceptance is incomplete.
- **Ready** — scoped and ready to start.
- **Blocked** — cannot proceed until a dependency or decision is resolved.
- **Not started** — planned, no implementation yet.

## Product boundary and current decisions
1. Each business connects its own WhatsApp Business number; JasiriHub does not use one shared customer-facing number.
2. Reuse Meta's WhatsApp catalogue, product messages and cart/shopping capabilities where suitable. Do not rebuild catalogue browsing or a basic cart as a paid JasiriHub feature.
3. JasiriHub's differentiating layer is business automation: accurate stock/variant checks, FAQ and enquiry handling, structured order workflows, staff handover, owner/staff alerts, order tracking and operational reporting.
4. Inventory/variant records still need a trusted source of truth. Phase 2 must decide whether to sync/import Meta catalogue data, maintain inventory in JasiriHub and link products, or use a hybrid. Catalogue display data is not automatically proof of live stock.
5. AI is optional and advisory. Deterministic application logic owns stock, price, totals, permissions and order state.
6. Owner/staff alerts require verified destinations and consent. WhatsApp template, service-window and pricing rules apply; email is not a policy workaround.
7. Start with low-cost infrastructure and measure provider/AI costs before committing to paid services.

## Current baseline
| Area | Status | Evidence / notes |
|---|---|---|
| GitHub repository and main branch | Done | https://github.com/sheilabett/JasiriHub |
| Public React + TypeScript + Vite website scaffold | Done | apps/website; contact values are environment-configured |
| FastAPI service scaffold and liveness endpoint | Done | apps/api/app/main.py; /health is liveness-only |
| API test scaffold | Done | apps/api/tests/test_health.py; previous local run reported 2 passing tests; rerun before release |
| Local PostgreSQL Compose configuration | Done | docker-compose.yml; database integration is not implemented |
| GitHub Actions workflow definition | Done | .github/workflows/ci.yml; current run status still needs checking |
| Technical specification | Done | docs/TECHNICAL_SPEC.md |
| Website local review and production build | In progress | Verify install, responsive layout and npm run build |
| Real public contact details | Blocked | Business-owned WhatsApp number and contact email not yet configured |
| Production deployment | Not started | No deployment evidence recorded |
| Tenant/auth/catalogue/order/WhatsApp features | Not started | Phase 2 onward; not part of current scaffold |

**Important:** This repository contains an engineering foundation, not a working WhatsApp automation product. Do not describe live WhatsApp, AI replies, order processing, stock sync, notifications, authentication or a production dashboard as implemented.

## Phase 1 — Foundation and public presence
**Phase status: In progress — scaffold exists; exit criteria not yet evidenced.**

| ID | Work item | Status | Acceptance evidence / next action |
|---|---|---|---|
| P1-01 | React website scaffold and landing page | Done | Live at https://sheilabett.github.io/JasiriHub/; desktop/mobile review still open under P1-08 |
| P1-02 | Configure public contact details | Done | WhatsApp number and email set as GitHub repo variables (not in code) and present in the live bundle (verified 15 Dec 2026) |
| P1-03 | FastAPI app and liveness endpoint | Done | /health returns 200 locally and on production (Render); /ready checks the database |
| P1-04 | API automated tests | Done | pytest: 16 passing; runs in CI on every push |
| P1-05 | Local PostgreSQL Compose service | In progress | Compose file written but never run (Docker not installed). Supabase is the working database; decide whether to verify or drop local Compose |
| P1-06 | GitHub Actions CI workflow | Done | CI green on main after dependency updates (15 Dec 2026): ruff, pytest, Postgres migration up/down/up, npm ci build, npm audit, gitleaks |
| P1-07 | Website production build | Done | `npm run build` succeeds locally and in CI |
| P1-08 | Responsive/content review | Done | 15 Dec 2026, owner review: phone accessible; form submit from phone worked; desktop fine. Tablet width and a systematic link/accessibility audit not performed (carry to Phase 5 UAT) |
| P1-09 | Secret/repository hygiene | In progress | Gitleaks passes in CI; no .env tracked. Open: rotate admin DB password (printed in a session) and delete stray DB_PASSWORD line from local .env |
| P1-10 | Deploy public website | Done | Website deployed to GitHub Pages; redeploy verified after Actions upgrades; live form uses the Render API |
| P1-11 | Commit npm lockfile; CI uses `npm ci`; add lint/type checks, dependency and secret scanning | Done | Lockfile, `npm ci`, ruff, audit, gitleaks, Dependabot live. 8 safe Dependabot PRs merged (Actions, email-validator, pydantic-settings, ruff); CI and deploy green afterwards |
| P1-12 | Pass contact variables to Pages deploy; replace alert fallback on contact form | Done | Repo variables feed the Pages build; form posts to https://jasirihub-api.onrender.com with fallback and slow-start message; write path tested end to end |
| P1-13 | Reconcile website scope with docs (services, demonstrations, client-area page) | Done | Client-area page says coming soon; service wording kept as written by owner decision |
| P1-14 | New-enquiry email alert to owner (Resend) | Done | Live test passed 15 Dec 2026: enquiry on production API emailed to owner; test row deleted |

**Held Dependabot updates (review individually, majors may break):** SQLAlchemy 2.1 (#8), FastAPI >=0.168 (#14), Vite 5→8 (#6), @vitejs/plugin-react 4→6 (#11), React/React-DOM (#13, #10), TypeScript 5→7 (#15).

**Remaining before Phase 1 can close:** P1-09 admin database password rotation (owner). P1-05 local Compose is optional. Tablet and accessibility audit deferred to Phase 5 acceptance testing.

**Phase 1 exit gate:** API tests pass; website build succeeds; local API and website run; responsive review is recorded; CI passes; no secrets are tracked. Deployment is separate and requires approval after public contact details are ready.

## Phase 2 — Tenant and business platform
**Phase status: Not started.**

| ID | Work item | Status | Acceptance criteria |
|---|---|---|---|
| P2-01 | Confirm pilot workflow and shop policies | In progress | Bilingual questionnaire drafted (docs/PILOT_QUESTIONNAIRE.md); done when the shop owner's answers are recorded and loaded into the catalogue, payment methods, delivery zones and FAQs |
| P2-02 | Decide catalogue/inventory source of truth | Done | Decided 15 Dec 2026: JasiriHub owns stock and price; products optionally link to a Meta catalogue item (spec 19) |
| P2-03 | SQLAlchemy models and Alembic migrations | Done (branch phase-2) | Models + Alembic migrations 0003/0004; up/down tested on real PostgreSQL and in CI |
| P2-04 | Tenant, user and membership model | Done (branch phase-2) | Tenants, users, memberships, per-tenant service entitlements |
| P2-05 | Authentication and session lifecycle | Done (branch phase-2) | Argon2id, JWT + rotating refresh with reuse detection, lockout, throttling, forced password change, TOTP MFA (tests) |
| P2-06 | Server-side role/tenant authorization | Done (branch phase-2) | Role matrix + cross-tenant tests pass on SQLite and PostgreSQL; DB-level RLS tests pass |
| P2-07 | Product and variant inventory model | Done (branch phase-2) | Products/variants, ledgered stock, server-validated price/stock; concurrent oversell test passes on PostgreSQL |
| P2-08 | Audit trail and business profile | Done (branch phase-2) | Append-only audit log; business profile endpoint; price/stock/role/payout changes audited |
| P2-09 | Minimal operator dashboard | Done (branch phase-2), needs owner browser check | apps/dashboard: sign-in/MFA/forced password change, services- and role-aware navigation, catalogue+stock, payment methods, FAQs, zones, locations, profile, team, activity, security. 34 unit/component tests + 10 real-API integration checks pass; built and combined into the Pages artifact. NOT yet seen in a real browser (no browser tool available): owner to check layout at phone/desktop widths |
| P2-20 | Role-based user provisioning (platform admin → owner → staff/read-only) | Done (branch phase-2) | docs/PERMISSIONS.md; tests |
| P2-21 | Per-tenant service entitlements (tenant sees only granted services) | Done (branch phase-2) | tests; CLI set-services; spec 30 |
| P2-10 | Confirm Proposed decisions: payments (spec 18), inventory ownership (19), Meta route (20), languages (22) | Done | Decided 15 Dec 2026: tenant-configurable payment methods with staff confirmation, STK push later (18); JasiriHub-owned stock (19); manual Meta onboarding for pilot, Embedded Signup before a second tenant (20); English and Swahili (22) |
| P2-11 | Stock ledger, reservation, order sequences, delivery zones (spec 19) | Not started | Concurrency tests prove no oversell; reservation expiry job idempotent |
| P2-12 | MFA, email verification, invitations, password reset, session reuse detection (spec 25) | Done (branch phase-2) | MFA, forced temp-password change, owner-issued temp passwords, session reuse detection; email verification/invites deferred until a sending domain exists |
| P2-13 | Row-level security and tenant-context tests against RLS-enabled DB (spec 25) | Done (branch phase-2) | RLS on all tenant-data tables; app role non-owner, no BYPASSRLS; tests in test_database_security.py |
| P2-14 | API conventions: errors, pagination, idempotency, rate limits, OpenAPI in CI (spec 26) | Done (branch phase-2) | Problem-details errors with request IDs, cursor pagination, rate limits; OpenAPI served at /docs. Idempotency keys deferred to Phase 4 (orders) |
| P2-15 | FAQ, business settings and bilingual content model (spec 22, 27.1) | Done (branch phase-2) | FAQs in English/Swahili; business profile with default language |
| P2-16 | Staging environment, deployment pipeline, rollback rehearsal, ADR for host/region (spec 24) | Not started | Staging deploys from main; rollback rehearsed |
| P2-17 | Draft ToS, privacy policy, DPA; confirm controller/processor and ODPC position with counsel (spec 21) | Ready | Documents reviewed by counsel before pilot data is processed |
| P2-18 | Confirm NFR targets with pilot shop and budget (spec 17) | Ready | NFR table marked Decided |
| P2-19 | Tenant payment methods: model, owner-only audited CRUD, bilingual instructions, payout-change alerts (spec 18.1, PAY-04/05) | Done (branch phase-2) | Tenant payment methods: per-type validation, bilingual instructions, owner-only, audited, payout-change alert to platform admin |
| P2-20 | Platform-admin web console: separate identity, mandatory MFA, dedicated DB role, business/owner/service management, audit (spec 31) | Done (branch admin-console) | 338 API tests on SQLite and Postgres incl. role-confinement tests; 60 dashboard tests; real-client-to-real-API run on scratch Postgres. Not yet enabled in production: needs migration 0007, role provisioning and PLATFORM_DATABASE_URL (docs/PLATFORM_CONSOLE.md) |

## Phase 3 — WhatsApp channel
**Phase status: Not started.**

| ID | Work item | Status | Acceptance criteria |
|---|---|---|---|
| P3-01 | Verify current Meta onboarding route | Done | Route decided (manual pilot); step-by-step guide in docs/WHATSAPP_SETUP.md. Live Meta verification still pending (P3-13) |
| P3-02 | Tenant-specific WhatsApp connection | Done (branch phase-3) | Owner connects own number; token encrypted, never returned; one number maps to one tenant; disconnect |
| P3-03 | Secure webhook verification/signature validation | Done (branch phase-3) | GET handshake + HMAC-SHA256 over raw bytes, constant-time; forged/tampered/missing rejected; tests |
| P3-04 | Map verified phone_number_id to tenant | Done (branch phase-3) | phone_number_id -> tenant only via our own mapping; unknown numbers stored as ignored; routing tests with two tenants |
| P3-05 | Durable inbound event inbox and deduplication | Done (branch phase-3) | Durable inbox, unique (provider, event id), duplicate deliveries produce one side effect; leases, backoff, parking; two-worker concurrency test on PostgreSQL |
| P3-06 | Conversation, customer and message persistence | Done (branch phase-3) | customers, conversations, messages, state; RLS on all four; ordering per number |
| P3-07 | Outbound messaging adapter and delivery status | Done (branch phase-3) | Outbox + Meta Cloud adapter with error classification; delivery statuses (never move backwards); dry-run default; bounded retry then parked |
| P3-08 | Deterministic FAQ/menu and human fallback | Done (branch phase-3) | Deterministic English/Swahili menu, FAQ, catalogue, delivery, payment answers from tenant data; entitlements respected; STOP/START; handover; works with no AI |
| P3-09 | Message template lifecycle (needed outside the 24h window) | Not started | Spec 20; staff are currently told the window has closed |
| P3-10 | Delivery status webhooks, opt-out handling, unsupported types | Done (branch phase-3) | Covered by P3-05/07/08 tests |
| P3-11 | Worker leasing, ordering, parked-event handling | Done (branch phase-3) | Tests; operator replay/inspection UI still open |
| P3-12 | Token encryption, rotation, expiry alerts, number quality monitoring | In progress | Encryption done; rotation reminders and quality/limit monitoring not built |
| P3-13 | Live end-to-end test with a real Meta test number | Not started | Needs Meta credentials; follow docs/WHATSAPP_SETUP.md; then set WHATSAPP_SEND_MODE=live |
| P3-14 | Dashboard screens: Conversations (thread, take over, reply) and WhatsApp number connection | Done (branch phase-3) | 8 component tests; hides entirely for tenants without the whatsapp_ai service; not yet seen in a real browser |
| P3-09 | Message template lifecycle and service-window enforcement (spec 20) | Not started | Out-of-window send blocked without approved template |
| P3-10 | Delivery status webhooks, opt-out handling, unsupported message types (spec 20, 22) | Not started | Statuses persisted; STOP respected; media gets polite handover reply |
| P3-11 | Worker leasing, per-conversation ordering, parked-event inspection and replay (spec 27.2) | Not started | Failure and duplicate tests pass |
| P3-12 | Token encryption, rotation and expiry alerts; number quality and limit monitoring (spec 20) | Not started | Revocation raises operator alert before sends fail |

## Phase 4 — Enquiry-to-order automation
**Phase status: Not started.**

| ID | Work item | Status | Acceptance criteria |
|---|---|---|---|
| P4-01 | Product enquiry and variant lookup | Not started | Replies use trusted product/size/colour data |
| P4-02 | Customer details and fulfilment capture | Not started | Required details validated |
| P4-03 | Order draft and explicit customer confirmation | Not started | No confirmed order without customer confirmation |
| P4-04 | Transactional stock reservation and price calculation | Not started | Concurrent orders cannot oversell; server calculates totals |
| P4-05 | Owner/staff recipient verification and consent | Not started | Only verified, opted-in recipients enabled |
| P4-06 | WhatsApp and email order alerts | Not started | Provider policy/template/service-window rules respected; attempts/status recorded |
| P4-07 | Order status and human handover | Not started | Staff can take over; valid state transitions audited |
| P4-08 | Optional AI intent extraction | Not started | Structured output only; invalid/low-confidence output cannot mutate business state |
| P4-09 | End-to-end retail pilot tests | Not started | Enquiry → stock check → customer confirmation → order → owner alert |
| P4-10 | Payment method/status recording and staff confirmation (spec 18) | Not started | Order payment fields and statuses; customer-reported reference; staff confirmation; reference-reuse flag; no 'paid' wording before confirmed (PAY-01, 02, 06, 07) |
| P4-11 | Staff reply from dashboard and handover release (spec 26.1) | Done (branch phase-3, built early) | Staff can take over, reply (24h window enforced, opt-out respected) and hand back to the assistant, in the API and the dashboard Conversations screen; tests pass |
| P4-12 | AI safeguards: prompt-injection tests, cost caps, evaluation set (≥100 examples), provider data terms (spec 23, 21.10) | Not started | Accuracy threshold met or AI stays disabled |
| P4-13 | Abuse and fraud controls (spec 27.4) | Not started | Rate limits and approval rules tested |

## Phase 5 — Pilot hardening and SaaS readiness
**Phase status: Not started.**

| ID | Work item | Status | Acceptance criteria |
|---|---|---|---|
| P5-01 | Security and privacy review | Not started | Tenant isolation, consent, retention and data deletion reviewed |
| P5-02 | Monitoring, logging and operational runbooks | Not started | Failures observable; sensitive data redacted |
| P5-03 | Backup and restore test | Not started | Successful restore demonstrated |
| P5-04 | Load, resilience and recovery tests | Not started | Agreed performance and recovery targets met |
| P5-05 | Pilot onboarding and user acceptance | Not started | Shop owner signs off core workflows |
| P5-06 | Per-tenant usage and cost metering | Not started | WhatsApp, email, hosting and AI cost per tenant measurable |
| P5-07 | SaaS packaging and pricing validation | Not started | Pricing tested against actual pilot value and operating costs |
| P5-08 | Meta business verification, Tech Provider status and Embedded Signup before second tenant (spec 20) | Not started | Second tenant onboarded without manual Meta setup |
| P5-09 | Data subject request, retention and tenant offboarding procedures (spec 21, 27.3) | Not started | Export and erasure demonstrated |
| P5-10 | Incident response, support process and status communication (spec 24) | Not started | Runbooks exercised once |
| P5-11 | Penetration test or independent security review before launch | Not started | No unresolved critical/high findings |
| P5-12 | Pilot pricing hypothesis and per-order cost report (spec 27.5) | Not started | Cost per conversation and order measurable |

## Immediate next actions
0. Confirm the **Proposed** decisions in spec 17–22 (P2-10, P2-17, P2-18) — they change the data model.
1. Complete Phase 1 verification: API tests, website build, responsive review, CI and secret scan.
2. Define the clothing-shop pilot workflow and operating policies.
3. Decide catalogue/inventory source of truth before building product CRUD.
4. Then begin tenant/authentication and catalogue/inventory implementation.

## Working agreement
- Keep this file current in every meaningful implementation PR.
- Link code changes and test evidence to tracker IDs (for example, P2-07).
- Never mark work Done based only on a plan, mockup or unverified claim.
- Prefer small vertical slices with tests over implementing every layer at once.
- Reassess scope and operating cost before adding paid infrastructure or AI services.