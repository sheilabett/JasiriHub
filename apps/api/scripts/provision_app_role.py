"""Create or update the least-privilege PostgreSQL role the API runs as. Idempotent.

Run with the admin connection (MIGRATION_DATABASE_URL) after migrations, and again after any
migration that adds a table the API must access:

    APP_DB_PASSWORD='<new password>' python scripts/provision_app_role.py

Privileges: SELECT/INSERT/UPDATE on enquiries only. No DELETE, no DDL, no other tables.
RLS is enabled on the table, so the role is granted access through an explicit policy.
"""

import os
import sys

import psycopg
from psycopg import sql

ROLE = "jasirihub_app"
TABLES = ["enquiries"]  # extend as the API gains tables, with the exact privileges needed


def main() -> None:
    url = os.environ.get("MIGRATION_DATABASE_URL") or os.environ.get("DATABASE_URL", "")
    password = os.environ.get("APP_DB_PASSWORD", "")
    if not url or len(password) < 24:
        sys.exit("Set MIGRATION_DATABASE_URL (admin) and APP_DB_PASSWORD (>= 24 characters).")
    url = url.replace("postgresql+psycopg://", "postgresql://", 1)

    role = sql.Identifier(ROLE)
    with psycopg.connect(url, autocommit=True) as conn, conn.cursor() as cur:
        cur.execute("select exists (select 1 from pg_roles where rolname = %s)", (ROLE,))
        exists = cur.fetchone()[0]
        verb = "ALTER" if exists else "CREATE"
        cur.execute(
            sql.SQL(
                f"{verb} ROLE {{}} WITH LOGIN PASSWORD {{}} NOSUPERUSER NOCREATEDB NOCREATEROLE "
                "NOINHERIT CONNECTION LIMIT 20"
            ).format(role, sql.Literal(password))
        )
        cur.execute("select current_database()")
        db = sql.Identifier(cur.fetchone()[0])
        cur.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(db, role))
        cur.execute(sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(role))
        for table in TABLES:
            t = sql.Identifier(table)
            cur.execute(sql.SQL("REVOKE ALL ON TABLE {} FROM {}").format(t, role))
            cur.execute(sql.SQL("GRANT SELECT, INSERT, UPDATE ON TABLE {} TO {}").format(t, role))
            cur.execute(sql.SQL("DROP POLICY IF EXISTS app_access ON {}").format(t))
            cur.execute(
                sql.SQL("CREATE POLICY app_access ON {} FOR ALL TO {} USING (true) WITH CHECK (true)").format(
                    t, role
                )
            )
    print(f"Role {ROLE} {'updated' if exists else 'created'}.")


if __name__ == "__main__":
    main()
