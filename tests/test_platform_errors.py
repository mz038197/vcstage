"""What the student sees when the platform fails: one plain sentence, and the 詳細內容 without secrets
(docs/design/make-agent.md, section 8.1)."""

import json

import pytest
from clients import another_computer, nobody_answers, this_computer
from fake_platform import FakePlatform

from shell import platform_errors, server
from shell.mitac import BadAnswerError, MitacError, NetworkError, TooManyError
from shell.platform_errors import HIDDEN, hide

EMAIL, TOKEN = "student@example.com", "login-token-of-the-student"
# Made-up values. None of them may come back in an answer.
SECRETS = {
    "email": EMAIL, "other email": "someone.else@school.example", "token": TOKEN, "password": "my long pass word",
    "key": "k-0123456789", "bearer": "abcdef.ghijkl", "client": "c1ient-value",
}
LEAKY = (f"User {SECRETS['email']} and {SECRETS['other email']} with token {SECRETS['token']}: "
         f"Authorization: Bearer {SECRETS['bearer']}, api_key={SECRETS['key']}, "
         f"\"client_secret\": \"{SECRETS['client']}\", password: {SECRETS['password']}")


@pytest.fixture
def platform(tmp_path, monkeypatch):
    """A student who is logged in on the fake platform, in an old project with App 74."""
    fake = FakePlatform()
    monkeypatch.setattr(server, "ENV_FILE", tmp_path / ".env")
    monkeypatch.setattr(server, "AGENTS_FILE", tmp_path / "agents.json")
    monkeypatch.setenv("MITAC_SPACE_ID", "2")
    monkeypatch.setenv("MITAC_APP_ID", "74")
    client = fake.client()
    client.email, client.token = EMAIL, TOKEN
    monkeypatch.setattr(server.STATE, "client", client)
    monkeypatch.setattr(server.STATE, "chat_session", None)
    monkeypatch.setattr(server.STATE, "chat_session_app", None)
    yield fake
    fake.stop()


def chat(**more):
    body = this_computer().post("/api/chat", json={"message": "你好", **more}).text
    return [json.loads(line[len("data: "):]) for line in body.splitlines() if line.startswith("data: ")]


def no_secret_in(text):
    return [name for name, secret in SECRETS.items() if secret in text] == []


# --- the text without secrets


@pytest.mark.parametrize("text, shown", [
    ("mail student@example.com now", f"mail {HIDDEN} now"),
    ("student%40example.com", HIDDEN),
    ("Bearer abc.def", HIDDEN),
    ("eyJhbGciOi.eyJzdWIi.c2ln x", f"{HIDDEN} x"),
    ("Incorrect API key provided: abc", f"Incorrect API key provided: {HIDDEN}"),
    ("bad sk-abcdef123456", f"bad {HIDDEN}"),
    ('{"api_key": "a b", "name": "x"}', f'{{"api_key": {HIDDEN}, "name": "x"}}'),
    (r'{\"token\": \"abc\", \"n\": 1}', rf'{{\"token\": {HIDDEN}, \"n\": 1}}'),
    ("access_token=abc&x=1", f"access_token={HIDDEN}&x=1"),
    ("password: two words", f"password: {HIDDEN}"),
    ("密碼：abc", f"密碼：{HIDDEN}"),
    ("expired token a1b2c3d4", f"expired token {HIDDEN}"),
    ("GET https://me:pw@platform.test/a?code=1#b failed", "GET https://platform.test/a failed"),
])
def test_a_secret_is_hidden(text, shown):
    assert hide(text) == shown


@pytest.mark.parametrize("text", [
    "Agent with id 104 not found", "KeyError: 'user_name'", "max_tokens: 4096", "Invalid token", "Token expired",
    "http://platform.test/api/v1/spaces/2", "name：String should match pattern（string_pattern）", "monkey 你好",
])
def test_a_text_without_a_secret_stays(text):
    assert hide(text) == text


# Made-up values. They are put together here, so no scanner takes them for real ones.
MIXED = "aB3x" + "Qz9K" * 2 + "m7Lp" * 3 + "Rt2v"
LOWER = "q7w2" * 4 + "k9d3" * 4
HEX = "0a1b2c3d" * 4
PREFIXES = ["sk-" + "proj-" + "abc123def456", "sk_" + "live_" + LOWER, "gsk" + "_" + MIXED, "hf" + "_" + MIXED,
            "AKIA" + "ABCD1234EFGH5678", "ASIA" + "ABCD1234EFGH5678", "github" + "_pat_" + MIXED, "glpat" + "-" + "abcDEF123456",
            "ya29" + "." + "abcDEF123456", "xai" + "-" + MIXED, "pplx" + "-" + MIXED, "nvapi" + "-" + MIXED, "npm" + "_" + MIXED,
            "xapp" + "-1-" + "ABC123DEF456"]


