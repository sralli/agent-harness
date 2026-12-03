"""R36: Pause and resume  (packages: WP12, WP02)"""

from tests.unit.test_agui import rig
from tests.unit.test_agui import test_reply_to_paused_question_resumes_same_run as test_r36
from tests.unit.test_wp12_loop import (
    test_ask_user_pauses_and_resume_continues_the_same_run as test_r36_1,
)

__all__ = ["test_r36", "test_r36_1", "rig"]
