"""Database setup and password-prompted account management for local operators."""

import argparse
import getpass

from alembic import command
from alembic.config import Config
from pydantic import ValidationError
from sqlalchemy import func, select

from backend.core.config import PROJECT_ROOT, Settings
from backend.core.security import hash_password
from backend.database import Database
from backend.models import User, WorkshopSettings
from backend.schemas.domain import UserCreate
from backend.services.repairs import audit


def migrate():
    command.upgrade(Config(str(PROJECT_ROOT / "alembic.ini")), "head")


def read_password(prompt="Password (12–128 characters): "):
    password = getpass.getpass(prompt)
    if not 12 <= len(password) <= 128:
        raise ValueError("Use a password between 12 and 128 characters.")
    if getpass.getpass("Confirm password: ") != password:
        raise ValueError("Passwords do not match.")
    return password


def main():
    parser = argparse.ArgumentParser(description="Teftendo ServiceHub maintenance")
    parser.add_argument(
        "command",
        choices=[
            "init-db",
            "create-admin",
            "create-viewer",
            "reset-password",
            "seed-demo",
            "seed-inventory",
            "seed-finance",
        ],
    )
    args = parser.parse_args()
    try:
        migrate()
        if args.command == "init-db":
            print("Database schema is ready. No demonstration data was added.")
            return
        if args.command == "seed-demo":
            from scripts.seed_demo import run

            run()
            return
        if args.command == "seed-inventory":
            from scripts.seed_inventory import run

            run()
            return
        if args.command == "seed-finance":
            from scripts.seed_finance import run

            run()
            return
        database = Database(Settings().database_url)
        try:
            with database.session_factory() as db:
                db.connection(execution_options={"sqlite_begin_mode": "IMMEDIATE"})
                email = input("Employee email: ").strip().lower()
                if args.command == "reset-password":
                    from sqlalchemy import delete

                    from backend.models import LoginSession

                    person = db.scalar(select(User).where(User.email == email))
                    if not person:
                        raise ValueError("Employee not found.")
                    person.password_hash = hash_password(
                        read_password("New password (12–128 characters): ")
                    )
                    db.execute(delete(LoginSession).where(LoginSession.user_id == person.id))
                    audit(db, None, "auth.password_reset", "user", person.id)
                    db.commit()
                    print("Password updated; previous sessions revoked.")
                    return
                if args.command == "create-viewer":
                    settings = db.get(WorkshopSettings, 1)
                    if not settings.is_demo:
                        raise ValueError("Viewer accounts can be created only for a demo database.")
                    if not email.endswith("@example.com"):
                        raise ValueError("Use a fictional example.com email for the demo viewer.")
                    if db.scalar(select(User).where(User.email == email)):
                        raise ValueError("An employee with that email already exists.")
                    data = UserCreate(
                        email=email,
                        name=input("Full name: "),
                        role="viewer",
                        password=read_password(),
                    )
                    person = User(
                        email=str(data.email).lower(),
                        name=data.name,
                        role="viewer",
                        password_hash=hash_password(data.password),
                    )
                    db.add(person)
                    db.flush()
                    audit(db, None, "user.viewer_created", "user", person.id)
                    db.commit()
                    print("Read-only demo viewer created. Sign in at /login.")
                    return
                if db.scalar(select(func.count()).select_from(User).where(User.role == "admin")):
                    raise ValueError(
                        "An administrator already exists. Add employees from the Team page."
                    )
                data = UserCreate(
                    email=email, name=input("Full name: "), role="admin", password=read_password()
                )
                person = User(
                    email=str(data.email).lower(),
                    name=data.name,
                    role="admin",
                    password_hash=hash_password(data.password),
                )
                db.add(person)
                db.flush()
                audit(db, None, "user.bootstrapped", "user", person.id)
                db.commit()
                print("Administrator created. Sign in at /login.")
        finally:
            database.dispose()
    except (ValueError, ValidationError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