@pytest.mark.parametrize("secret", [*PREFIXES, MIXED, LOWER, HEX, MIXED[:12] + "-" + MIXED[12:] + "_" + MIXED[:9],
                                    MIXED[:10] + "/" + MIXED[:9] + "+" + MIXED[:19]])
def test_a_key_without_a_name_is_hidden_by_its_form(secret):
    assert hide(f"provider said {secret} is not valid") == f"provider said {HIDDEN} is not valid"
    assert secret not in hide(f"key {secret}") and secret not in hide(f'{{"value": "{secret}"}}')


@pytest.mark.parametrize("text, shown", [
    ("Server=db;pwd=" + "abc", f"Server=db;pwd={HIDDEN}"),
    ("DB_PWD: two words", f"DB_PWD: {HIDDEN}"),
    ("Cookie: a=b; session=" + "xyz", f"Cookie: {HIDDEN}"),
    ("set-cookie: sid=" + "abc; Path=/\nnext line", f"set-cookie: {HIDDEN}\nnext line"),
    ('{"cookies": "a=b; c=d", "n": 1}', f'{{"cookies": {HIDDEN}, "n": 1}}'),
    ("JSESSIONID=" + "abc123; x", f"JSESSIONID={HIDDEN}; x"),
])
def test_a_short_password_and_a_cookie_are_hidden_by_their_name(text, shown):
    assert hide(text) == shown


@pytest.mark.parametrize("text", [
    "agent 0f8fad5b-d9cb-469f-a165-70867728950e not found", "Session-0F8FAD5B-D9CB-469F-A165-70867728950E",
    "agent_k3f9_ab12cd34", "agent_k3f9_ab12cd34_x9y8z7w6 already exists", "pirate_shop_for_homework_2026_k3f9a2c7",
    "123456789012345678901234567890", "2026-12-22T10:20:30.123456+08:00", "OAuth2AuthenticationError",
    "Sha256WithRsa2048EncryptionNotSupportedException", "claude-opus-4-5-20251101", "claude4sonnet20250514version1",
    "meta-llama/Llama-3.1-70B-Instruct-2024-Turbo", "http://platform.test/api/v1/spaces/2/agents/104/attach_agent",
    "https://platform.test/a/0f8fad5b-d9cb-469f-a165-70867728950e", "npm_package_name is missing", "hf_model not found",
    "cookies are off in this browser", "/api/v1/spaces/2/mcp_servers/3/tools", "gemini-2.5-flash-preview-05-20",
])
def test_a_long_word_a_number_and_an_address_stay(text):
    assert hide(text) == text


def test_the_secrets_go_before_the_text_is_cut():
    text = hide("x" * 480 + " " + EMAIL + " " + "y" * 500, (EMAIL,))
    assert len(text) == 500 and "student" not in text
    assert "student" not in hide("a b " + "x " * 9995 + EMAIL * 3000)


def test_only_some_fields_of_the_answer_are_shown():
    body = json.dumps({"detail": [{"loc": ["body", "name"], "msg": "not valid", "type": "value_error",
                                   "input": "what VCStage sent"}],
                       "error_type": "ValidationError", "request": "what VCStage sent"}).encode()
    assert platform_errors.details(platform_errors.MAKE_AGENT, 422, body) == {
        "step": "建立 agent", "status": 422, "error_type": "ValidationError",
        "platform_says": "body.name：not valid（value_error）"}


@pytest.mark.parametrize("body, says", [
    (b"<html>secret page</html>", "不是 JSON"), (b"", ""), (b"[1]", ""), (b'{"agent_id": 8}', "agent_id: 8"),
    (b'data: {"error": "gone", "error_type": "KeyError"}\n\n', "gone"),
    (b'{"detail": {"password": "abc"}}', f'{{"password": {HIDDEN}}}'),
])
def test_other_forms_of_an_answer(body, says):
    assert platform_errors.details("聊天", 500, body)["platform_says"] == says


# --- the chat on the right and the test in step 4


@pytest.mark.parametrize("test", [False, True])
@pytest.mark.parametrize("step", ["create", "run"])
def test_a_failed_chat_gives_a_plain_sentence_and_the_details_without_secrets(platform, step, test):
    platform.failures[step] = (500, {"detail": LEAKY, "error_type": "InternalServerError"})
    [answer] = chat(test=test)
    assert answer["error"] == "平台出錯了（500）。請等一下再試一次。"
    assert {**answer["details"], "platform_says": ""} == {
        "step": "聊天", "status": 500, "error_type": "InternalServerError", "platform_says": ""}
    assert answer["details"]["platform_says"].startswith(f"User {HIDDEN} and {HIDDEN}")
    assert no_secret_in(json.dumps(answer, ensure_ascii=False))


