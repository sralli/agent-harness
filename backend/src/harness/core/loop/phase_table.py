"""Which skills each phase may run (architecture 5). Phases with no skills end by gate only."""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType

PHASE_SKILLS: Mapping[str, Mapping[str, tuple[str, ...]]] = MappingProxyType(
    {
        "research": MappingProxyType(
            {
                "scope": ("scope-research",),
                "discover": ("find-competitors", "resolve-companies"),
                "check": ("check-pages",),
                "voice": ("voice-of-customer",),
                "synthesize": ("type-findings", "build-competitor-matrix"),
                "publish": ("propose-experiment",),
            }
        ),
        "patent": MappingProxyType(
            {
                "intake": ("invention-intake", "gap-questions"),
                "prior_art": ("prior-art-search",),
                "compare": ("feature-matrix",),
                "recommend": ("recommend-next-action",),
                "select": (),
                "prepare": ("fill-disclosure-forms", "validate-fields", "legal-boundary-check"),
                "packet": ("build-counsel-packet",),
                "handoff": ("request-handoff",),
            }
        ),
    }
)
