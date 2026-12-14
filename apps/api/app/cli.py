"""Operator tool: list website enquiries until the Phase 2 dashboard exists.

python -m app.cli list [--status new]
python -m app.cli mark <id> <status>
"""

import argparse

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_engine
from app.models import Enquiry

STATUSES = ("new", "contacted", "closed", "spam")


def main() -> None:
    parser = argparse.ArgumentParser(prog="app.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    list_cmd = sub.add_parser("list")
    list_cmd.add_argument("--status", default=None, choices=STATUSES)
    mark_cmd = sub.add_parser("mark")
    mark_cmd.add_argument("id")
    mark_cmd.add_argument("status", choices=STATUSES)
    args = parser.parse_args()

    with Session(get_engine()) as db:
        if args.command == "list":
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