def test_an_error_in_the_middle_of_a_reply_has_the_text_of_the_event(platform):
    platform.events = [{"error": LEAKY, "error_type": "KeyError"}]
    [answer] = chat()
    assert (answer["error"], answer["code"]) == ("agent 沒有回答完。請等一下再試一次。", "agent")
    assert (answer["details"]["status"], answer["details"]["error_type"]) == (None, "KeyError")
    assert "User" in answer["details"]["platform_says"] and no_secret_in(json.dumps(answer, ensure_ascii=False))


@pytest.mark.parametrize("at_once", [True, False])
@pytest.mark.parametrize("error_type", ["MCPConnectionError", "MCPAuthenticationError", "CredentialRequired"])
def test_a_tool_that_does_not_work_points_at_the_authorization(platform, error_type, at_once):
    error = {"error": "x", "error_type": error_type}
    if at_once:
        platform.failures["run"] = (503, error)
    else:
        platform.events = [error]
    [answer] = chat()
    assert answer["error"] == "它的工具現在不能用。請看「連線設定」第 3 步的授權。"
    assert answer["details"]["error_type"] == error_type


def test_no_answer_from_the_platform_has_no_status(platform):
    with nobody_answers() as server.STATE.client.base:
        [answer] = chat()
    assert (answer["error"], answer["code"]) == ("連不到 Agent Builder。請檢查網路，再試一次。", "network")
    assert (answer["details"]["step"], answer["details"]["status"]) == ("聊天", None)


def test_a_known_reason_also_has_the_details(platform):
    platform.failures["create"] = (403, {"detail": "Access denied"})
    [answer] = chat()
    assert "你的帳號看不到現在的 agent" in answer["error"]
    assert (answer["details"]["status"], answer["details"]["platform_says"]) == (403, "Access denied")


def test_the_list_of_the_sessions_gives_the_details(platform):
    platform.failures["sessions"] = (500, {"detail": LEAKY})
    response = this_computer().get("/api/sessions")
    assert response.status_code == 500 and response.json()["details"]["status"] == 500
    assert no_secret_in(response.text)


# --- the stage and another computer


@pytest.mark.parametrize("step", ["create", "run", "event"])
def test_a_page_gets_only_the_short_sentence(platform, step):
    if step == "event":
        platform.events = [{"error": LEAKY, "error_type": "KeyError"}]
    else:
        platform.failures[step] = (500, {"detail": LEAKY, "error_type": "InternalServerError"})
    response = this_computer().post("/api/agent/ask", json={"question": "你好"})
    assert response.status_code == 502 and response.json().keys() == {"error", "code"}
    for hidden in ("User", "InternalServerError", "KeyError", HIDDEN):
        assert hidden not in response.text
    assert no_secret_in(response.text)


def test_another_computer_gets_no_details(platform):
    platform.failures["create"] = (500, {"detail": "Agent gone"})
    for path, body in (("/api/chat", {"message": "你好"}), ("/api/agent/ask", {"question": "你好"})):
        response = another_computer().post(path, json=body)
        assert response.json()["code"] == "not_this_computer" and "Agent gone" not in response.text
    assert platform.calls == []


# --- the methods that make an agent (sections 6.1 to 6.6)


def test_an_agent_is_made_attached_and_read_back(platform):
    client = platform.client()
    agent_id = client.create_agent(2, "pirate_x", "海盜店長：聊天", "你是海盜")
    app_id = client.create_app(2, "pirate_x", "海盜店長：聊天")
    client.attach_agent(2, app_id, agent_id)

    assert platform.sent[0] == ("POST", "/api/v1/spaces/2/agents", {
        "type": "llm", "name": "pirate_x", "description": "海盜店長：聊天", "instruction": "你是海盜"})   # no model
    agent = client.get_agent(2, agent_id)
    assert (agent["name"], agent["instruction"]) == ("pirate_x", "你是海盜")
    assert client.get_app(2, app_id)["parent_agent_id"] == agent_id
    assert client.parent_agent(2, app_id)["id"] == agent_id
    assert client.agent_is_healthy(2, agent_id) is True
    assert [agent["id"] for agent in client.list_agents(2, name="pirate_x")] == [agent_id]
    assert [app["id"] for app in client.list_apps(2, agent_id=agent_id)] == [app_id]
    assert client.list_apps(2, name="other") == []


