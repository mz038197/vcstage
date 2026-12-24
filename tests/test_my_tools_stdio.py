"""The stdio door to 我的工具: the command in .mcp.json that a Coding Agent starts (docs/adr/0006)."""

import json
import os
import shutil
import subprocess
from pathlib import Path

import anyio
import pytest
from mcp.client.client import Client
from mcp.client.stdio import StdioServerParameters, stdio_client

from shell import db

REPO = Path(__file__).resolve().parent.parent


@pytest.fixture
def project(tmp_path):
    """A copy of the template with its own database and its own .venv, as after the first `uv run app`."""
    for folder in ("shell", "tools", "stage"):
        shutil.copytree(REPO / folder, tmp_path / folder, ignore=shutil.ignore_patterns("__pycache__", "app.db*"))
    for file in (".mcp.json", "pyproject.toml", "uv.lock", "README.md"):
        shutil.copy(REPO / file, tmp_path)
    env = {name: value for name, value in os.environ.items() if name not in ("VIRTUAL_ENV", "UV_PROJECT_ENVIRONMENT")}
    subprocess.run(["uv", "sync", "--frozen", "--no-dev"], cwd=tmp_path, env=env, check=True, timeout=300)
    return tmp_path


def test_a_coding_agent_lists_the_tools_and_uses_add_note_without_vcstage(project):
    server = json.loads((project / ".mcp.json").read_text(encoding="utf-8"))["mcpServers"]["my-tools"]

    async def talk():
        command = StdioServerParameters(command=server["command"], args=server["args"], cwd=project)
        with anyio.fail_after(60):
            async with Client(stdio_client(command)) as client:
                return (client.instructions, await client.call_tool("list_my_tools", {}),
                        await client.call_tool("use_my_tool", {"tool_name": "add_note", "values": {"text": "買牛奶"}}))

    instructions, listed, used = anyio.run(talk)

    assert ".agents/skills/vcstage/SKILL.md" in instructions
    assert listed.structured_content == {"ok": True, "tools": [{
        "tool_name": "add_note", "title": "新增筆記", "purpose": "在 notes 資料表新增一則筆記。",
        "values": [{"name": "text", "label": "筆記內容", "type": "text", "required": True}], "usable": True}]}
    assert used.structured_content == {
        "ok": True, "tool_name": "add_note", "title": "新增筆記", "result": "已新增筆記：買牛奶"}
    assert db.run("SELECT text FROM notes ORDER BY id DESC LIMIT 1", stage=project / "stage")["rows"] == [
        {"text": "買牛奶"}]
    assert not (project / ".vcstage").exists()   # no tool port and no connection note


def test_the_environment_can_change_while_a_coding_agent_holds_the_command_open(project):
    """Windows locks an open .exe, so the command must not be a script of this project (docs/adr/0006)."""
    server = json.loads((project / ".mcp.json").read_text(encoding="utf-8"))["mcpServers"]["my-tools"]
    env = {name: value for name, value in os.environ.items() if name not in ("VIRTUAL_ENV", "UV_PROJECT_ENVIRONMENT")}

    async def talk():
        command = StdioServerParameters(command=server["command"], args=server["args"], cwd=project)
        with anyio.fail_after(120):
            async with Client(stdio_client(command)) as client:
                await client.call_tool("list_my_tools", {})
                pyproject = project / "pyproject.toml"
                text = pyproject.read_text(encoding="utf-8")
                changed = text.replace('version = "0.1.0"', 'version = "0.1.1"')
                assert changed != text
                pyproject.write_text(changed, encoding="utf-8")
                # the step of `uv run app` that installs the project again
                sync = await anyio.to_thread.run_sync(lambda: subprocess.run(
                    ["uv", "sync", "--no-dev"], cwd=project, env=env, capture_output=True, encoding="utf-8", timeout=100))
                return sync, await client.call_tool("list_my_tools", {})

    sync, listed = anyio.run(talk)

    assert sync.returncode == 0, sync.stderr
    assert listed.structured_content["ok"] is True
