"""The users table, its schemas and the user manager (FastAPI Users on SQLAlchemy)."""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator, Callable

from fastapi import Depends
from fastapi_users import BaseUserManager, UUIDIDMixin, schemas
from fastapi_users.db import SQLAlchemyBaseUserTableUUID, SQLAlchemyUserDatabase
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass


class User(SQLAlchemyBaseUserTableUUID, Base):
    __tablename__ = "users"


class UserRead(schemas.BaseUser[uuid.UUID]):
    pass


class UserCreate(schemas.BaseUserCreate):
    pass


class UserUpdate(schemas.BaseUserUpdate):
    pass


class UserManager(UUIDIDMixin, BaseUserManager[User, uuid.UUID]):
    """No password reset or email verification in this package, so no secrets are needed here."""


def sqlalchemy_url(database_url: str) -> str:
    """HARNESS_DATABASE_URL is a plain postgresql:// URL; SQLAlchemy needs the asyncpg driver."""
    for prefix in ("postgresql://", "postgres://"):
        if database_url.startswith(prefix):
            return "postgresql+asyncpg://" + database_url.removeprefix(prefix)
    return database_url


class UserSessions:
    """Opens one SQLAlchemy session per request. Owns its engine; no module-level state."""

    def __init__(self, database_url: str) -> None:
        self._engine = create_async_engine(sqlalchemy_url(database_url))
        self._maker = async_sessionmaker(self._engine, expire_on_commit=False)

    async def session(self) -> AsyncIterator[AsyncSession]:
        async with self._maker() as session:
            yield session

    async def dispose(self) -> None:
        await self._engine.dispose()


def user_manager_dependency(
    sessions: UserSessions,
) -> Callable[..., AsyncIterator[UserManager]]:
    """Build the `get_user_manager` dependency FastAPI Users expects, bound to `sessions`."""

    async def get_user_db(
        session: AsyncSession = Depends(sessions.session),  # noqa: B008
    ) -> AsyncIterator[SQLAlchemyUserDatabase[User, uuid.UUID]]:
        yield SQLAlchemyUserDatabase(session, User)

    async def get_user_manager(
        user_db: SQLAlchemyUserDatabase[User, uuid.UUID] = Depends(get_user_db),  # noqa: B008
    ) -> AsyncIterator[UserManager]:
        yield UserManager(user_db)

    return get_user_manager
