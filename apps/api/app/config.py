from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

REPOSITORY_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    app_name: str = "JasiriHub API"
    app_env: str = "local"
    cors_origins: str = "http://localhost:5173"
    log_level: str = "INFO"
    database_url: str = ""
    # Admin/owner connection used only by Alembic migrations and role provisioning.
    # Falls back to database_url when empty (e.g. local development).
    migration_database_url: str = ""
    # Connection for the platform-admin web console, as the dedicated limited role jasirihub_platform
    # (never the tenant-facing role and never the owner role). The console answers 503 until set.
    platform_database_url: str = ""
    platform_token_minutes: int = 20
    # Owner notification for new enquiries (Resend HTTPS API; SMTP is blocked on free hosts).
    resend_api_key: str = ""
    notify_email_to: str = ""
    notify_email_from: str = "JasiriHub <onboarding@resend.dev>"
    # Self-serve signup. Prices and payment instructions are plain text shown to the business.
    plan_standard_price: str = ""
    plan_premium_price: str = ""
    signup_payment_instructions: str = ""
    trial_hours: int = 24
    signup_ip_limit: int = 5
    signup_ip_window_seconds: int = 3600
    # Where owners open their invitation link (hash-routed single-page app).
    dashboard_url: str = "https://sheilabett.github.io/JasiriHub/dashboard/"
    # Authentication. SECRET_KEY signs access tokens and derives the key that encrypts MFA secrets.
    # Auth endpoints return 503 until it is set (>= 32 characters). Rotating it logs everyone out and
    # invalidates enrolled MFA secrets.
    secret_key: str = ""
    access_token_minutes: int = 15
    refresh_token_days: int = 14
    login_max_failures: int = 5
    login_lockout_minutes: int = 15
    login_ip_limit: int = 30
    login_ip_window_seconds: int = 900
    # WhatsApp (Meta Cloud API). The app secret signs webhooks; the verify token answers Meta's GET challenge.
    meta_app_secret: str = ""
    meta_verify_token: str = ""
    meta_graph_version: str = "v21.0"
    # dry_run: record replies but never call Meta. live: really send. Switch to live deliberately.
    whatsapp_send_mode: str = "dry_run"
    worker_inline: bool = False  # run the background worker in the API process (single-instance hosting)
    worker_poll_seconds: float = 2.0
    event_max_attempts: int = 6
    # Enquiry form abuse limits (per client IP, per process).
    enquiry_rate_limit: int = 5
    enquiry_rate_window_seconds: int = 3600

    model_config = SettingsConfigDict(
        env_file=REPOSITORY_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()
