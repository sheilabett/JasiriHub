import base64
import hashlib
import re
import secrets
import time
from datetime import UTC, datetime, timedelta

import jwt
import pyotp
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from cryptography.fernet import Fernet, InvalidToken

from app.config import settings

_hasher = PasswordHasher()  # Argon2id with library defaults
# Verified against when the account does not exist, so response time does not reveal valid emails.
_DUMMY_HASH = _hasher.hash("dummy-password-for-timing")

_COMMON = {
    "password1234",
    "123456789012",
    "qwertyuiop12",
    "iloveyou1234",
    "administrator",
    "welcome12345",
    "letmein12345",
    "changeme1234",
    "kenya2026kenya",
    "passwordpassword",
}
_TEMP_ALPHABET = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789"


class AuthNotConfigured(RuntimeError):
    pass


def _key() -> str:
    if len(settings.secret_key) < 32:
        raise AuthNotConfigured("SECRET_KEY is not configured (needs at least 32 characters)")
    return settings.secret_key


def auth_configured() -> bool:
    return len(settings.secret_key) >= 32


# ---- passwords -------------------------------------------------------------------------------
def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    try:
        return _hasher.verify(password_hash or _DUMMY_HASH, password) and password_hash is not None
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def password_problem(password: str, email: str = "", *, strict: bool = False) -> str | None:
    """Return a human-readable reason the password is unacceptable, or None.

    Business users: at least 6 characters and one capital letter. Platform administrators (`strict`)
    keep the 12-character rule, because they can create and suspend every business.
    """
    minimum = 12 if strict else 6
    if len(password) < minimum:
        return f"Use at least {minimum} characters."
    if not strict and not any(c.isupper() for c in password):
        return "Include at least one capital letter."
    if len(password) > 200:
        return "Password is too long."
    local = email.split("@")[0].lower()
    if password.lower() in _COMMON or (len(local) >= 4 and local in password.lower()):
        return "Choose a password that is harder to guess and does not contain your email name."
    if len(set(password)) < 5:
        return "Use a mix of different characters."
    return None


INVITE_TTL_HOURS = 48


def new_invite_token() -> tuple[str, str]:
    """A single-use invitation token. Only its hash is stored, so the database never holds a usable link."""
    token = secrets.token_urlsafe(32)
    return token, hash_invite_token(token)


def hash_invite_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def temporary_password(length: int = 16) -> str:
    return "".join(secrets.choice(_TEMP_ALPHABET) for _ in range(length))


# ---- access tokens ---------------------------------------------------------------------------
def create_access_token(
    user_id: str, tenant_id: str, role: str, must_change_password: bool
) -> tuple[str, int]:
    now = datetime.now(UTC)
    ttl = settings.access_token_minutes * 60
    payload = {
        "typ": "access",
        "sub": user_id,
        "tid": tenant_id,
        "role": role,
        "mcp": must_change_password,
        "iat": now,
        "exp": now + timedelta(seconds=ttl),
    }
    return jwt.encode(payload, _key(), algorithm="HS256"), ttl


def create_mfa_token(user_id: str, tenant_id: str) -> str:
    now = datetime.now(UTC)
    payload = {"typ": "mfa", "sub": user_id, "tid": tenant_id, "iat": now, "exp": now + timedelta(minutes=5)}
    return jwt.encode(payload, _key(), algorithm="HS256")


def create_platform_token(admin_id: str, scope: str) -> tuple[str, int]:
    """Platform-admin access token. Its own type, so a tenant token can never be used on the console
    and vice versa. Scope 'setup' only reaches password change and two-step enrolment; 'full' needs both."""
    now = datetime.now(UTC)
    ttl = settings.platform_token_minutes * 60
    payload = {
        "typ": "platform",
        "sub": admin_id,
        "scp": scope,
        "iat": now,
        "exp": now + timedelta(seconds=ttl),
    }
    return jwt.encode(payload, _key(), algorithm="HS256"), ttl


def create_platform_mfa_token(admin_id: str) -> str:
    now = datetime.now(UTC)
    payload = {"typ": "platform_mfa", "sub": admin_id, "iat": now, "exp": now + timedelta(minutes=5)}
    return jwt.encode(payload, _key(), algorithm="HS256")


def decode_token(token: str, expected_type: str) -> dict | None:
    try:
        payload = jwt.decode(token, _key(), algorithms=["HS256"], options={"require": ["exp", "sub", "typ"]})
    except jwt.PyJWTError:
        return None
    return payload if payload.get("typ") == expected_type else None


# ---- refresh tokens (opaque, stored hashed) --------------------------------------------------
def new_refresh_token() -> tuple[str, str]:
    token = secrets.token_urlsafe(48)
    return token, hash_token(token)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


# ---- MFA (TOTP) ------------------------------------------------------------------------------
def _fernet() -> Fernet:
    digest = hashlib.sha256(b"jasirihub-mfa-v1|" + _key().encode()).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt_secret(plain: str) -> str:
    return _fernet().encrypt(plain.encode()).decode()


def decrypt_secret(token: str) -> str | None:
    try:
        return _fernet().decrypt(token.encode()).decode()
    except InvalidToken:
        return None


def new_totp_secret() -> str:
    return pyotp.random_base32()


def totp_uri(secret: str, email: str) -> str:
    return pyotp.TOTP(secret).provisioning_uri(name=email, issuer_name="JasiriHub")


def verify_totp(secret: str, code: str, last_step: int | None) -> int | None:
    """Return the accepted time step, or None. Rejects replay of an already-used step."""
    code = re.sub(r"\s", "", code)
    if not re.fullmatch(r"\d{6}", code):
        return None
    totp = pyotp.TOTP(secret)
    now_step = int(time.time()) // 30
    for step in (now_step - 1, now_step, now_step + 1):  # one step of clock drift either way
        if last_step is not None and step <= last_step:
            continue
        if secrets.compare_digest(totp.at(step * 30), code):
            return step
    return None
