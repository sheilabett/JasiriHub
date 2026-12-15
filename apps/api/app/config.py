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
    # Owner notification for new enquiries (Resend HTTPS API; SMTP is blocked on free hosts).
    resend_api_key: str = ""
    notify_email_to: str = ""
    notify_email_from: str = "JasiriHub <onboarding@resend.dev>"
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
    # Enquiry form abuse limits (per client IP, per process).
    enquiry_rate_limit: int = 5
    enquiry_rate_window_seconds: int = 3600

    model_config = SettingsConfigDict(
        env_file=REPOSITORY_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()
