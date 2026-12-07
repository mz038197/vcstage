"""GET /api/status: what the settings screen reads. The Instruction line is gone (docs/adr/0004)."""

from fastapi.testclient import TestClient

from shell import server


def test_status_has_no_instruction_line():
    body = TestClient(server.app).get("/api/status").json()
    assert "instruction" not in body
    assert {"mock", "logged_in", "base_url", "email", "space_id", "app_id"} <= body.keys()
