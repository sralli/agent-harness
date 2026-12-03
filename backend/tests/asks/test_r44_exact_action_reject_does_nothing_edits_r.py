"""R44: Exact action; reject does nothing; edits re-approved  (packages: WP14, WP11)"""

from tests.unit.wp14.test_approvals import (
    test_another_user_cannot_decide,
    test_edited_arguments_need_a_new_approval,
    test_reject_changes_nothing,
    test_request_pauses_on_the_exact_action,
)


async def test_r44() -> None:
    await test_request_pauses_on_the_exact_action()  # the person sees the exact action
    await test_reject_changes_nothing()  # reject does nothing
    await test_edited_arguments_need_a_new_approval()  # edits are re-approved
    await test_another_user_cannot_decide()
