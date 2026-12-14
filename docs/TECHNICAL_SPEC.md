# JasiriHub — Technical Specification & Engineering Blueprint

**Version:** 0.1.0  
**Date:** 14 December 2026  
**Product direction:** Hybrid automation consultancy → repeatable SaaS  
**Initial product:** WhatsApp customer enquiry and order automation  
**Initial market:** Kenyan SMEs; first pilot is a retail/clothing business. Default currency KES and timezone Africa/Nairobi. Each tenant connects its own WhatsApp Business number. Owner/staff alerts use configured WhatsApp and email destinations, subject to provider policy and consent.

## 1. Executive summary

JasiriHub helps small businesses reduce manual customer-service and operational work. The first solution receives WhatsApp enquiries, answers approved FAQs, uses the business's existing Meta catalogue where suitable, validates live stock and variant availability against a trusted inventory source, captures structured orders, confirms details and alerts the business owner or staff. JasiriHub complements WhatsApp's catalogue and shopping features; it does not aim to recreate basic catalogue browsing or cart functionality.

Start as a **modular monolith** with clear module boundaries. Design for multiple tenants from the beginning so business data, users, WhatsApp numbers, integrations and settings remain isolated. Operate the first pilot as a managed service; productise repeatable capabilities later.

### Product principles
1. Business rules are deterministic and enforced by application code.
2. AI may classify intent and extract entities; it cannot set prices, invent stock, approve refunds or directly mutate business data.
3. External providers sit behind adapters.
4. Webhook processing is verified, idempotent, durable and observable.
5. Tenant isolation is a release-blocking security property.
6. Use the simplest infrastructure that meets reliability needs.
7. No production launch until privacy, consent, support and recovery processes are documented.

## 2. Goals and non-goals

### Goals
- Receive WhatsApp messages through the official Meta WhatsApp Business Platform; each tenant connects its own number.
- Answer configured FAQs and product questions using approved business data and, where suitable, the tenant's existing Meta catalogue.
- Capture structured order details and request customer confirmation.
- Persist conversations, messages and orders.
- Alert configured owner/staff recipients about confirmed orders and human-handover requests.
- Support multiple tenants with strict data isolation.
- Provide a foundation for later invoice reminders, M-PESA reconciliation and other automation modules.

### Initial non-goals
- Native mobile apps; autonomous payment/refund execution; AI-generated prices, stock or delivery promises; full accounting/ERP; microservices/Kubernetes; bulk marketing; additional channels before WhatsApp is stable.

## 3. Users and roles

| Role | Capabilities |
|---|---|
| Platform administrator | Provision tenants and platform configuration |
| Business owner | Manage profile, WhatsApp account, catalogue, orders, staff and settings |
| Business staff | View conversations/orders and perform permitted actions |
| Read-only user | View allowed business data |
| Customer | Message the business on WhatsApp; no platform login |

Authorization is enforced server-side on every protected request. Hiding UI controls is not authorization.

## 4. System architecture

### 4.1 Logical architecture

```mermaid
flowchart TB
  Customer[Customer on WhatsApp] --> Meta[Meta WhatsApp Cloud API]
  Meta --> Webhook[FastAPI Webhook API]
  Webhook --> Verify[Signature + tenant resolution]
  Verify --> Inbox[(Webhook inbox / PostgreSQL)]
  Inbox --> Worker[Background worker]
  Worker --> Conversation[Conversation state service]
  Conversation --> Intent[Intent extraction adapter]
  Intent --> Rules[Deterministic business rules]
  Rules --> Catalogue[Catalogue service]
  Rules --> Orders[Order service]
  Catalogue --> DB[(PostgreSQL)]
  Orders --> DB
  Worker --> Outbox[(Transactional outbox)]
  Outbox --> Sender[Notification / WhatsApp sender]
  Sender --> Meta
  Sender --> Owner[Business owner / staff]
  Admin[Business operator UI] --> API[FastAPI REST API]
  API --> DB
```

### 4.2 Runtime components
- **Public website:** React + TypeScript + Vite; marketing and lead/contact routes.
- **Operator application:** React dashboard after the core WhatsApp flow works.
- **API:** FastAPI; identity, tenant context, business APIs and webhooks.
- **Domain modules:** tenants, identity, customers, messaging, conversations, catalogue, orders, notifications and audit.
- **Adapters:** Meta WhatsApp Cloud API, LLM provider and email provider.
- **Persistence:** PostgreSQL, SQLAlchemy ORM and Alembic migrations.
- **Background processing:** PostgreSQL-backed inbox/outbox worker initially. Add Redis/Celery only when measured throughput or scheduling requires it.
- **Observability:** structured logs, correlation IDs, health checks, error monitoring and operational dashboards.

