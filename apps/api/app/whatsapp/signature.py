import hashlib
import hmac


def valid_signature(app_secret: str, raw_body: bytes, header: str | None) -> bool:
    """Check Meta's `X-Hub-Signature-256: sha256=<hex>` header against the raw request bytes."""
    if not app_secret or not header or not header.startswith("sha256="):
        return False
    expected = hmac.new(app_secret.encode(), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, header[len("sha256=") :].strip().lower())


def sign(app_secret: str, raw_body: bytes) -> str:
    """Compute the header value (used by tests and local simulators)."""
    return "sha256=" + hmac.new(app_secret.encode(), raw_body, hashlib.sha256).hexdigest()
