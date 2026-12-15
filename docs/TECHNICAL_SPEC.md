# JasiriHub — Technical Specification & Engineering Blueprint

**Version:** 0.2.1 (draft — production-requirements revision)  
**Date:** 15 December 2026  
**Owner:** Sheila (product and engineering). **Approver:** to be named before v1.0.  
**Status of new content:** Sections 17–27 add production requirements. Items marked **Proposed** are working defaults awaiting owner confirmation. Items marked **Decided** were confirmed by the owner on 15 December 2026 (payments, inventory ownership, Meta onboarding route, languages). Requirement IDs (e.g. NFR-01, PAY-01) are referenced from `PROJECT_TRACKER.md`.  
**Change log:** 0.1.0 initial blueprint · 0.2.1 records the four Phase 2 decisions; payments now use tenant-configurable payment methods · 0.2.0 adds NFRs, payments, inventory ledger, Meta platform model, compliance, languages/message types, operations, AI safeguards, identity, API conventions, tenant lifecycle and the missing data model and endpoints. Product concept and deliverables are unchanged.  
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

Fulfilment-aware path (Section 19): `ready → out_for_delivery → completed` for delivery orders; `ready → completed` for pickup.

Alternative terminal states: `cancelled`, `rejected`, `expired` (draft or awaiting-confirmation order whose reservation timed out). Validate transitions in a domain service and record actor/reason. Customer input must not jump directly from draft to completed. Payment status is tracked separately from order status (Section 18), so an order can be `confirmed` with payment `pending`.

## 7. API outline

Base path: `/api/v1`

| Method | Path | Purpose | Phase |
|---|---|---|---|
| GET | `/health` | Liveness (served at the service root, outside `/api/v1`, for load balancers) | 1 |
| GET | `/ready` | Readiness: database reachable, migrations current, worker heartbeat recent (service root) | 2 |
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
4. Production API host, region and monthly operating budget.
5. AI provider and per-tenant limits; keep AI optional until costed.
6. ~~Confirm the Proposed defaults for payments, inventory, Meta route and languages~~ — decided 15 Dec 2026 (Sections 18, 19, 20, 22). Still Proposed: NFR targets (17), retention periods (21.4), reservation window (19.2), AI accuracy threshold (23).
7. Legal position (controller/processor, ODPC registration, cross-border transfer basis) confirmed with qualified counsel (21).
8. Confirm the proposed NFR targets (17) with the pilot shop and budget.

## 16. Definition of done

A phase is complete only when code, tests, documentation, security controls and operational handover meet its acceptance criteria. A feature is not complete merely because it works once on a developer laptop.


---

# Part B — Production requirements (added in v0.2.0)

These sections close gaps found in the v0.1.0 production review. They extend, and do not replace, Sections 1–16. **Proposed** = working default pending owner confirmation.

## 17. Non-functional requirements

All targets are **Proposed** and must be confirmed against budget and the pilot shop's expectations before v1.0.

| ID | Requirement | Proposed target |
|---|---|---|
| NFR-01 | Webhook acknowledgement (durable write then HTTP 200) | p95 < 1 s, p99 < 3 s |
| NFR-02 | Customer reply latency, deterministic flow (inbound received to outbound handed to Meta) | p95 < 10 s |
| NFR-03 | Customer reply latency with AI extraction | p95 < 20 s; AI timeout 8 s then deterministic fallback or handover |
| NFR-04 | API availability (monthly, excluding announced maintenance) | 99.5% for the pilot; revisit for SaaS |
| NFR-05 | Recovery point objective (maximum data loss) | ≤ 15 minutes (continuous WAL archiving or managed point-in-time recovery) |
| NFR-06 | Recovery time objective | ≤ 4 hours |
| NFR-07 | Inbox/outbox queue age | Alert if oldest pending item > 2 minutes; page if > 10 minutes |
| NFR-08 | Capacity baseline | 10 tenants, 50 messages/minute sustained, 200/minute burst, without degradation of NFR-01 |
| NFR-09 | Dashboard page load on a mid-range Android phone over 3G/4G | Largest contentful paint < 4 s |
| NFR-10 | Accessibility | Dashboard and website meet WCAG 2.1 AA for core flows |
| NFR-11 | Backups | Daily full plus continuous WAL; retained 30 days; encrypted; restore tested at least quarterly |
| NFR-12 | Log retention | Application logs 30 days; security/audit logs 12 months (see 21.4) |

