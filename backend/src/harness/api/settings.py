"""Startup settings, read once from the environment and passed explicitly."""

from __future__ import annotations

from collections.abc import Mapping

from pydantic import BaseModel, ConfigDict, SecretStr

from harness.domain.errors import MissingSetting

JWT_SECRET_VAR = "HARNESS_JWT_SECRET"
DATABASE_URL_VAR = "HARNESS_DATABASE_URL"
MODEL_MODE_VAR = "HARNESS_MODEL_MODE"


class Settings(BaseModel):
    model_config = ConfigDict(frozen=True)

    jwt_secret: SecretStr
    database_url: str
    model_mode: str = "fake"  # fake, replay or live

    @classmethod
    def from_env(cls, environ: Mapping[str, str]) -> Settings:
        """Both values are required and have no default; a missing one fails at startup."""
        secret = environ.get(JWT_SECRET_VAR, "").strip()
        if not secret:
            raise MissingSetting(f"{JWT_SECRET_VAR} is not set")
        url = environ.get(DATABASE_URL_VAR, "").strip()
        if not url:
            raise MissingSetting(f"{DATABASE_URL_VAR} is not set")
        mode = environ.get(MODEL_MODE_VAR, "").strip() or "fake"
        return cls(jwt_secret=SecretStr(secret), database_url=url, model_mode=mode)