### 4.3 Inbound message lifecycle
1. Customer sends a message to the business number.
2. Meta posts an event to the HTTPS webhook.
3. API validates the Meta signature against the raw request body.
4. API maps the receiving WhatsApp business number to exactly one tenant.
5. API stores the event under a unique provider event/message ID and acknowledges quickly.
6. Worker loads conversation state and determines the allowed next action.
7. Intent adapter extracts structured intent/entities where needed.
8. Domain services validate against catalogue, policy, stock and order state.
9. Response is written to the outbox in the same transaction as state changes.
10. Sender calls Meta and records provider response/status.
11. Failures retry with bounded exponential backoff; poison events are parked for investigation.

### 4.4 Tenant-specific WhatsApp and owner alerts
- Each tenant onboards its own Meta WhatsApp Business Account/phone number through a supported Meta flow. Never accept a phone-number-to-tenant mapping from an unauthenticated client.
- A verified `phone_number_id` maps inbound webhooks to one tenant. Disconnect/revocation disables outbound sends and raises an operator-visible state.
- Owner/staff alert recipients are separate tenant configuration. Verify the recipient and record required consent/opt-in before sending.
- WhatsApp alerts must obey Meta templates and customer-service-window rules. An owner notification is still a WhatsApp business message and may require an approved template. Email is not a workaround for WhatsApp policy.
- Do not assume either channel is free. Meter WhatsApp messages/conversations, email usage and retries per tenant.

### 4.5 Architectural decisions
- Modular monolith rather than microservices.
- PostgreSQL is the source of truth.
- Inbox/outbox pattern for durable event handling.
- Provider adapters prevent vendor payloads leaking into domain code.
- Deterministic FAQ/menu/order flows continue if AI is unavailable.
- Store money as `NUMERIC(12,2)` or integer minor units, never binary floating point.
- Store timestamps in UTC; render in tenant timezone.

## 5. Technology decisions

| Layer | Initial choice | Reason |
|---|---|---|
| Marketing website | React, TypeScript, Vite | Static hosting and fast iteration |
| Operator UI | React, TypeScript | Reuse frontend conventions |
| API | Python, FastAPI, Pydantic | Validation and Python ecosystem |
| ORM/migrations | SQLAlchemy 2, Alembic | Explicit schema evolution |
| Database | PostgreSQL 16+ | Transactions, constraints, JSONB, RLS |
| Worker | Python + PostgreSQL outbox | Avoid extra infrastructure initially |
| Messaging | Official Meta WhatsApp Cloud API | Supported business integration |
| AI | Provider-agnostic structured extraction | Avoid model lock-in |
| Tests | Pytest, HTTPX, Playwright, k6 | Unit, API, browser and load coverage |
| CI | GitHub Actions | Automated quality gates |
| Website hosting | Cloudflare Pages or equivalent | Static hosting |
| API hosting | Managed Python/container host | HTTPS, worker and secret support |
| Local services | Docker Compose | Reproducible PostgreSQL |

Pin dependencies and update through reviewed pull requests. Validate current Meta onboarding, pricing, template rules and service windows before production messaging.

## 6. Data model

Every tenant-owned record carries `tenant_id`. Tenant context comes from an authenticated session or verified integration mapping—not an untrusted client-supplied tenant ID.

### 6.1 Core entities