Load and resilience tests (P5-04) are measured against this table.

## 18. Payments and order financial state

**Decided (15 Dec 2026): each tenant configures its own payment methods and payment details; v1 records payment, it does not execute it. M-PESA STK push is a planned later module.**

JasiriHub shows the customer the tenant's configured payment instructions, captures any payment reference the customer reports, and lets staff confirm payment. It does not move money, consistent with the non-goal of autonomous payment/refund execution.

### 18.1 Tenant payment methods
New table `payment_methods`: `id, tenant_id, type, label, details (structured JSON), instructions_en, instructions_sw, requires_reference (boolean), enabled, sort_order, created_by, updated_by, updated_at`.

- `type` values: `mpesa_paybill` (paybill number, account-number format), `mpesa_till` (till number), `mpesa_send_money` (phone number and registered name), `bank_transfer` (bank, account name, account number, branch), `cash_on_delivery`, `pay_on_pickup`, `other`, and in future `mpesa_stk`.
- `instructions_*` are the exact customer-facing words per language (Section 22); defaults are generated from `details` and can be edited by the owner.
- A tenant needs at least one enabled method before orders can be confirmed. Methods can be limited per fulfilment type (for example, COD only for delivery) via `details.allowed_fulfilment`.

### 18.2 Order payment fields
- `orders` gains: `payment_method_id`, snapshot columns `payment_method_label` and `payment_instructions_snapshot` (so later edits never rewrite history), `payment_status` (`not_required`, `pending`, `reported`, `confirmed`, `failed`, `refunded`), `payment_reference` (customer-reported or staff-entered, for example an M-PESA transaction code), `payment_reported_at`, `payment_confirmed_by`, `payment_confirmed_at`.
- Flow: customer picks a method, assistant sends that method's instructions, customer may send their transaction reference (`pending` to `reported`), staff verify against their own M-PESA or bank records and set `confirmed`.

### 18.3 Rules
- PAY-01: the customer-facing reply never states an order is "paid" unless `payment_status = confirmed`.
- PAY-02: cancellation after `payment_status = confirmed` sets a `refund_required` flag and an audit entry; refunds are performed outside JasiriHub by staff.
- PAY-03: the `payments` table and Daraja adapter are deferred until the STK push module. When added they must be idempotent on the M-PESA receipt number, tenant-scoped, and reuse the same order fields.
- PAY-04: only the owner role can create or edit payment methods. Every change is audited with before and after values, and a change to payout details (paybill, till, phone, bank account) sends an alert to the owner's verified alert destination. Redirecting payments is a classic fraud route.
- PAY-05: payment details quoted to customers come only from enabled `payment_methods` records. The AI layer and customer messages can never supply or alter them.
- PAY-06: a customer-reported reference is stored verbatim, is never treated as proof of payment, and is checked for reuse (the same reference on another order of the tenant raises a flag for staff).
- PAY-07: payment statuses move only through allowed transitions (for example `confirmed` cannot return to `pending`), validated in the domain service and audited.

## 19. Inventory, reservation and fulfilment

**Decided (15 Dec 2026): JasiriHub owns stock and price; products may optionally link to a Meta catalogue item.** This avoids double entry of descriptions and images while keeping a trusted source for availability. (Alternatives were considered under P2-02 and not chosen.)

### 19.1 Stock ledger
- New table `stock_movements`: `id, tenant_id, variant_id, delta (signed int), reason (opening, sale_reserved, reservation_released, sale_committed, restock, adjustment, return, damage), order_id (nullable), actor_id (nullable), note, created_at`. Append-only.
- `product_variants.stock_qty` is on-hand stock; add `reserved_qty`. Available = `stock_qty - reserved_qty`, with `CHECK (reserved_qty >= 0 AND stock_qty >= 0 AND reserved_qty <= stock_qty)`.
- Every change to stock or reservation writes a `stock_movements` row in the same transaction. Manual adjustments require a reason and an authorised role.
- `products` gains optional `meta_catalogue_item_id` for linking. Linking never changes stock or price automatically.

