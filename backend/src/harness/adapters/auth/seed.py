"""Seed the two demo users. `python -m harness.adapters.auth.seed`.

Passwords come from HARNESS_FOUNDER_PASSWORD and HARNESS_COLLEAGUE_PASSWORD. When one is unset a
random one is made and printed once, here, to the person running the script.
"""

from __future__ import annotations

import asyncio
import os
import secrets
import sys
from collections.abc import Mapping

from fastapi_users.db import SQLAlchemyUserDatabase
from sqlalchemy.ext.asyncio import AsyncSession

from harness.adapters.auth.users import (
    User,
    UserManager,
    UserSessions,
)

DEMO_USERS: Mapping[str, str] = {
    "founder@demo.local": "HARNESS_FOUNDER_PASSWORD",
    "colleague@demo.local": "HARNESS_COLLEAGUE_PASSWORD",
}


async def seed(sessions: UserSessions, env: Mapping[str, str]) -> dict[str, str | None]:
    """Create missing demo users. Returns email -> generated password (None if from env or kept)."""
    generated: dict[str, str | None] = {}
    async for session in sessions.session():
        manager = _manager(session)
        for email, var in DEMO_USERS.items():
            from_env = env.get(var) or None  # an empty variable counts as unset
            made = from_env is None
            password = from_env or secrets.token_urlsafe(12)
            if await manager.user_db.get_by_email(email) is not None:
                generated[email] = None
                continue
            # Straight to the user database: the e-mail validator in UserCreate rejects `.local`.
            await manager.user_db.create(
                {"email": email, "hashed_password": manager.password_helper.hash(password)}
            )
            generated[email] = password if made else None
    return generated


def _manager(session: AsyncSession) -> UserManager:
    return UserManager(SQLAlchemyUserDatabase(session, User))


async def main() -> int:
    url = os.environ.get("HARNESS_DATABASE_URL")
    if url is None:
        print("HARNESS_DATABASE_URL is not set", file=sys.stderr)
        return 2
    sessions = UserSessions(url)
    try:
        generated = await seed(sessions, os.environ)
    finally:
        await sessions.dispose()
    for email, password in generated.items():
        if password is not None:
            print(f"{email} password (shown once): {password}")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
