"""GET /api/status: what the settings screen reads. The Instruction line is gone (docs/adr/0004)."""

from clients import this_computer

from shell import server


def test_status_has_no_instruction_line():
    body = this_computer().get("/api/status").json()
    assert "instruction" not in body
    assert {"mock", "logged_in", "base_url", "email", "space_id", "app_id"} <= body.keys()


def test_a_new_project_has_no_agent(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "AGENTS_FILE", tmp_path / "agents.json")
    monkeypatch.setenv("MITAC_SPACE_ID", "")
    monkeypatch.setenv("MITAC_APP_ID", "")
    body = this_computer().get("/api/status").json()
    assert (body["space_id"], body["app_id"], body["agent"], body["no_agent"]) == ("", "", "", True)