### 19.2 Reservation policy
- INV-01: stock is reserved when the customer explicitly confirms (`awaiting_confirmation → confirmed`), not at draft stage. **Proposed.**
- INV-02: reservations on orders not completed within a configurable window (default 24 hours for pay-on-pickup/COD) are released and the order moves to `expired` unless staff extend it. A scheduled job performs release; it must be idempotent.
- INV-03: cancelled or rejected orders release reservation; `completed` converts reserved stock to committed (`stock_qty` reduced).
- INV-04: concurrency control uses guarded atomic updates (`UPDATE ... SET reserved_qty = reserved_qty + :n WHERE id = :id AND stock_qty - reserved_qty >= :n`) or row locks; tested under parallel load.

### 19.3 Order numbers
- `order_sequences (tenant_id PK, next_value)` incremented with `UPDATE ... RETURNING` inside the order transaction. Format per tenant, for example `JH-000123`. Unique `(tenant_id, order_number)` remains.

### 19.4 Delivery and pickup
- New tables: `delivery_zones` (`tenant_id, name, fee, active, notes`), `store_locations` (`tenant_id, name, address, pickup_enabled, hours_json`).
- The server computes `delivery_fee` from the selected zone; customers cannot supply a fee. Free-text addresses are stored verbatim and shown to staff; geocoding is out of scope for v1.
- `orders` gains `fulfilment_type` (`pickup`, `delivery`), `delivery_zone_id`, `delivery_address`, `customer_notes`.

## 20. Meta WhatsApp platform operating model

- **Decided onboarding route (15 Dec 2026):** pilot uses a manually configured Meta business account and number owned by the shop. Embedded Signup and Meta Tech Provider status are a gated Phase 5 item (P5-08), required before onboarding any tenant other than the pilot. Business verification lead time is treated as a schedule risk.
- **Billing responsibility (decision required):** the pilot tenant's own WhatsApp Business Account carries its Meta charges via its own payment method. JasiriHub's service fee is separate and Meta costs are passed through visibly in metering (P5-06). Confirm against current Meta pricing before pilot go-live.
- **Templates:** new table `message_templates` (`tenant_id, name, language, category, body, meta_status (draft, submitted, approved, rejected, paused), meta_template_id, last_synced_at`). Required initial templates: owner order alert, owner handover alert, customer order confirmation after service window, order ready/out-for-delivery update. Sending outside the service window is blocked unless an approved template exists; the sender records the block and surfaces it to staff.
- **Service window tracking:** `conversations.last_customer_message_at` is authoritative for the 24-hour window.
- **Quality and limits:** monitor Meta quality rating and messaging limit per number. Alert the operator on a downgrade or flag. Outbound sends are rate-limited per tenant below Meta's tier. A tenant's marketing/bulk messaging stays out of scope (Section 2).
- **Opt-out:** customer messages such as STOP/ACHA set `customers.opt_out_at`; no proactive or template messages are sent to an opted-out customer. Transactional replies to an inbound message the customer just sent remain allowed. Opt-out is reversible by the customer messaging again.
- **Delivery statuses:** the webhook also processes status events (sent, delivered, read, failed) and updates `messages.status`; failures carry the provider error code.
- **Token handling:** access tokens are stored encrypted (envelope encryption with a key held in a secret manager), referenced from `whatsapp_accounts.secret_ref`. Rotation and Meta token expiry are tracked, and an expiring or revoked token raises an operator alert before sends fail.

## 21. Data protection, privacy and legal

This section lists engineering requirements. Legal conclusions must be confirmed with qualified counsel; it is not legal advice.

