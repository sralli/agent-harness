"""Startup settings, read once from the environment and passed explicitly."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Literal

from pydantic import BaseModel, ConfigDict, SecretStr

from harness.domain.errors import MissingSetting
from harness.domain.types import ExecutionMode

JWT_SECRET_VAR = "HARNESS_JWT_SECRET"
DATABASE_URL_VAR = "HARNESS_DATABASE_URL"
MODEL_MODE_VAR = "HARNESS_MODEL_MODE"
EXECUTION_MODE_VAR = "HARNESS_EXECUTION_MODE"
MIN_JWT_SECRET_BYTES = 32


def execution_mode(environ: Mapping[str, str]) -> ExecutionMode:
    """`code` (default) or `tools`. Anything else fails at startup, never silently falls back."""
    raw = environ.get(EXECUTION_MODE_VAR, "").strip() or ExecutionMode.CODE.value
    try:
        return ExecutionMode(raw)
    except ValueError:
        raise MissingSetting(f"{EXECUTION_MODE_VAR} must be code or tools, not {raw!r}") from None


class Settings(BaseModel):
    model_config = ConfigDict(frozen=True)

    jwt_secret: SecretStr
    database_url: str
    model_mode: Literal["fake", "replay", "live"] = "fake"
    execution_mode: ExecutionMode = ExecutionMode.CODE

    @classmethod
    def from_env(cls, environ: Mapping[str, str]) -> Settings:
        """Both values are required and have no default; a missing one fails at startup."""
        secret = environ.get(JWT_SECRET_VAR, "").strip()
        if not secret:
            raise MissingSetting(f"{JWT_SECRET_VAR} is not set")
        if len(secret.encode()) < MIN_JWT_SECRET_BYTES:
            raise MissingSetting(
                f"{JWT_SECRET_VAR} must be at least {MIN_JWT_SECRET_BYTES} bytes "
                "(for example: openssl rand -hex 32)"
            )
        url = environ.get(DATABASE_URL_VAR, "").strip()
        if not url:
            raise MissingSetting(f"{DATABASE_URL_VAR} is not set")
        mode = environ.get(MODEL_MODE_VAR, "").strip() or "fake"
        return cls.model_validate(
            {
                "jwt_secret": secret,
                "database_url": url,
                "model_mode": mode,
                "execution_mode": execution_mode(environ),
            }
        )
