"""Test harness.

Default: in-memory SQLite. Set TEST_PG_ADMIN_URL (an owner/superuser URL to a database whose name
contains "test") and the same tests run on PostgreSQL as the real least-privilege API role, with
row-level security enforced. The Postgres database is reset by the tests: never point it at real data.
"""

import os
from dataclasses import dataclass

import pyotp
import pytest
from argon2 import PasswordHasher
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app import security
from app.config import settings
from app.db import Base, get_db, get_engine, get_platform_db, get_platform_engine
from app.main import app
from app.models import Membership, PlatformAdmin, Tenant, TenantService, User
from app.provisioning import PLATFORM_ROLE, ROLE, UNSCOPED_TABLES, provision, provision_platform
from app.ratelimit import enquiry_limiter
from app.routers import auth as auth_router
from app.routers import platform as auth_platform
from app.service_catalog import PILOT_SERVICES
from app.whatsapp import client as wa_client

PG_ADMIN_URL = os.environ.get("TEST_PG_ADMIN_URL", "")
PG_APP_PASSWORD = "test-only-app-role-password-0123456789"
PG_PLATFORM_PASSWORD = "test-only-platform-role-password-0123456789"
PASSWORD = "Correct-Horse-Battery-9"


@pytest.fixture(autouse=True)
def isolate_from_real_database(monkeypatch):
    """Tests must never touch a real database, whatever .env or the shell provides."""
    monkeypatch.setattr(settings, "database_url", "")
    monkeypatch.setattr(settings, "migration_database_url", "")
    monkeypatch.setattr(settings, "platform_database_url", "")
    get_engine.cache_clear()
    get_platform_engine.cache_clear()
    yield
    get_engine.cache_clear()
    get_platform_engine.cache_clear()


# ---- legacy fixtures for the enquiries tests (SQLite) ------------------------------------------
@pytest.fixture()
def db_session():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine, expire_on_commit=False)()
    yield session
    session.close()


@pytest.fixture()
def client(db_session):
    enquiry_limiter.reset()
    app.dependency_overrides[get_db] = lambda: db_session
    yield TestClient(app)
    app.dependency_overrides.clear()
    enquiry_limiter.reset()


# ---- Phase 2 environment -----------------------------------------------------------------------
@pytest.fixture(scope="session")
def pg_ready():
    if not PG_ADMIN_URL:
        yield None
        return
    url = make_url(PG_ADMIN_URL)
    assert "test" in (url.database or ""), "TEST_PG_ADMIN_URL must point at a database named *test*"
    from alembic import command
    from alembic.config import Config

    admin = create_engine(PG_ADMIN_URL, isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text("drop schema public cascade"))
        conn.execute(text("create schema public"))
    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", PG_ADMIN_URL)
    command.upgrade(cfg, "head")
    # Managed hosts (Supabase's ensure_rls trigger) switch RLS on for every new table. Reproduce that, so
    # the provisioning policies are exercised here and not first discovered on the hosted database.
    with admin.connect() as conn:
        for table in (*UNSCOPED_TABLES, "platform_admins"):
            conn.execute(text(f"alter table {table} enable row level security"))
    provision(PG_ADMIN_URL, PG_APP_PASSWORD)
    provision_platform(PG_ADMIN_URL, PG_PLATFORM_PASSWORD)
    admin.dispose()
    yield url


