"""Create the first admin account on a fresh database.

Production never seeds demo users, so the first admin has to be created once with this script.
It only adds an account. It never deletes or changes existing data and refuses to run if
the email or phone is already registered.

Usage (from the backend folder, with the production .env in place):

    python scripts/create_admin.py --email you@company.com --phone +919000000000 --name "Your Name"

The password is read from the ADMIN_PASSWORD environment variable, or asked for with a hidden
prompt. It is never accepted on the command line, where it would be saved in shell history.
"""

import argparse
import asyncio
import getpass
import os
import sys
import uuid

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import or_, select  # noqa: E402

from app.core.database import AsyncSessionLocal  # noqa: E402
from app.core.security import get_password_hash  # noqa: E402
from app.models.user import User, UserRole  # noqa: E402

MIN_PASSWORD_LENGTH = 12


def read_password() -> str:
    password = os.environ.get("ADMIN_PASSWORD")
    if not password:
        password = getpass.getpass("Admin password: ")
        if password != getpass.getpass("Repeat password: "):
            raise SystemExit("The passwords do not match.")
    if len(password) < MIN_PASSWORD_LENGTH:
        raise SystemExit(f"Use a password of at least {MIN_PASSWORD_LENGTH} characters.")
    return password


async def create_admin(email: str, phone: str, name: str, password: str) -> str:
    async with AsyncSessionLocal() as db:
        existing = await db.execute(select(User.id).where(or_(User.email == email, User.phone == phone)))
        if existing.first():
            raise SystemExit("An account with this email or phone already exists. Nothing was changed.")

        admin = User(
            id=f"u_admin_{uuid.uuid4().hex[:8]}",
            email=email,
            phone=phone,
            name=name,
            hashed_password=get_password_hash(password),
            role=UserRole.ADMIN,
            is_active=True,
            is_verified=True,
            saved_addresses=[],
        )
        db.add(admin)
        await db.commit()
        return admin.id


def main() -> None:
    parser = argparse.ArgumentParser(description="Create the first MaterialHub admin account.")
    parser.add_argument("--email", required=True)
    parser.add_argument("--phone", required=True)
    parser.add_argument("--name", required=True)
    args = parser.parse_args()

    admin_id = asyncio.run(create_admin(args.email.strip(), args.phone.strip(), args.name.strip(), read_password()))
    print(f"Admin account created: {admin_id} ({args.email}). You can sign in to the admin panel now.")


if __name__ == "__main__":
    main()
