"""Sign-up, sign-in and the ownership guard every other route depends on."""

from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable
from typing import Protocol

from fastapi import APIRouter, Depends, HTTPException
from fastapi_users import FastAPIUsers
from fastapi_users.authentication import AuthenticationBackend, BearerTransport, JWTStrategy

from harness.adapters.auth.users import (
    User,
    UserCreate,
    UserRead,
    UserSessions,
    user_manager_dependency,
)

TOKEN_LIFETIME_SECONDS = 3600


class ThreadOwners(Protocol):
    async def owner_of(self, thread_id: str) -> uuid.UUID | None:
        """The owner's id, or None when the thread does not exist."""
        ...


class Auth:
    """Routers plus the two dependencies other routes use.

    `current_user_id`: 401 without a valid token.
    `require_owner`: 401 without a valid token, 404 unless the thread belongs to the caller.
    Artifact, approval and step routes call their store with `current_user_id`; every store read
    filters by user, so another person's id reads as missing and the route answers 404.
    """

    def __init__(self, sessions: UserSessions, owners: ThreadOwners, jwt_secret: str) -> None:
        def strategy() -> JWTStrategy[User, uuid.UUID]:
            return JWTStrategy(secret=jwt_secret, lifetime_seconds=TOKEN_LIFETIME_SECONDS)

        backend: AuthenticationBackend[User, uuid.UUID] = AuthenticationBackend(
            name="jwt", transport=BearerTransport(tokenUrl="auth/login"), get_strategy=strategy
        )
        self._users: FastAPIUsers[User, uuid.UUID] = FastAPIUsers(
            user_manager_dependency(sessions), [backend]
        )
        self._owners = owners
        self._current_user = self._users.current_user(active=True)

    def router(self) -> APIRouter:
        router = APIRouter()
        router.include_router(
            self._users.get_auth_router(self._users.authenticator.backends[0]),
            prefix="/auth",
            tags=["auth"],
        )
        router.include_router(
            self._users.get_register_router(UserRead, UserCreate), prefix="/auth", tags=["auth"]
        )
        current = self._current_user

        @router.get("/auth/me", tags=["auth"])
        async def me(user: User = Depends(current)) -> UserRead:  # pyright: ignore[reportUnusedFunction]  # noqa: B008
            """The signed-in person, for the sidebar's user menu."""
            return UserRead.model_validate(user)

        return router

    @property
    def current_user_id(self) -> Callable[..., Awaitable[uuid.UUID]]:
        current = self._current_user

        async def dependency(user: User = Depends(current)) -> uuid.UUID:  # noqa: B008
            return user.id

        return dependency

    @property
    def require_owner(self) -> Callable[..., Awaitable[uuid.UUID]]:
        """Dependency for routes with a `thread_id` path or query parameter. Returns the user id."""
        owners = self._owners
        current = self.current_user_id

        async def dependency(thread_id: str, user_id: uuid.UUID = Depends(current)) -> uuid.UUID:  # noqa: B008
            if await owners.owner_of(thread_id) != user_id:
                raise HTTPException(status_code=404, detail="not found")
            return user_id

        return dependency


def not_found(what: str) -> HTTPException:
    """The one 404 every guarded route returns, so a missing row and someone else's look alike."""
    return HTTPException(status_code=404, detail=f"{what} not found")


__all__ = ["Auth", "ThreadOwners", "not_found"]
