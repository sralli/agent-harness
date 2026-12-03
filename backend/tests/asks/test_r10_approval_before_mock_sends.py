"""R10: Approval before mock sends  (packages: WP14, WP11)"""

from tests.unit.wp14.test_approvals import test_request_pauses_on_the_exact_action


async def test_r10() -> None:
    # Nothing reaches the mock firm until a person approves the exact request.
    await test_request_pauses_on_the_exact_action()
