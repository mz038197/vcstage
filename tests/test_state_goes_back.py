"""No test sees the state that an earlier test left in VCStage (state_goes_back.py)."""

from state_goes_back import state_goes_back

from shell import server


def test_a_window_and_a_login_do_not_stay():
    server.STATE.client = login = object()
    with state_goes_back():
        server.STATE.agent_window, server.STATE.client = object(), None
        server.STATE.agent_window_problem = "broken"
    assert server.STATE.agent_window is None and server.STATE.client is login
    assert server.STATE.agent_window_problem == server.State.agent_window_problem


def test_the_number_of_open_messages_stays():
    """A reply that ends later takes itself out, so the number must not go back."""
    before = server.STATE.messages
    with state_goes_back():
        server.STATE.messages += 1
    assert server.STATE.messages == before + 1
    server.STATE.messages -= 1


def test_each_test_uses_it(request):
    assert "no_state_of_an_earlier_test" in request.fixturenames
