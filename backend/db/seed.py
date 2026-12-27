"""Controlled idempotent admin account seeder (credentials strictly from env)."""

from __future__ import annotations

import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import func, select

from core.security import get_password_hash
from db.models import User, UserRole
from db.session import dispose_engine, get_session_factory


async def seed_admin() -> None:
    email = (os.getenv("ADMIN_EMAIL") or "").strip().lower()
    password = (os.getenv("ADMIN_PASSWORD") or "").strip()
    if not email or not password:
        raise RuntimeError(
            "ADMIN_EMAIL and ADMIN_PASSWORD must be set in environment to seed an admin account."
        )

    session_factory = get_session_factory()
    async with session_factory() as db:
        res = await db.execute(select(User).where(func.lower(User.email) == email))
        existing = res.scalar_one_or_none()
        if existing is not None:
            print(f"Admin account already exists for {email} (role={existing.role.value}).")
            return

        admin = User(
            name="Krikbuzz Live Admin",
            email=email,
            hashed_password=get_password_hash(password),
            role=UserRole.admin,
            is_active=True,
        )
        db.add(admin)
        await db.commit()
        print(f"Created admin account: {email}")


async def main() -> None:
    try:
        await seed_admin()
    finally:
        await dispose_engine()


if __name__ == "__main__":
    asyncio.run(main())
