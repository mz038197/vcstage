"""The student revokes one authorization in step 3 (API docs v1.2.2):
Ch.9 DELETE /api/v1/identity/mcp/oauth/connections/{mcp_id} for an MCP 工具,
Ch.8 DELETE /api/v1/identity/oauth/connections/{server_id} for an API tool.
The platform answers 204 even when there is no authorization to revoke.
"""

import pytest
from fastapi.testclient import TestClient

from shell import server
from shell.mitac import AuthError


class FakeClient:
    def __init__(self):
        self.token, self.revoked = "token", []

    def revoke(self, kind, item_id):
        self.revoked.append((kind, item_id))


@pytest.fixture
def logged_in():
    server.STATE.client = fake = FakeClient()
    yield fake
    server.STATE.client, server.STATE.chat_session = None, None


def revoke(body):
    return TestClient(server.app).post("/api/oauth_revoke", json=body)


def test_revoking_an_mcp_tool_revokes_it_on_the_platform(logged_in):
    assert revoke({"kind": "mcp", "id": 20}).status_code == 200
    assert logged_in.revoked == [("mcp", 20)]


def test_an_unknown_kind_is_refused_before_the_platform(logged_in):
    assert revoke({"kind": "calendar", "id": 20}).status_code == 400
    assert logged_in.revoked == []


def test_an_expired_login_forgets_the_login(logged_in):
    def expired(kind, item_id):
        raise AuthError("登入已失效，請重新登入。")
    logged_in.revoke = expired
    assert revoke({"kind": "api", "id": 5}).status_code == 401
    assert server.STATE.client is None
