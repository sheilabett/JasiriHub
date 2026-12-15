# Platform-administrator console: set-up and use

The console lets the JasiriHub platform administrator create businesses and owners, choose which services
each business gets, suspend a business and recover locked-out users, without the command line.
Design and security model: `docs/TECHNICAL_SPEC.md` section 31. Who can do what: `docs/PERMISSIONS.md`.

It lives at **`https://sheilabett.github.io/JasiriHub/dashboard/#/platform`**. It is not linked from anywhere.

## One-time enablement (about 10 minutes)

The console is off until you complete steps 2 to 4. Until then `POST /api/v1/platform/auth/login` answers 503.

1. **Merge and let Render redeploy.** Nothing changes for businesses yet.
2. **Migrate and create the limited platform database role** (admin connection, from `apps/api`):

   ```bash
   alembic upgrade head                          # adds the platform_admins table (0007)
   PLATFORM_DB_PASSWORD='<new strong password, 24+ chars>' python scripts/provision_platform_role.py
   # re-run the tenant-API provisioning too, so both roles are current:
   APP_DB_PASSWORD='<the existing limited-role password>' python scripts/provision_app_role.py
   ```

   Check `MIGRATION_DATABASE_URL` points at the database you mean before running `alembic`.
3. **Set `PLATFORM_DATABASE_URL` on Render** (Environment, not in the repo). Use the same host and database as
   `DATABASE_URL` but user `jasirihub_platform` and the password from step 2. On Supabase's pooler the user
   is `jasirihub_platform.<project-ref>`.
4. **Create your administrator account** (admin connection):

   ```bash
   python -m app.cli create-platform-admin --email you@example.com --name "Your Name"
   ```

   It prints a one-time temporary password.

## First sign-in

1. Open the console URL and sign in with your email and the temporary password.
2. Choose a new password (12+ characters).
3. Scan the QR code with an authenticator app and enter the 6-digit code.
4. Sign in again. This time the console asks for a code, then unlocks.

Sessions last 20 minutes and a page reload signs you out. That is intentional.

## Everyday use

- **New business:** Businesses, New business. Enter the name, a slug, the services, the owner's name, email and
  mobile number (with country code), and optionally the business's own phone and email. The console then shows
  the owner's **one-time invitation link** (shown once). It is emailed automatically when email is set up (see
  below); you can always copy it, or press **Send via WhatsApp** to open your own WhatsApp with the owner's number
  and the message filled in. The owner opens the link, chooses their own password (at least 6 characters and one
  capital letter) and signs in. The link works once and expires after 48 hours; **New invite link** on the
  business page replaces it. No password is ever emailed or displayed for new owners.
- **Change services:** open the business, tick or untick, Save. Takes effect on the owner's next request.
- **Suspend:** signs everyone in that business out immediately and blocks sign-in until reactivated.
- **Owner lost their phone or password:** open the business, Reset two-step verification or Reset password
  on that user.
- **Audit:** every action above is listed with who did it.

## If you are locked out

```bash
python -m app.cli reset-platform-admin --email you@example.com
```

Prints a new temporary password and clears your two-step verification, so you repeat the first sign-in.

## Rotating the console database password

Re-run `provision_platform_role.py` with a new `PLATFORM_DB_PASSWORD`, then update `PLATFORM_DATABASE_URL`
on Render.

## Emailing invitations (needs a verified domain)

Set `RESEND_API_KEY` and `NOTIFY_EMAIL_FROM` on Render. Until a sending domain is verified in Resend, Resend only
delivers to your own address, so the console reports "email not sent" and you share the link on WhatsApp instead.
`DASHBOARD_URL` (default `https://sheilabett.github.io/JasiriHub/dashboard/`) sets where invitation links point;
change it when you have a custom domain. Migration `0008` adds the owner phone and invitation columns: after
`alembic upgrade head`, re-run `provision_platform_role.py` so the console role may issue new links.

## Password rules

Business users: at least 6 characters and one capital letter (and not their email name or a common password).
Platform administrators keep the 12-character rule, because they can create and suspend every business.

## Businesses that sign up themselves

See [`SELF_SERVE_SIGNUP.md`](SELF_SERVE_SIGNUP.md). They arrive as **Awaiting approval**; Approve switches on the
plan's services, Reject blocks them, and **Confirm payment received** ends a trial limit.
