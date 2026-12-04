"""R4: Clarify when unclear  (packages: WP13)"""

from tests.e2e.test_questions_in_the_app import (
    test_a_clarifying_reply_leaves_nothing_open_after_a_restart as test_r04_2,
)
from tests.e2e.test_questions_in_the_app import (
    test_an_unclear_message_gets_a_clarifying_reply_then_the_next_message_runs as test_r04_1,
)
from tests.unit import test_wp13_router as wp13
from tests.unit.test_wp13_router import (
    test_the_apps_fake_model_asks_when_neither_agent_fits as test_r04_3,
)


async def test_r04() -> None:
    """An unclear request gets the model's one question, or a fallback one, never a guess."""
    await wp13.check_model_question_reaches_the_user()
    await wp13.check_fallbacks_still_ask()


__all__ = ["test_r04", "test_r04_1", "test_r04_2", "test_r04_3"]
