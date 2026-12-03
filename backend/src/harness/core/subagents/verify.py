"""Verify step: a claim stands only if its quote appears in the excerpt it cites."""

from __future__ import annotations

from typing import Protocol
from uuid import UUID

from harness.core.subagents.models import CheckResult, ClaimStatus, VerifiedClaim
from harness.domain.types import Known, Unknown


class ExcerptLookup(Protocol):
    async def text(self, user_id: UUID, excerpt_id: str) -> str | None:
        """The saved excerpt text, or None when there is no such excerpt."""
        ...


async def verify_claims(
    user_id: UUID, result: CheckResult, excerpts: ExcerptLookup
) -> list[VerifiedClaim]:
    out: list[VerifiedClaim] = []
    for claim in result.claims:
        status = ClaimStatus.UNVERIFIED
        if claim.excerpt_id is not None and claim.quote:
            saved = await excerpts.text(user_id, claim.excerpt_id)
            if saved is not None and claim.quote in saved:
                status = ClaimStatus.VERIFIED
        cited = (
            Known(value=claim.excerpt_id)
            if claim.excerpt_id is not None
            else Unknown(reason="no excerpt cited")
        )
        out.append(VerifiedClaim(text=claim.text, excerpt=cited, status=status))
    return out
