"""R56: Sign-up and login (ours)  (packages: WP01)"""

import pytest
from tests.unit.test_auth import World
from tests.unit.test_auth import world as world  # fixture, re-exported for this module

pytestmark = pytest.mark.db


async def test_r56(world: World) -> None:
    """A person signs up, signs in and gets a token; every route refuses a missing or bad one."""
    user, headers = await world.sign_up("newcomer")  # registers, then logs in with a password
    thread = world.new_thread()
    world.own_thread(user, thread)
    path = f"/threads/{thread}/runs"
    assert (await world.client.get(path, headers=headers)).status_code == 200
    assert (await world.client.get(path)).status_code == 401
    assert (
        await world.client.get(path, headers={"Authorization": "Bearer nope"})
    ).status_code == 401
