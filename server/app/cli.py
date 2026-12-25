"""Server commands: ``python -m app.cli <command>``."""

import argparse
import getpass
import json
import sys

from sqlalchemy import select

from app import clock, security
from app.db import system_session, user_session
from app.enums import Role, ScanTrigger
from app.models import Profile, User


def create_admin(email: str) -> None:
    """Make a verified admin, or promote an existing user."""
    with system_session() as session:
        user = session.scalar(select(User).where(User.email == email))
        if user:
            if user.email_verified_at is None:
                sys.exit("This address signed up but never confirmed its code. Do that first.")
            user.role = Role.admin
            session.commit()
            print(f"{email} is now an admin.")
            return
        password = getpass.getpass("Password (10 or more characters): ")
        if len(password) < 10:
            sys.exit("Use 10 or more characters.")
        if password != getpass.getpass("Again: "):
            sys.exit("The two passwords differ.")
        user = User(
            email=email,
            email_verified_at=clock.now(),
            password_hash=security.hash_password(password),
            role=Role.admin,
            consent_version="server-setup",
            consent_at=clock.now(),
        )
        session.add(user)
        session.commit()
        user_id = user.id
    with user_session(user_id) as session:
        session.add(Profile(user_id=user_id))
        session.commit()
    print(f"Created admin {email}.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("create-admin").add_argument("email")
    commands.add_parser("seed-sources", help="Add the starting sources that are missing")
    commands.add_parser("scan", help="Scan every enabled source now")
    commands.add_parser("openapi", help="Print the API description")
    args = parser.parse_args()

    if args.command == "create-admin":
        create_admin(args.email)
    elif args.command == "seed-sources":
        from app.scanner.runner import seed_sources

        print(f"Added {seed_sources()} sources.")
    elif args.command == "scan":
        from app.scanner.runner import run_scan

        print(f"Scan {run_scan(ScanTrigger.manual)} finished.")
    elif args.command == "openapi":
        from app.main import app

        print(json.dumps(app.openapi(), indent=2))


if __name__ == "__main__":
    main()
