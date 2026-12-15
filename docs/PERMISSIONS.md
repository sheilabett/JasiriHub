# Roles, services and who can do what

Enforced on the server for every request (hiding a button is never authorization). Backed by tests in
`apps/api/tests/test_roles_and_services.py` (matrix, user creation) and `test_isolation.py` /
`test_database_security.py` (tenant isolation).

## Who creates whom (role-based provisioning)

| Actor | Can create | Cannot |
|---|---|---|
| **Platform administrator** (JasiriHub: the web console at `#/platform`, or `python -m app.cli`) | tenants, owners, service entitlements, suspend/reactivate tenants, reset a user's password or two-step verification | create other platform administrators over the web (CLI only) |
| **Owner** (one per business, or more if added by the platform admin) | `staff` and `read_only` users in their own business; reset their passwords/MFA; disable them | create owners, edit/disable owners or themselves, touch other businesses |
| **Staff** | nobody | create or manage users |
| **Read-only** | nobody | change anything |

Platform administrators are a separate identity from every business user (own table, own token type, own
database role). They need a temporary password changed at first sign-in **and** two-step verification before
the console unlocks, and the first administrator is created only with the CLI. See `docs/PLATFORM_CONSOLE.md`.

New users get a one-time temporary password (shown once to the creator) and must change it at first
sign-in; until then every endpoint except `/auth/me`, `/auth/change-password` and `/auth/logout` refuses them.

## Services: what a business can see

A business only reaches the services JasiriHub has granted it. The API returns `403 service_not_enabled`
for anything else, `/auth/me` lists only the granted services, and the dashboard shows only those. A
business owner cannot grant themselves anything; entitlements are set with
`python -m app.cli set-services --tenant <slug> --enable catalogue,orders --disable whatsapp_ai`.

| Service key | Unlocks |
|---|---|
| *(core, always on)* | sign-in, own business profile, team, security (password/MFA), activity log |
| `catalogue` | products, variants, stock, price |
| `whatsapp_ai` | FAQs (and, in Phase 3, the WhatsApp channel and conversations) |
| `orders` | payment methods, delivery zones, pickup locations (and, in Phase 4, orders) |
| `sales_payments`, `workflow_automation`, `test_automation` | planned; can be recorded, expose nothing yet |

## Permission matrix (within a granted service)

| Area | Owner | Staff | Read-only |
|---|---|---|---|
| Business profile | read, edit | read | read |
| Team (users) | list, create, edit, reset | — | — |
| Activity (audit log) | read | — | — |
| Products and variants | read, create, edit, deactivate | read, create, edit, deactivate | read |
| Stock adjustments | yes | yes | — |
| FAQs | read, write | read, write | read |
| Payment methods | read, write (audited, payout changes alert JasiriHub) | read | read |
| Delivery zones, locations | read, write | read | read |
| Own password, MFA | yes | yes | yes |

## Data isolation

Every tenant-owned row carries `tenant_id`. Three layers: (1) the tenant comes only from the signed-in
user's membership, never from the request; (2) every query filters by it; (3) PostgreSQL row-level
security restricts the API's database role to the tenant set for the transaction, so a missing filter in
code still cannot cross tenants. The API role also cannot alter schema, delete the audit log or stock
ledger, or change a tenant's status/slug/entitlements.