def test_an_update_sends_only_the_given_fields(platform):
    client = platform.client()
    agent_id = client.create_agent(2, "pirate_x", "a", "b", provider_id=5, model_name="m")
    tools = {"mcps": [{"mcp_id": 3, "tool_filter": ["list_my_tools"]}]}
    client.update_agent(2, agent_id, step=platform_errors.ADD_TOOLS, tools=tools)
    assert platform.sent[-1] == ("PUT", f"/api/v1/spaces/2/agents/{agent_id}", {"tools": tools})
    agent = client.get_agent(2, agent_id)
    assert (agent["tools"], agent["instruction"], agent["model_name"]) == (tools, "b", "m")


def test_the_space_and_its_tools(platform):
    client = platform.client()
    platform.space = {"id": 2, "default_llm_provider_id": 5, "default_llm_model_name": "m"}
    platform.mcp_servers = [{"id": 3, "mcp_name": "x", "url": "https://mcp.vanscoding.com/mcp"}]
    platform.mcp_tools = {3: ["list_my_tools", "use_my_tool"]}
    assert client.get_space(2)["default_llm_model_name"] == "m"
    assert [server["id"] for server in client.list_mcp_servers(2)] == [3]
    assert client.list_mcp_tools(2, 3) == ["list_my_tools", "use_my_tool"]


CALLS = {
    "get_space": (("GET", "/spaces/2"), (2,), "檢查 Space"),
    "list_agents": (("GET", "/agents"), (2,), "建立 agent"),
    "create_agent": (("POST", "/agents"), (2, "n", "d", "i"), "建立 agent"),
    "get_agent": (("GET", "/agents/1"), (2, 1), "讀回來核對"),
    "update_agent": (("PUT", "/agents/1"), (2, 1), "更新 agent"),
    "agent_is_healthy": (("GET", "/agents/1/health"), (2, 1), "接上工具"),
    "create_app": (("POST", "/apps"), (2, "n", "d"), "準備聊天"),
    "get_app": (("GET", "/apps/1"), (2, 1), "讀回來核對"),
    "parent_agent": (("GET", "/apps/1/parent_agent"), (2, 1), "讀回來核對"),
    "attach_agent": (("POST", "/apps/1/attach_agent"), (2, 1, 1), "接上聊天"),
    "list_mcp_servers": (("GET", "/mcp_servers"), (2,), "讀工具清單"),
    "list_mcp_tools": (("GET", "/mcp_servers/1/tools"), (2, 1), "讀工具清單"),
}


@pytest.mark.parametrize("method", CALLS)
def test_an_error_has_the_status_the_error_type_and_the_step(platform, method):
    call, args, step = CALLS[method]
    platform.failures[call] = (428, {"detail": LEAKY, "error_type": "CredentialRequired"})
    client = platform.client()
    client.email, client.token = EMAIL, TOKEN
    with pytest.raises(MitacError) as error:
        getattr(client, method)(*args)
    assert (error.value.status, error.value.error_type, error.value.details["step"]) == (428, "CredentialRequired", step)
    assert no_secret_in(str(error.value) + json.dumps(error.value.details, ensure_ascii=False))


def test_an_agent_that_cannot_run_is_not_healthy(platform):
    client = platform.client()
    platform.failures["GET", "/agents/1/health"] = (400, {"agent_id": 1})
    assert client.agent_is_healthy(2, 1) is False


@pytest.mark.parametrize("method", ["create_agent", "create_app", "get_agent", "list_mcp_tools"])
def test_an_answer_with_another_form_is_an_error_of_its_own(platform, method):
    """The platform said yes, so the agent can be there: the caller must look for it."""
    call, args, step = CALLS[method]
    platform.failures[call] = (200, ["something else"])
    with pytest.raises(BadAnswerError) as error:
        getattr(platform.client(), method)(*args)
    assert (error.value.status, error.value.details["step"]) == (200, step)


def test_too_many_users_keeps_the_seconds(platform):
    platform.failures["POST", "/agents"] = (429, {"detail": "slow down"})
    platform.retry_after = "30"
    with pytest.raises(TooManyError) as error:
        platform.client().create_agent(2, "n", "d", "i")
    assert (error.value.seconds, error.value.status) == (30, 429)
    assert str(error.value) == "現在很多人在用，請過 30 秒再試。"


def test_a_lost_answer_is_a_network_error_and_the_agent_is_there(platform):
    platform.lose_answer = ("POST", "/agents")
    client = platform.client()
    with pytest.raises(NetworkError) as error:
        client.create_agent(2, "pirate_x", "d", "i")
    assert (error.value.status, error.value.details["step"]) == (None, "建立 agent")
    assert [agent["name"] for agent in client.list_agents(2)] == ["pirate_x"]
