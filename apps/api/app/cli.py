"""Platform-administrator tooling. Uses the admin database connection (MIGRATION_DATABASE_URL).

Tenants, owners and service entitlements are managed here, never through the tenant-facing API.

    python -m app.cli list-tenants
    python -m app.cli create-tenant --name "Milo Salon" --slug milo [--services catalogue,whatsapp_ai,orders]
    python -m app.cli create-owner --tenant milo --email owner@example.com --name "Owner Name"
    python -m app.cli set-services --tenant milo [--enable a,b] [--disable c]
    python -m app.cli set-tenant-status --tenant milo --status suspended|active
    python -m app.cli create-platform-admin --email you@example.com --name "Your Name"  # console login
    python -m app.cli reset-platform-admin --email you@example.com      # lost password or phone
    python -m app.cli purge-events [--days 30]       # delete old raw WhatsApp payloads (retention)
    python -m app.cli list [--status new]            # website enquiries
    python -m app.cli mark <id> <status>
"""

import argparse

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import audit, platform_ops, security
from app.db import get_admin_engine
from app.models import Enquiry, PlatformAdmin, Tenant, TenantService
from app.platform_ops import PlatformError
from app.service_catalog import PILOT_SERVICES

STATUSES = ("new", "contacted", "closed", "spam")


def _fail(exc: PlatformError):
    raise SystemExit(exc.message) from None


def _services(value: str | None, default: tuple[str, ...] = ()) -> list[str]:
    keys = [k.strip() for k in value.split(",") if k.strip()] if value else list(default)
    try:
        return platform_ops.check_services(keys)
    except PlatformError as exc:
        _fail(exc)


def _tenant(db: Session, slug: str) -> Tenant:
    tenant = db.scalar(select(Tenant).where(Tenant.slug == slug))
    if tenant is None:
        raise SystemExit(f"No tenant with slug '{slug}'.")
    return tenant


_grant = platform_ops.grant


def create_tenant(db: Session, name: str, slug: str, services: list[str]) -> Tenant:
    try:
        return platform_ops.create_tenant(db, name, slug, services)
    except PlatformError as exc:
        _fail(exc)


def create_owner(db: Session, tenant: Tenant, email: str, name: str) -> str:
    try:
        return platform_ops.create_owner(db, tenant, email, name, invite=False)[1]
    except PlatformError as exc:
        _fail(exc)


def create_platform_admin(db: Session, email: str, name: str) -> str:
    """Bootstrap a platform administrator for the web console. Returns the one-time temporary password."""
    try:
        email = platform_ops.normalise_email(email)
    except PlatformError as exc:
        _fail(exc)
    if db.scalar(select(PlatformAdmin.id).where(PlatformAdmin.email == email)):
        raise SystemExit("A platform administrator with that email already exists.")
    temp = security.temporary_password()
    db.add(
        PlatformAdmin(email=email, name=" ".join(name.split()), password_hash=security.hash_password(temp))
    )
    return temp


def reset_platform_admin(db: Session, email: str) -> str:
    """Recovery: new temporary password, two-step verification cleared (must re-enrol), unlocked."""
    admin = db.scalar(select(PlatformAdmin).where(PlatformAdmin.email == email.strip().lower()))
    if admin is None:
        raise SystemExit("No platform administrator with that email.")
    temp = security.temporary_password()
    admin.password_hash = security.hash_password(temp)
    admin.must_change_password = True
    admin.mfa_enabled, admin.mfa_secret_enc, admin.mfa_last_step = False, None, None
    admin.failed_login_count, admin.locked_until, admin.status = 0, None, "active"
    return temp


