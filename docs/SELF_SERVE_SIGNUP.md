# Self-serve signup

A business creates its own account at `https://sheilabett.github.io/JasiriHub/dashboard/#/signup`. Nothing is
switched on until the platform administrator approves it.

## The flow

1. The business enters its name, the owner's name, email, mobile number and a password (6+ characters, one capital).
2. It chooses a plan: **Standard** (catalogue + WhatsApp assistant) or **Premium** (adds orders).
3. It chooses **Pay now** (and enters the payment reference from its M-Pesa message) or **Start a free trial**.
4. The business is created as `pending` with **no services**. The owner can sign in but sees only a
   "waiting for approval" screen, and the server refuses every other action (`account_pending`).
5. You review it in the console (Businesses, tick "Only businesses waiting for approval"). Approve switches on the
   plan's services at once. A trial's 24 hours start **at approval**; a paid signup is marked paid at approval, so
   check the payment reference first. Reject signs the owner out and blocks sign-in.
6. When a trial ends the owner can still sign in but cannot operate (`trial_expired`) and the WhatsApp assistant stops
   replying. **Confirm payment received** on the business page lifts the limit. No scheduled job is needed: the clock
   is checked on every request.

Existing businesses are unaffected.

## Settings (Render, Environment)

| Variable | Meaning |
|---|---|
| `PLAN_STANDARD_PRICE`, `PLAN_PREMIUM_PRICE` | Text shown on the signup page, for example `KES 1,500 / month` |
| `SIGNUP_PAYMENT_INSTRUCTIONS` | Shown to people who choose Pay now, for example `Pay to M-Pesa till 123456` |
| `TRIAL_HOURS` | Trial length from approval (default 24) |
| `SIGNUP_IP_LIMIT`, `SIGNUP_IP_WINDOW_SECONDS` | Signups per address per window (default 5 per hour) |

Prices are text only: no billing is built yet. Payment is manual: the business pays, enters its reference, and you
confirm it. A payment provider can be added later without changing this flow.

## Deploying

Migration `0009` adds the plan, billing and trial columns to `tenants`. After `alembic upgrade head`, re-run both
provisioning scripts (`provision_app_role.py` and `provision_platform_role.py`): the tenant role may now record a
payment reference while pending, and the console role may approve, reject and confirm payment.

## Safeguards

- Signup is rate-limited per address, has a hidden honeypot field, and a duplicate email is refused.
- The public signup endpoint uses the console database role (the only role that may create businesses). It can only
  insert a `pending` business with no services.
- A business cannot mark itself as paid: the owner can only add a payment reference, which you check.
- There is no email verification yet (it needs a sending domain), so approval is the control.
