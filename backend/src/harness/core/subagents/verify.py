"""Verify step: a claim stands only if its quote appears in the excerpt it cites."""

from __future__ import annotations

from typing import Protocol
from uuid import UUID

from harness.core.subagents.models import CheckResult, ClaimStatus, VerifiedClaim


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
        out.append(VerifiedClaim(text=claim.text, excerpt_id=claim.excerpt_id, status=status))
    return out
