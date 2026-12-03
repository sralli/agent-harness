"""R4: Clarify when unclear  (packages: WP13)"""

from tests.unit import test_wp13_router as wp13


async def test_r04() -> None:
    """An unclear request gets the model's one question, or a fallback one, never a guess."""
    await wp13.check_model_question_reaches_the_user()
    await wp13.check_fallbacks_still_ask()