def main() -> None:
    parser = argparse.ArgumentParser(prog="app.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("list-tenants")
    p = sub.add_parser("create-tenant")
    p.add_argument("--name", required=True)
    p.add_argument("--slug", required=True)
    p.add_argument("--services", default=None, help=f"comma list; default {','.join(PILOT_SERVICES)}")
    p = sub.add_parser("create-owner")
    p.add_argument("--tenant", required=True)
    p.add_argument("--email", required=True)
    p.add_argument("--name", required=True)
    p = sub.add_parser("set-services")
    p.add_argument("--tenant", required=True)
    p.add_argument("--enable", default=None)
    p.add_argument("--disable", default=None)
    p = sub.add_parser("set-tenant-status")
    p.add_argument("--tenant", required=True)
    p.add_argument("--status", required=True, choices=("active", "suspended"))
    p = sub.add_parser("create-platform-admin")
    p.add_argument("--email", required=True)
    p.add_argument("--name", required=True)
    p = sub.add_parser("reset-platform-admin")
    p.add_argument("--email", required=True)
    p = sub.add_parser("purge-events")
    p.add_argument("--days", type=int, default=30)
    p = sub.add_parser("list")
    p.add_argument("--status", default=None, choices=STATUSES)
    p = sub.add_parser("mark")
    p.add_argument("id")
    p.add_argument("status", choices=STATUSES)
    args = parser.parse_args()

    with Session(get_admin_engine()) as db:
        if args.command == "list-tenants":
            for t in db.scalars(select(Tenant).order_by(Tenant.created_at)):
                keys = sorted(
                    db.scalars(select(TenantService.service_key).where(TenantService.tenant_id == t.id))
                )
                print(f"{t.slug:20} {t.status:10} {t.name} | services: {', '.join(keys) or '-'}")
        elif args.command == "create-tenant":
            tenant = create_tenant(db, args.name, args.slug, _services(args.services, PILOT_SERVICES))
            db.commit()
            print(f"Created tenant '{tenant.slug}'. Next: create-owner --tenant {tenant.slug} ...")
        elif args.command == "create-owner":
            temp = create_owner(db, _tenant(db, args.tenant), args.email, args.name)
            db.commit()
            print(f"Owner created for '{args.tenant}'.\nTemporary password (shown once): {temp}")
            print("They must change it at first sign-in.")
        elif args.command == "set-services":
            tenant = _tenant(db, args.tenant)
            enable, disable = _services(args.enable), _services(args.disable)
            _grant(db, tenant, enable)
            for row in db.scalars(
                select(TenantService).where(
                    TenantService.tenant_id == tenant.id, TenantService.service_key.in_(disable or ["-"])
                )
            ):
                db.delete(row)
            audit.record(
                db,
                tenant_id=tenant.id,
                actor_user_id=None,
                action="platform.set_services",
                entity_type="tenant",
                entity_id=tenant.id,
                after={"enable": enable, "disable": disable},
            )
            db.commit()
            print("Services updated.")
        elif args.command == "set-tenant-status":
            tenant = _tenant(db, args.tenant)
            tenant.status = args.status
            audit.record(
                db,
                tenant_id=tenant.id,
                actor_user_id=None,
                action="platform.set_tenant_status",
                entity_type="tenant",
                entity_id=tenant.id,
                after={"status": args.status},
            )
            db.commit()
            print(f"{tenant.slug} is now {args.status}.")
        elif args.command == "create-platform-admin":
            temp = create_platform_admin(db, args.email, args.name)
            db.commit()
            print(f"Platform administrator created.\nTemporary password (shown once): {temp}")
            print("At first sign-in they must set a new password and enrol two-step verification.")
        elif args.command == "reset-platform-admin":
            temp = reset_platform_admin(db, args.email)
            db.commit()
            print(f"Reset done.\nTemporary password (shown once): {temp}")
            print("Two-step verification was cleared; they must set a new password and enrol it again.")
        elif args.command == "purge-events":
            from app.whatsapp.worker import purge_old_events

            count = purge_old_events(db, args.days)
            print(f"Purged raw payloads of {count} event(s) older than {args.days} days.")
        elif args.command == "list":
            query = select(Enquiry).order_by(Enquiry.created_at.desc())
            if args.status:
                query = query.where(Enquiry.status == args.status)
            for e in db.scalars(query):
                when = f"{e.created_at:%Y-%m-%d %H:%M}"
                print(f"[{e.status}] {e.id} {when} {e.business_name} | {e.contact_person}")
                print(f"    {e.email} | {e.phone}\n    {e.needs}\n")
        else:
            enquiry = db.get(Enquiry, args.id)
            if enquiry is None:
                raise SystemExit("Enquiry not found")
            enquiry.status = args.status
            db.commit()
            print(f"{enquiry.id} -> {enquiry.status}")


if __name__ == "__main__":
    main()