- **21.1 Roles.** Proposed position: each tenant is the data controller for its customers' data; JasiriHub is a data processor under a written data processing agreement. JasiriHub is the controller for its own platform users' data (tenant staff accounts).
- **21.2 Kenya Data Protection Act, 2019.** Determine and record whether JasiriHub and each tenant must register with the Office of the Data Protection Commissioner, complete a data protection impact assessment before launch, and honour data subject rights (access, correction, deletion, objection). Track as P5-01 sub-items.
- **21.3 Cross-border transfer.** Record where data is hosted, and the basis for transfers to Meta and any AI provider. Prefer a hosting region close to Kenya where cost allows; document the decision with the host selection (Section 24).
- **21.4 Retention (Proposed, configurable per tenant).** Messages and conversations: 12 months; orders and order items: 7 years (financial record-keeping, confirm with tenant's accountant); webhook raw payloads: 30 days; audit logs: 12 months minimum and not editable by tenants; logs with personal data redacted: 30 days.
- **21.5 Data subject requests.** Operator-run, auditable procedures to export or erase a customer's data per tenant, with order records retained where law requires and personal fields anonymised. Target completion within 30 days (confirm against statutory deadlines).
- **21.6 Breach response.** Documented runbook with severity levels, named owner, tenant notification, and regulator notification within the statutory window (the Act sets a 72-hour notification period to the regulator for notifiable breaches; confirm current text with counsel).
- **21.7 Customer-facing notices.** The first message to a new customer includes a short privacy notice link and states that an automated assistant may handle the chat, with a clear route to a human.
- **21.8 Policy compliance.** The WhatsApp Business Messaging Policy, Commerce Policy and platform terms are release requirements, reviewed before pilot go-live and on any Meta policy change notice.
- **21.9 Legal documents.** Terms of service, privacy policy and DPA templates exist before onboarding the pilot tenant.
- **21.10 AI provider data.** Before any customer text reaches an AI provider: confirm the provider's terms exclude training on submitted data, minimise what is sent (strip phone numbers and names where unnecessary), and record the decision.

## 22. Languages, message types and content

- **Decided languages (15 Dec 2026):** English and Swahili. Customers often mix languages; deterministic menus and templates exist in both, while the AI layer handles mixed text. Unsupported or low-confidence language routes to a human. Sheng is best-effort via AI and not part of deterministic flows.
- Template and FAQ content is stored per `language` (`en`, `sw`) with a tenant default.
- **Message types.** Text, interactive replies (buttons/lists) and Meta product/catalogue replies are supported. Images, voice notes, documents, location pins, stickers and reactions are stored and shown to staff, and the customer receives a polite reply that the assistant handles text only and offers handover. Voice transcription is out of scope for v1. Unknown types are stored safely (Section 7.1).
- Phone numbers are normalised to E.164 on ingest; display names are untrusted input.

## 23. AI safeguards and evaluation

- AI-01: customer text is untrusted input. It is passed to the model as data, never as instructions to change system behaviour; the model has no tools that mutate state.
- AI-02: structured output is validated against a strict schema. Intents outside the allowlist, unknown product references, or values failing business validation are discarded.
- AI-03: per-tenant daily and monthly token/cost caps. On cap or provider failure, the flow degrades to deterministic menus and human handover.
- AI-04: an evaluation set of real-style English, Swahili and mixed messages (at least 100 labelled examples before pilot) with a recorded accuracy threshold (Proposed: ≥ 90% correct intent on the set; below threshold the feature stays disabled for that tenant).
- AI-05: every AI call logs model, version, latency, token counts and outcome, with message content redacted per 21.
- AI-06: AI may never state price, stock, delivery time or policy that did not come from tenant records.

## 24. Environments, deployment and operations

- **Environments:** `local`, `staging` (production-like, synthetic data, Meta test number) and `production`. Configuration by environment variables; separate Meta apps, databases and secrets per environment. Production secrets are never available to local or CI runs of untrusted code.
- **Pipeline:** pull request runs lint, type checks, tests, dependency and secret scans. Merge to `main` deploys to staging; production deploy is a manual approval of a tagged commit. Database migrations run as a deploy step, are backward compatible with the previous app version (expand then contract), and each has a tested downgrade or documented roll-forward plan. Rollback procedure is documented and rehearsed once before pilot.
- **Infrastructure as code:** hosting, database, DNS and secrets are described in `infrastructure/` and reproducible.
- **Database operations:** managed PostgreSQL with automated backups meeting NFR-05/NFR-11, connection pooling, least-privilege roles (application role cannot alter schema; migration role is separate).
- **Observability:** structured JSON logs with request/correlation IDs; error tracking; metrics for NFR-01/02/07; alerts routed to a named on-call contact. Synthetic check on `/health` and `/ready` from outside the platform.
- **Incident management:** severity definitions, response targets, an incident log and post-incident review for severity 1–2. A public status page or tenant notification channel exists before the second tenant.
- **Support:** documented support hours and channel for the pilot shop, and an escalation path.
- **Hosting decision:** host and region to be chosen against NFR targets, budget and 21.3, and recorded as an architecture decision record in `docs/adr/`.

## 25. Identity and access (extends Sections 3 and 9)

- Passwords hashed with Argon2id (or bcrypt with a documented cost); breached-password check; minimum length 12.
- MFA (TOTP) available for all users and required for owners and platform administrators before production launch.
- Email verification on account creation; invitation flow for staff with expiring single-use tokens; password reset with expiring single-use tokens and no account enumeration.
- Login throttling and temporary lockout; generic failure messages.
- Sessions: short-lived access token (15 minutes) and rotating refresh token in an HttpOnly, Secure, SameSite cookie, with reuse detection that revokes the session family. If cookies are used for auth, CSRF protection is required on state-changing requests.
- New tables: `refresh_sessions` (`user_id, tenant_id, token_hash, family_id, expires_at, revoked_at, user_agent, ip_hash`), `invitations`, `password_reset_tokens`, `user_mfa`.
- **Tenant isolation, decided:** enforce at three layers: tenant-scoped repository functions, composite foreign keys, and PostgreSQL row-level security driven by a per-transaction `app.tenant_id` setting. Workers set tenant context explicitly per job. Cross-tenant tests run against the database with RLS enabled.
- **Platform administrator access:** no routine access to tenant message content; break-glass access requires a reason, is time-limited, and is written to the audit log visible to the tenant owner.
- **Roles:** owner, staff, read-only per tenant, with a documented permission matrix (resource by action) kept in `docs/` and enforced by tests.

## 26. API conventions

- Versioned under `/api/v1`; breaking changes go to `/api/v2`. OpenAPI is generated from code and published in CI; contract tests guard against accidental changes.
- Error format (RFC 9457 problem details): `type`, `title`, `status`, `detail`, `request_id`, and field errors where relevant. No stack traces or internal identifiers leak.
- Pagination: cursor-based `limit` (default 25, max 100) and `cursor`; stable ordering; responses include `next_cursor`.
- Filtering and sorting use documented query parameters with allowlists.
- Idempotency: `POST` endpoints that create orders, payments records or send messages accept `Idempotency-Key`; the key and response are stored per tenant for 24 hours; a repeated key returns the original result and a conflicting body returns 409.
- Rate limiting per IP and per user on auth endpoints, per tenant on API calls, with `429` and `Retry-After`.
- Timestamps are ISO 8601 UTC; money is a string decimal in KES with two places.

### 26.1 Additional endpoints required (Phases 2–5)

| Method | Path | Purpose | Phase |
|---|---|---|---|
| POST | `/auth/mfa/*`, `/auth/password-reset/*`, `/auth/verify-email` | MFA, reset and verification | 2 |
| GET/POST/PATCH | `/business/users`, `/business/invitations` | Staff and invitations | 2 |
| GET/POST/PATCH | `/business/faqs` | FAQ and policy content by language | 2 |
| GET/POST/PATCH | `/business/delivery-zones`, `/business/locations` | Fulfilment settings | 2 |
| GET/POST/PATCH | `/business/payment-methods` | Tenant payment methods and instructions (owner only, audited) | 2 |
| POST | `/products/{id}/variants/{vid}/stock-adjustments` | Audited stock change | 2 |
| GET | `/products/{id}/variants/{vid}/stock-movements` | Stock history | 2 |
| GET/PATCH | `/customers`, `/customers/{id}` | Customer records, opt-out state | 3 |
| GET/POST/PATCH | `/business/message-templates` | Template drafts and status | 3 |
| POST | `/conversations/{id}/messages` | Staff reply from dashboard (respects service window) | 4 |
| POST | `/conversations/{id}/handover/release` | Return conversation to the assistant | 4 |
| PATCH | `/orders/{id}/payment` | Staff payment confirmation or status change | 4 |
| GET | `/admin/events`, POST `/admin/events/{id}/replay` | Inspect and replay failed inbox/outbox items (platform administrator) | 3 |
| POST | `/admin/tenants`, PATCH `/admin/tenants/{id}/status` | Provision, suspend, offboard | 2 |
| POST | `/privacy/exports`, `/privacy/erasures` | Data subject requests (operator-run) | 5 |
| GET | `/usage` | Per-tenant message, AI and email usage | 5 |

Dashboard live updates use polling at 10-second intervals in v1; server-sent events are a later optimisation.

## 27. Additional data model, worker behaviour and tenant lifecycle

### 27.1 Additional tables
`payment_methods`, `stock_movements`, `order_sequences`, `delivery_zones`, `store_locations`, `faq_entries` (`tenant_id, language, question, answer, active, updated_by`), `business_settings` (hours, default language, reservation window, handover rules), `message_templates`, `consent_records` (`tenant_id, subject_type, subject_id, purpose, granted_at, revoked_at, evidence`), `refresh_sessions`, `invitations`, `password_reset_tokens`, `user_mfa`, `handover_assignments` (`conversation_id, assigned_user_id, started_at, ended_at, reason`), `conversation_notes`, `idempotency_keys`, `usage_events` (`tenant_id, kind, units, provider, occurred_at`), `privacy_requests`. Column types, lengths and enums are defined in the first migration and mirrored in `docs/data-dictionary.md`.

### 27.2 Worker behaviour
- Jobs are claimed with `SELECT ... FOR UPDATE SKIP LOCKED` and a lease; expired leases return to the queue.
- Messages within one conversation are processed in order using a per-conversation lock; out-of-order provider timestamps are reconciled by provider timestamp, not arrival time.
- Retries use bounded exponential backoff with jitter; after the maximum attempts an item is parked and appears in the admin inspection endpoint with its error. Parked items alert the operator.
- A worker heartbeat feeds `/ready` and alerting.

### 27.3 Tenant lifecycle
- States: `provisioning → active → suspended → offboarding → deleted`.
- Suspension (for example non-payment or abuse) stops outbound sends and logins but retains data; reactivation restores service.
- Offboarding offers a data export, revokes WhatsApp tokens, then deletes or anonymises data per 21.4 after a configurable grace period. Deletion is audited and cannot be reversed after the grace period.

### 27.4 Abuse and fraud controls
- Per-customer and per-number message rate limits; block list per tenant.
- Orders above a tenant-configured value or from first-time customers can require staff approval before confirmation.
- Repeated cancelled or unfulfilled orders raise a flag for staff review.

### 27.5 Cost and unit economics
- `usage_events` records WhatsApp conversations/messages by category, AI tokens, email sends and retries per tenant, so cost per conversation and per order can be computed (NFR for P5-06). A pricing hypothesis is drafted during the pilot and validated before SaaS packaging; it is not left until Phase 5.

## 28. Requirement traceability and out-of-scope list

- Each acceptance statement in Sections 10 and 11 and each requirement ID above maps to a test or review item in `PROJECT_TRACKER.md`. A release checklist lists the IDs verified.
- **Explicitly out of scope for v1:** executing or refunding payments, voice-note transcription, geocoding or routing, multi-currency, marketing broadcasts, channels other than WhatsApp, native mobile apps, multi-branch stock transfers.

## 29. Glossary
**Tenant** a business using JasiriHub. **WABA** WhatsApp Business Account. **Service window** the 24 hours after a customer's last message during which free-form replies are allowed. **Template** a pre-approved Meta message used outside the service window. **Inbox/outbox** durable tables for inbound events and outbound jobs. **RLS** PostgreSQL row-level security. **NFR** non-functional requirement.


## 30. Service entitlements and role-based provisioning (Decided 15 December 2026)

Added after the Phase 2 owner brief: user creation is role based, and each tenant sees only the services it has been granted.

- **Service catalogue:** `catalogue`, `whatsapp_ai`, `orders` (available) and `sales_payments`, `workflow_automation`, `test_automation` (planned), defined in `app/service_catalog.py`. `core` (sign-in, profile, team, security, activity) is always on.
- **Entitlements** live in `tenant_services` (tenant, service key, granted-at). They are read-only to the API database role; only the platform administrator (CLI) grants or revokes them. Every request re-reads them, so a revoked service stops working immediately.
- **Enforcement:** the API returns `403 service_not_enabled` for ungranted services; `/auth/me` lists only granted services; the dashboard renders only those and never advertises the others.
- **Provisioning hierarchy:** platform administrator creates tenants and owners; an owner creates `staff` and `read_only` users in their own business; staff and read-only users create nobody. Creating an `owner` over the API is not possible. See `docs/PERMISSIONS.md`.
- **Authentication model chosen for the no-custom-domain deployment:** short-lived in-memory access token plus a rotating refresh token in browser local storage (cross-site cookies are unavailable between GitHub Pages and the API host). Revisit and move to same-site HttpOnly cookies when a custom domain exists (tracked as a Phase 5 hardening item).
- **Staff credentials without a sending domain:** the owner receives a one-time temporary password for each new or reset user; email invitations and resets wait for a verified domain.

## 31. Platform-administrator console (Decided 15 December 2026)

Adds a web console for the platform administrator so businesses can be created without the command line. Nothing in sections 25 or 30 is loosened: tenants still cannot create businesses or change their own services.

- **Identity:** `platform_admins` is a separate table (no tenant, no membership). Administrators are created and recovered only with the CLI (`create-platform-admin`, `reset-platform-admin`); there is no web route that creates one. Tenant tokens do not work on the console and console tokens do not work on the tenant API (distinct JWT `typ`).
- **Sign-in:** password (Argon2id) with lockout and IP throttling, then TOTP. A temporary password or missing two-step verification yields a `setup`-scope token that reaches only password change and enrolment; `full` scope is issued only at a sign-in that passed the second factor. State is re-checked on every request, so clearing an administrator's two-step verification or disabling them ends access immediately. Tokens last 20 minutes, have no refresh token, and live in browser memory only.
- **Database role:** the console connects as a second least-privilege role, `jasirihub_platform` (`PLATFORM_DATABASE_URL`; 503 until set). It can manage tenants, users, memberships and entitlements, read `audit_logs` and append to it, and nothing else: no catalogue, orders, customers, messages, payment methods or WhatsApp tables, no DELETE except on `tenant_services`, and no BYPASSRLS. It reaches `tenant_services` and `audit_logs` across tenants through an explicit `platform_access` policy. The tenant-facing role has no access to `platform_admins` and cannot create tenants or edit entitlements.
- **Operations:** create business with its first owner (one transaction), add owner, set the exact service set, suspend/reactivate (revokes every session of that business), reset a user's password or two-step verification, disable/enable a user, and view the platform audit trail. Shared with the CLI through `app/platform_ops.py` so both follow identical rules.
- **Secrets:** temporary passwords are returned once with `Cache-Control: no-store`, are never written to the audit log, and the console UI keeps them in memory only. Sensitive actions (create business, add owner, reset password/MFA, suspend) also email the platform owner when email is configured.
- **Audit:** every action is recorded as `platform.*` with the acting administrator's id; the console's audit view shows actor, business and time.
- **Not included (deferred):** managing administrators from the console, per-admin roles, IP allow-listing, and a shared rate-limit store (limits are per process, as for tenant sign-in).