| Table | Purpose | Key fields |
|---|---|---|
| tenants | Business account | id, name, slug, status, currency, timezone |
| users | Platform identity | id, email, password_hash, status |
| tenant_users | Membership and role | tenant_id, user_id, role, status |
| whatsapp_accounts | Connected business numbers | tenant_id, phone_number_id, display_number, secret reference, connection_status |
| notification_recipients | Owner/staff destinations | tenant_id, user_id, channel, destination, verified_at, opt_in_at, enabled |
| customers | WhatsApp customers | tenant_id, phone_e164, display_name, opt_in_at |
| products | Catalogue parent | tenant_id, sku, name, description, active |
| product_variants | Sellable variant | tenant_id, product_id, SKU, size, colour, style, price, stock_qty |
| conversations | Customer thread | tenant_id, customer_id, channel, status, last_message_at |
| messages | Inbound/outbound messages | tenant_id, conversation_id, provider_message_id, direction, payload, status |
| orders | Customer orders | tenant_id, customer_id, order_number, status, subtotal, delivery_fee, total |
| order_items | Immutable order line snapshot | tenant_id, order_id, variant_id, product_name, variant_label, quantity, unit_price |
| webhook_events | Inbound provider events | provider, provider_event_id, payload, status, attempts |
| outbox_events | Durable outbound jobs | event_type, payload, status, attempts, next_attempt_at |
| audit_logs | Sensitive action history | tenant_id, actor_id, action, entity_type, entity_id |
| conversation_state | Workflow state | tenant_id, conversation_id, state, context_json, expires_at |

### 6.2 Integrity and security requirements
- Unique `(tenant_id, phone_e164)` for customers; unique `(tenant_id, sku)` where SKU exists.
- Unique `(provider, provider_event_id)` for webhook deduplication.
- Unique `(tenant_id, order_number)` for orders.
- Active WhatsApp `phone_number_id` maps to exactly one tenant.
- Composite foreign keys include `tenant_id` where practical.
- Transactions protect order creation and stock reservation; lock variant rows or use guarded atomic updates.
- Snapshot product name, variant and price into order items.
- Index tenant-scoped listings and common filters.
- Define retention/deletion rules for customer messages and personal data.
- Store access tokens in a secret manager or encrypted secret store, not plaintext business tables.

### 6.3 Catalogue and clothing inventory boundary
WhatsApp/Meta already provides customer-facing catalogue display and shopping capabilities. JasiriHub should reuse Meta catalogue/product messaging and cart features where suitable rather than rebuilding them as a competing catalogue experience. Before implementing product CRUD, decide how the pilot will map Meta catalogue items to trusted inventory records (for example, Meta catalogue sync/import plus JasiriHub stock, or a linked external inventory source). Avoid forcing the shop to maintain duplicate product descriptions and images.

A catalogue listing is not proof of live stock. The trusted inventory source must own availability, price validation and stock movements. Variants represent sellable stock combinations (for example, black jeans / size 32). Support size, colour, fit/style, SKU/barcode and variant-specific stock. Tenants can configure size labels. Order lines snapshot the selected product, variant and price.

### 6.4 Order state machine
`draft → awaiting_confirmation → confirmed → processing → ready → completed`

Alternative terminal states: `cancelled`, `rejected`. Validate transitions in a domain service and record actor/reason. Customer input must not jump directly from draft to completed.

## 7. API outline

Base path: `/api/v1`

| Method | Path | Purpose | Phase |
|---|---|---|---|
| GET | `/health` | Liveness | 1 |
| POST | `/auth/login` | Authenticate | 2 |
| POST | `/auth/refresh` | Rotate refresh session | 2 |
| POST | `/auth/logout` | Revoke session | 2 |
| GET/PATCH | `/business/profile` | Business profile | 2 |
| GET/POST | `/business/whatsapp-accounts` | Connect tenant number | 3 |
| GET/POST/PATCH | `/business/notification-recipients` | Configure alert destinations | 4 |
| GET/POST | `/products` | Catalogue list/create | 2 |
| GET/PATCH/DELETE | `/products/{product_id}` | Product management | 2 |
| GET | `/conversations` | List conversations | 3 |
| GET | `/conversations/{id}/messages` | Conversation history | 3 |
| GET | `/webhooks/whatsapp` | Meta verification | 3 |
| POST | `/webhooks/whatsapp` | Receive Meta events | 3 |
| GET/POST | `/orders` | List/create orders | 4 |
| GET | `/orders/{id}` | Order detail | 4 |
| PATCH | `/orders/{id}/status` | Validated transition | 4 |
| POST | `/conversations/{id}/handover` | Human handover | 4 |
| GET | `/reports/orders` | Order metrics | 5 |

### 7.1 Webhook contract
- GET verification validates Meta's configured verify token and challenge.
- POST reads raw bytes and validates `X-Hub-Signature-256` with the app secret using constant-time comparison.
- Reject invalid signatures. Parse supported event types; preserve unknown event types safely for inspection.
- Acknowledge quickly after durable persistence; do not call AI or send messages inside the webhook request.
- Deduplicate using provider IDs and make handlers idempotent.

