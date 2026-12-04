"""One fake-model story for the whole REF27 test folder: it takes a few seconds to tell."""

from __future__ import annotations

import asyncio

import pytest
from tests.unit.ref27.story import Story, tell_story


@pytest.fixture(scope="session")
def story() -> Story:
    return asyncio.run(tell_story())
