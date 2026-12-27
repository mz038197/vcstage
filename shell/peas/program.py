"""The PEAS program: VCStage runs it with the Python environment of PEAS (shell/peas_process.py).

It opens no port. All that it needs comes through stdin, also the key of the model, and it reads no settings of its own.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent))   # python -I leaves this folder out

import peas_exec  # noqa: E402
import peas_files  # noqa: E402
import peas_protocol as protocol  # noqa: E402
import peas_results  # noqa: E402
from peas_serve import Failed, Reply, serve  # noqa: E402


class Tool:
    """A tool of an MCP server in agent.runtime.tools. peas-agent-core has no place of its own where a host can change an answer,
    and VCStage pins its version. The model already knows the tool, and peas-agent-core only calls invoke() here."""

    def __init__(self, tool, start: dict, server: str, reply: Reply):
        self.name, self._tool, self._start, self._server, self._reply = tool.name, tool, start, server, reply

    def invoke(self, args: dict) -> str:
        text = str(self._tool.invoke(peas_results.arguments(self.name, args)))
        return peas_results.after(self._start, self._server, self.name, text, self._reply)


def load():
    import httpx
    import openai
    from peas_agent import Agent, StopSignal, ToolEvent
    from peas_agent_tools import exec_tools

    peas_exec.install(exec_tools)

    def answer(start: dict, reply: Reply) -> str:
        """A new Agent for each reply: so a change of the Agent 設定 counts from the next message."""
        stop = StopSignal()
        reply.on_stop(stop.stop)
        model = start["model"]
        skills_only = start["file_limit"] != protocol.PROJECT

        def on_tool(event: ToolEvent) -> None:
            tool_name = event.args.get("tool_name")   # of use_my_tool. The model can write anything there
            reply.tool(event.id, event.phase, event.name, event.status, tool_name if isinstance(tool_name, str) else None)

        try:
            agent = Agent.create(
                config={"llm": {"api_key": model["key"], "base_url": model["url"], "model": model["name"]},
                        "dream": {"enabled": False}},
                workspace=start["workspace"], project_root=start["project"], host_context=start["instructions"],
                builtin_tools=start["builtin_tools"],
                tool_check=lambda tool, args: peas_files.refusal(start["project"], tool, args, skills_only=skills_only),
                max_tool_rounds=start["max_tool_rounds"], max_images=start["max_images"],
                long_term_memory=False, session_file=start["chat_file"], save_session=start["chat_file"] is not None,
                mcp_servers=start["mcp_servers"])
            for server, why in agent.mcp_failed.items():
                reply.no_server(server, why)
            for server, tools in agent.mcp_missing.items():
                reply.no_tools(server, tools)
            for server, given in start["mcp_servers"].items():
                for name in given["tools"]:
                    if name in agent.runtime.tools:
                        agent.runtime.tools[name] = Tool(agent.runtime.tools[name], start, server, reply)
            agent.chat(start["message"], image_paths=start["images"], on_token=reply.text,
                       on_reasoning=lambda _text: reply.thinking(), on_tool_event=on_tool, stop=stop)
        except openai.APIStatusError as error:
            raise Failed(protocol.REFUSED, error, error.status_code, error.code)
        except (openai.APITimeoutError, httpx.TimeoutException) as error:   # before the next one: it is a part of it
            raise Failed(protocol.TIMEOUT, error)
        except (openai.APIConnectionError, httpx.TransportError) as error:
            raise Failed(protocol.NETWORK, error)
        except RuntimeError as error:   # peas-agent-core has no class of its own for it (ensure_budget_before_react)
            raise Failed(protocol.TOO_LONG if "token_budget" in str(error) else protocol.FAILED, error)
        except OSError as error:   # the chat file. After a full answer too: then the agent does not remember it
            raise Failed(protocol.NOT_SAVED, error)
        return agent.end_reason

    return answer


if __name__ == "__main__":
    serve(load)