## 8. Conversation and order behaviour

### 8.1 Deterministic flow
1. Greet and identify intent: product enquiry, order, delivery, store policy, human support or unknown.
2. For product questions, search only the tenant's active catalogue and variants.
3. Ask for missing size, colour, quantity and fulfilment details.
4. Revalidate price and stock on the server before presenting a final summary.
5. Ask customer to explicitly confirm the order.
6. Create the order transactionally and reserve/decrement stock according to the agreed pilot policy.
7. Notify configured owner/staff destinations and provide a customer acknowledgement.
8. Offer human handover when uncertain, asked, or when an operation fails.

### 8.2 AI boundary
The model returns schema-validated intent and extracted fields only. It does not execute SQL, decide stock, calculate totals, set discounts, transition order state or send arbitrary messages. Low confidence, malformed output or provider outage routes to a deterministic prompt or human handover.

### 8.3 Notifications
- Send alerts through tenant-configured channels only.
- Verify destination and opt-in before enabling.
- Respect WhatsApp template and service-window rules for every recipient, including the shop owner.
- Record attempts, provider IDs, status, failures and retries.
- Do not mark an alert delivered until provider acknowledgement confirms it.

## 9. Security, privacy and operations

- TLS for all public traffic; secrets in environment/secret manager, never in source control.
- Password hashing with a modern password hash; short-lived access tokens and rotated/revocable refresh sessions.
- Server-side role and tenant authorization for every request.
- Apply tenant filters at repository/service boundaries; consider PostgreSQL row-level security as defence in depth.
- Validate Meta signatures and webhook verification challenges.
- Rate-limit authentication, webhook and customer-facing operations.
- Validate input with Pydantic; use parameterized ORM queries.
- Audit changes to prices, stock, roles, WhatsApp settings and order status.
- Minimize personal data, document purpose/consent, retention and deletion workflows.
- Redact tokens, phone numbers and message content from routine logs.
- Back up PostgreSQL and test restoration.
- Monitor API availability, queue age, failed jobs, webhook failures and provider error rates.
- Provide operational runbooks for provider outage, token revocation, replay and customer data requests.

## 10. Testing strategy

| Level | Coverage |
|---|---|
| Unit | Domain rules, state transitions, price/stock validation, intent schema validation |
| API integration | Auth, tenant authorization, CRUD, webhook signature and idempotency |
| Database | Constraints, transactions, concurrent stock reservation, migration upgrade |
| Security | Cross-tenant IDOR, role escalation, forged webhook, secret leakage |
| Contract | Meta payload normalization and provider adapter behaviour |
| E2E | Customer enquiry → product choice → confirmation → order → owner alert |
| Resilience | Provider timeout, retry, duplicate event, poison message and recovery |
| Performance | Webhook acknowledgement, catalogue lookup, order flow and queue throughput |

Release-blocking tests include: Tenant A cannot read/write Tenant B data; duplicate webhooks cannot duplicate orders; price/stock always come from trusted business records; no order is confirmed without customer confirmation.

## 11. Five-phase delivery plan

### Phase 1 — Foundation and public presence
**Objective:** Reproducible repository, engineering quality gates and credible website.

Scope: monorepo, React/TypeScript/Vite site, FastAPI shell and liveness endpoint, local PostgreSQL Docker Compose, environment template, GitHub Actions, documentation and responsive review.

Deliverables: clean clone runs locally; website and API start independently; CI passes; no secrets committed. A temporary Pages deployment follows review.

Acceptance: website build succeeds; pytest succeeds; `/health` returns 200; desktop/mobile reviewed; real contact details configured before public launch.

Out of scope: real WhatsApp integration, authentication and order processing.

### Phase 2 — Tenant and business platform
**Objective:** Secure business accounts and catalogue management.

Scope: SQLAlchemy models/Alembic migrations; users, tenants, memberships and roles; login/refresh/logout; tenant context; business profile; product catalogue and clothing variants; audit trail; dashboard shell; cross-tenant tests.

Acceptance: all protected requests require identity and tenant membership; Tenant A cannot access Tenant B by changing IDs; price/stock validation is server-side; clean database migration and upgrade work.

### Phase 3 — WhatsApp channel and conversation platform
**Objective:** Reliable messaging with each tenant's own number.

