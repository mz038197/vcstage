"""Does a student's authorization still work? (docs/adr/0003)

The responses below are copied from the real server (Space 2, a student account, 2026-12-07),
with shorter messages.
"""

import pytest

from shell.mitac import auth_state, check_from_mcp_health, check_from_tool_test, pick_test_tool


def mcp_health(status, error_type=None):
    meta = {"mcp_id": 20, "mcp_name": "vans-mcp"}
    if error_type:
        meta["error_type"] = error_type
    return [{"status": status, "message": "...", "metadata": meta}]


def test_a_healthy_mcp_server_is_ok():
    assert check_from_mcp_health(200, mcp_health("healthy")) == {"kind": "healthy"}


def test_an_mcp_server_without_authorization_needs_credentials():
    body = mcp_health("unhealthy", "CredentialRequired")
    assert check_from_mcp_health(200, body) == {"kind": "credential_required"}


def test_an_mcp_server_with_an_invalid_refresh_token_failed_to_refresh():
    body = mcp_health("error", "OAuthRefreshError")
    assert check_from_mcp_health(200, body) == {"kind": "refresh_failed"}


def test_an_mcp_server_that_does_not_answer_is_unreachable():
    body = [{"status": "unhealthy", "message": "connection error: Connection timeout after 10.0s",
             "metadata": {"mcp_id": 338}}]
    assert check_from_mcp_health(200, body) == {"kind": "unreachable"}


def test_an_mcp_server_that_refuses_the_token_needs_credentials():
    """API docs v1.2.2, Ch.17. The student must link again, so this is not a broken server."""
    body = mcp_health("unhealthy", "MCPAuthenticationError")
    assert check_from_mcp_health(200, body) == {"kind": "credential_required"}


def test_a_refused_health_check_cannot_check():
    assert check_from_mcp_health(403, {"detail": "Insufficient permissions"}) == {"kind": "cannot_check"}


CREDENTIAL_REQUIRED = ('{"error_type": "CredentialRequired", "subject_kind": "api_server", "server_id": 5, '
                       '"connect_url": "/api/v1/identity/oauth/connect?server_id=5"}')


def test_a_tool_test_with_credential_required_needs_credentials_even_with_success_true():
    body = {"success": True, "latency_ms": 402, "body_preview": CREDENTIAL_REQUIRED}
    assert check_from_tool_test(200, body) == {"kind": "credential_required"}


def test_a_tool_test_that_returns_data_is_ok():
    body = {"success": True, "latency_ms": 300, "body_preview": '{"session": {}, "slots": []}'}
    assert check_from_tool_test(200, body) == {"kind": "healthy"}


def test_a_tool_test_with_an_upstream_error_is_an_upstream_error():
    body = {"success": False, "latency_ms": 2320,
            "body_preview": '{"error": "Tool list_slots execution failed. Status Code: 500, INTERNAL_ERROR"}'}
    assert check_from_tool_test(200, body) == {"kind": "upstream_error"}


def test_a_tool_test_that_the_api_refuses_needs_credentials():
    """Not from the real server: the form of the 500 below, with 401."""
    body = {"success": False, "latency_ms": 300,
            "body_preview": '{"error": "Tool list_slots execution failed. Status Code: 401, UNAUTHORIZED"}'}
    assert check_from_tool_test(200, body) == {"kind": "credential_required"}


def test_a_refused_tool_test_cannot_check():
    assert check_from_tool_test(403, {"detail": "Insufficient permissions"}) == {"kind": "cannot_check"}


def tool(id, method, input_schema=None, deprecated=False):
    return {"id": id, "tool_name": f"t{id}", "http_method": method,
            "input_schema": input_schema, "deprecated": deprecated}


def test_the_test_tool_is_a_get_tool_that_needs_no_input():
    tools = [tool(19, "POST"), tool(20, "GET", input_schema=[{"name": "slot_id", "required": True}]),
             tool(17, "GET")]
    assert pick_test_tool(tools) == 17


def test_a_deprecated_tool_is_not_the_test_tool():
    assert pick_test_tool([tool(17, "GET", deprecated=True), tool(18, "GET")]) == 18


def test_an_api_with_no_safe_tool_has_no_test_tool():
    assert pick_test_tool([tool(19, "POST"), tool(21, "DELETE")]) is None


@pytest.mark.parametrize("connected, kind, state", [
    (True, "healthy", "ok"),                    # 成功
    (False, "healthy", "ok"),                   # connectable read before the consent ended: trust the check
    (False, "credential_required", "none"),     # 還沒連結
    (True, "credential_required", "expired"),   # 失敗: the record is there, the token is not usable
    (True, "refresh_failed", "expired"),        # 失敗 (today's vans-mcp)
    (True, "upstream_error", "broken"),         # 失敗, 請告訴老師 (today's 社團預約板 after re-authorization)
    (True, "unreachable", "broken"),            # 失敗, 請告訴老師
    (True, "cannot_check", "unknown"),          # 無法確認: only the record is known
    (False, "cannot_check", "none"),            # 還沒連結
])
def test_the_state_of_one_tool(connected, kind, state):
    assert auth_state(connected, {"kind": kind}) == state