@dataclass
class Env:
    client: TestClient
    admin: sessionmaker  # owner-privileged sessions (bypass RLS): for arranging test data
    app_engine: object
    postgres: bool
    factory: sessionmaker | None = None  # app-role sessions, as the background worker uses them
    platform_engine: object = None  # the platform-console role's engine

    def tenant(self, slug="shop-a", services=PILOT_SERVICES, status="active") -> str:
        with self.admin() as db:
            t = Tenant(name=slug.replace("-", " ").title(), slug=slug, status=status)
            db.add(t)
            db.flush()
            for key in services:
                db.add(TenantService(tenant_id=t.id, service_key=key))
            db.commit()
            return t.id

    def user(self, slug, email, role="owner", password=PASSWORD, must_change=False, status="active") -> str:
        with self.admin() as db:
            tenant = db.query(Tenant).filter_by(slug=slug).one()
            u = User(
                email=email,
                name=email.split("@")[0].title(),
                password_hash=security.hash_password(password),
                must_change_password=must_change,
                status=status,
            )
            db.add(u)
            db.flush()
            db.add(Membership(tenant_id=tenant.id, user_id=u.id, role=role))
            db.commit()
            return u.id

    def login(self, email, password=PASSWORD) -> dict:
        r = self.client.post("/api/v1/auth/login", json={"email": email, "password": password})
        assert r.status_code == 200, r.text
        return r.json()

    def headers(self, email, password=PASSWORD) -> dict:
        return {"Authorization": f"Bearer {self.login(email, password)['access_token']}"}

    def platform_admin(
        self,
        email="admin@jasiri.example.com",
        password=PASSWORD,
        mfa=True,
        must_change=False,
        status="active",
    ) -> str | None:
        """Create a platform administrator. Returns the TOTP secret when two-step verification is on."""
        secret = security.new_totp_secret() if mfa else None
        with self.admin() as db:
            db.add(
                PlatformAdmin(
                    email=email,
                    name="Platform Admin",
                    password_hash=security.hash_password(password),
                    must_change_password=must_change,
                    mfa_enabled=mfa,
                    mfa_secret_enc=security.encrypt_secret(secret) if secret else None,
                    status=status,
                )
            )
            db.commit()
        return secret

    def platform_login(self, email="admin@jasiri.example.com", password=PASSWORD, secret=None) -> dict:
        """Sign in to the console, passing the second step with a fresh code when there is one."""
        r = self.client.post("/api/v1/platform/auth/login", json={"email": email, "password": password})
        assert r.status_code == 200, r.text
        body = r.json()
        if body.get("mfa_required"):
            assert secret, "admin has two-step verification: pass its secret"
            with self.admin() as db:  # simulate time passing so the previous code is not a replay
                db.query(PlatformAdmin).filter_by(email=email).update({"mfa_last_step": None})
                db.commit()
            r = self.client.post(
                "/api/v1/platform/auth/mfa/verify",
                json={"mfa_token": body["mfa_token"], "code": pyotp.TOTP(secret).now()},
            )
            assert r.status_code == 200, r.text
            body = r.json()
        return body

    def platform_headers(self, email="admin@jasiri.example.com", secret=None, password=PASSWORD) -> dict:
        body = self.platform_login(email, password, secret)
        assert body["scope"] == "full", body
        return {"Authorization": f"Bearer {body['access_token']}"}

    def rows(self, model, **filters):
        with self.admin() as db:
            return db.query(model).filter_by(**filters).all()


@pytest.fixture(params=["sqlite"] + (["postgres"] if PG_ADMIN_URL else []))
def env(request, monkeypatch, pg_ready):
    cheap = PasswordHasher(time_cost=1, memory_cost=8, parallelism=1)  # fast hashing in tests only
    monkeypatch.setattr(security, "_hasher", cheap)
    monkeypatch.setattr(security, "_DUMMY_HASH", cheap.hash("dummy"))
    monkeypatch.setattr(settings, "secret_key", "test-secret-key-that-is-at-least-32-chars")
    monkeypatch.setattr(settings, "resend_api_key", "")
    monkeypatch.setattr(settings, "notify_email_to", "")
    monkeypatch.setattr(settings, "meta_app_secret", "test-meta-app-secret")
    monkeypatch.setattr(settings, "meta_verify_token", "test-verify-token")
    monkeypatch.setattr(settings, "whatsapp_send_mode", "dry_run")
    monkeypatch.setattr(settings, "worker_inline", False)
    wa_client._dry_run.sent.clear()
    enquiry_limiter.reset()
    auth_router.login_limiter.reset()

    postgres = request.param == "postgres"
    if postgres:
        admin_engine = create_engine(PG_ADMIN_URL)
        with admin_engine.begin() as conn:
            names = ", ".join(f'"{t.name}"' for t in Base.metadata.sorted_tables)
            conn.execute(text(f"truncate {names} restart identity cascade"))
        app_url = make_url(PG_ADMIN_URL).set(username=ROLE, password=PG_APP_PASSWORD)
        app_engine = create_engine(app_url)
    else:
        admin_engine = app_engine = create_engine(
            "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
        )
        Base.metadata.create_all(admin_engine)

    factory = sessionmaker(bind=app_engine, expire_on_commit=False)
    if postgres:
        platform_url = make_url(PG_ADMIN_URL).set(username=PLATFORM_ROLE, password=PG_PLATFORM_PASSWORD)
        platform_engine = create_engine(platform_url)
    else:
        platform_engine = app_engine
    platform_factory = sessionmaker(bind=platform_engine, expire_on_commit=False)

    def override():
        session = factory()
        try:
            yield session
        finally:
            session.close()

    def platform_override():
        session = platform_factory()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = override
    app.dependency_overrides[get_platform_db] = platform_override
    auth_platform.platform_limiter.reset()
    yield Env(
        TestClient(app),
        sessionmaker(bind=admin_engine, expire_on_commit=False),
        app_engine,
        postgres,
        factory,
        platform_engine,
    )
    app.dependency_overrides.clear()
    if postgres:
        app_engine.dispose()
        platform_engine.dispose()
        admin_engine.dispose()


__all__ = ["Env", "PASSWORD", "Session"]
