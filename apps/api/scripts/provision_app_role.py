"""Create or update the least-privilege role the API runs as. Idempotent.

Run with the admin connection after migrations, and again after any migration that adds a table:

    APP_DB_PASSWORD='<new strong password, >= 24 chars>' python scripts/provision_app_role.py

The privileges live in app/provisioning.py (GRANTS).
"""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.provisioning import ROLE, provision  # noqa: E402


def main() -> None:
    url = os.environ.get("MIGRATION_DATABASE_URL") or os.environ.get("DATABASE_URL", "")
    password = os.environ.get("APP_DB_PASSWORD", "")
    if not url or len(password) < 24:
        sys.exit("Set MIGRATION_DATABASE_URL (admin) and APP_DB_PASSWORD (>= 24 characters).")
    print(f"Role {ROLE} {provision(url, password)}.")


if __name__ == "__main__":
    main()
