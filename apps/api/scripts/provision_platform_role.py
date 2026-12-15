"""Create or update the limited database role used by the platform-admin console. Idempotent.

Run with the admin connection after migrations (0007 adds the table it needs), and again after any
migration that adds a table:

    PLATFORM_DB_PASSWORD='<new strong password, >= 24 chars>' python scripts/provision_platform_role.py

Then set PLATFORM_DATABASE_URL on the API host to a connection string for role jasirihub_platform with that
password. Until it is set the console answers 503. The privileges live in app/provisioning.py
(PLATFORM_GRANTS): this role can manage tenants, owners and entitlements but cannot read catalogue,
orders, customers or messages. It is a different role from the tenant-facing one on purpose.
"""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.provisioning import PLATFORM_ROLE, provision_platform  # noqa: E402


def main() -> None:
    url = os.environ.get("MIGRATION_DATABASE_URL") or os.environ.get("DATABASE_URL", "")
    password = os.environ.get("PLATFORM_DB_PASSWORD", "")
    if not url or len(password) < 24:
        sys.exit("Set MIGRATION_DATABASE_URL (admin) and PLATFORM_DB_PASSWORD (>= 24 characters).")
    print(f"Role {PLATFORM_ROLE} {provision_platform(url, password)}.")


if __name__ == "__main__":
    main()
