"""R4: Clarify when unclear  (packages: WP13)"""

from tests.unit.test_wp13_router import test_unknown_agent_or_empty_question_still_asks_one_question


async def test_r04() -> None:
    """An unclear request gets one clarifying question, never a guessed agent."""
    await test_unknown_agent_or_empty_question_still_asks_one_question()