Scope: Meta test app/number; tenant-scoped connection lifecycle; webhook challenge and HMAC validation; secure number-to-tenant mapping; payload normalization; durable inbox and duplicate protection; conversation/customer/message persistence; outbound adapter; delivery statuses; worker and retries; deterministic FAQ/menu.

Before implementation, confirm current Meta onboarding requirements and decide Embedded Signup versus a manually configured pilot. Store provider identifiers and secret references, not access tokens in ordinary tables.

Acceptance: valid test message persists and receives deterministic reply; invalid signature is rejected; duplicate event has no duplicate side effect; API acknowledges promptly; provider outage does not lose events.

### Phase 4 — AI-assisted commerce and workflows
**Objective:** First sellable enquiry-to-order workflow.

Scope: structured intent extraction; FAQ/catalogue and variant search; conversation state machine; order draft/customer confirmation; server-calculated totals; stock reservation; order status; owner/staff WhatsApp and email alerts; recipient verification/consent; human handover; basic order dashboard; messaging-policy handling.

Acceptance: product/price match database; customer confirms before order is confirmed; concurrent orders cannot oversell; invalid model output cannot mutate order state; duplicate events do not duplicate orders; staff can take over.

### Phase 5 — Production readiness, pilot and SaaS
**Objective:** Controlled pilot, proven reliability and repeatable onboarding.

Scope: security/privacy review; load/resilience/recovery tests; monitoring and runbooks; backup/restore; production deployment and environment separation; pilot onboarding/support; usage metering; SaaS backlog and billing design after pricing validation.

Acceptance: critical security and E2E tests pass; restore demonstrated; no unresolved critical/high defects; failed jobs can be inspected/replayed; pilot signs off; cost per conversation/order is measurable.

## 12. Suggested repository layout

```text
jasirihub/
├── apps/
│   ├── website/                 # public React website
│   ├── dashboard/               # future operator UI
│   └── api/
│       ├── app/
│       │   ├── api/v1/
│       │   ├── core/
│       │   ├── modules/
│       │   ├── integrations/
│       │   ├── database/
│       │   ├── workers/
│       │   └── main.py
│       ├── migrations/
│       └── tests/
├── packages/contracts/
├── infrastructure/
├── docs/
├── .github/workflows/
├── docker-compose.yml
└── README.md
```

Keep the initial repository small for a solo developer. Add dashboard and shared-contract packages when implementation begins, not as empty abstractions.

## 13. Indicative delivery sequence

| Sprint | Focus | Exit condition |
|---|---|---|
| 1 | Phase 1 foundation | Website/API scaffold and CI pass |
| 2 | Identity and tenants | Secure tenant context and roles |
| 3 | Catalogue + webhook | Catalogue works; signed event persists |
| 4 | Conversation + outbound | Test WhatsApp exchange succeeds |
| 5 | Intent + catalogue responses | Product enquiries answered correctly |
| 6 | Orders + notifications | Confirmed order and owner alert |
| 7 | Handover + hardening | Human handover and failure handling pass |
| 8–10 | Pilot and production readiness | Pilot sign-off and operational readiness |

This is a planning estimate, not a delivery guarantee. Meta verification, number onboarding, templates and production permissions may affect timing.

## 14. Risks and mitigations

| Risk | Mitigation |
|---|---|
| Meta onboarding/policy delay | Develop against test number and fixtures |
| Unexpected message/AI cost | Meter usage; deterministic flows first; tenant limits |
| Incorrect AI interpretation | Schema validation, confidence routing, deterministic rules |
| Cross-tenant exposure | Tenant-aware queries, DB constraints/RLS and security tests |
| Duplicate webhooks | Unique provider IDs and idempotent handlers |
| Inventory overselling | Transactional row locking/atomic updates |
| Provider downtime | Durable inbox/outbox and bounded retry |
| Scope expansion | Pilot one vertical and core workflow |
| Unclear consent | Explicit opt-in/opt-out and privacy notice |

## 15. Open implementation decisions

1. Retail pilot products, variant/size chart, stock process, delivery/pickup and cancellation rules.
2. Business contact email and WhatsApp number for the public site.
3. Owner/staff alert destinations and proof of consent/verification.
4. Production API host and monthly operating budget.
5. AI provider and per-tenant limits; keep AI optional until costed.

## 16. Definition of done

A phase is complete only when code, tests, documentation, security controls and operational handover meet its acceptance criteria. A feature is not complete merely because it works once on a developer laptop.
