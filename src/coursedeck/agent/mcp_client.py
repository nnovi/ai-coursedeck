"""The agent as an MCP client: connects to an MCP server and exposes its tools to the agent.

The agent loop is synchronous and the MCP SDK is async, so the client runs in its own
event-loop thread for the life of the connection; `call()` hands a request to that thread
and waits for the reply. The tools' names, descriptions and argument schemas come from the
server (`tools/list`), not from this repository's tool prompts.

    with McpTools.stdio() as mcp:            # starts `python -m coursedeck.catalog_server`
        agent = Agent(mcp=mcp)

A tool error from the server (403, 404, invalid arguments) becomes a ToolError with the
server's text, which the runtime sends back to the model; a broken connection becomes
ToolUnavailable("503"), which the runtime retries like any other outage.
"""

import asyncio
import json
import os
import sys
import threading
from pathlib import Path
from typing import Self

from mcp.client import Client
from mcp.client.stdio import StdioServerParameters

from coursedeck.agent.runtime import RemoteTool, ToolUnavailable
from coursedeck.agent.tools import ToolError

ROOT = Path(__file__).resolve().parents[3]


class McpTools:
    def __init__(self, server, timeout_s: float = 30.0):
        """`server` is anything mcp.client.Client accepts: StdioServerParameters for a
        subprocess, or an MCPServer instance (in-process, used by tests)."""
        self.server, self.timeout_s = server, timeout_s
        self.definitions: dict[str, dict] = {}  # name -> Anthropic tool definition
        self.remote: dict[str, RemoteTool] = {}
        self._loop: asyncio.AbstractEventLoop | None = None
        self._stop: asyncio.Event | None = None
        self._client: Client | None = None
        self._ready = threading.Event()
        self._error: BaseException | None = None
        self._thread: threading.Thread | None = None

    @classmethod
    def stdio(cls, group: str | None = None, **kw) -> "McpTools":
        """The coursedeck-catalog server as a subprocess. The staff group is set here, by
        the application, from COURSEDECK_GROUP; the model never chooses it."""
        env = {"COURSEDECK_GROUP": group or os.environ.get("COURSEDECK_GROUP", "")}
        params = StdioServerParameters(command=sys.executable,
                                       args=["-m", "coursedeck.catalog_server"],
                                       env=env, cwd=str(ROOT))
        return cls(params, **kw)

    # --- lifecycle --------------------------------------------------------------------------

    def __enter__(self) -> Self:
        self._thread = threading.Thread(target=self._run, name="mcp-client", daemon=True)
        self._thread.start()
        self._ready.wait(60)
        if self._error is not None:
            raise RuntimeError(f"MCP server failed to start: {self._error!r}") from self._error
        if not self._ready.is_set():
            raise RuntimeError("MCP server did not start within 60 s")
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def close(self) -> None:
        if self._loop and self._stop and not self._loop.is_closed():
            self._loop.call_soon_threadsafe(self._stop.set)
        if self._thread:
            self._thread.join(10)

    def _run(self) -> None:
        try:
            asyncio.run(self._serve())
        except BaseException as e:  # noqa: BLE001 - reported to the caller of __enter__
            self._error = e
            self._ready.set()

    async def _serve(self) -> None:
        self._loop, self._stop = asyncio.get_running_loop(), asyncio.Event()
        async with Client(self.server, read_timeout_seconds=self.timeout_s) as client:
            self._client = client
            for t in (await client.list_tools()).tools:
                self.definitions[t.name] = {"name": t.name, "description": t.description or "",
                                            "input_schema": t.input_schema}
                read_only = bool(t.annotations and t.annotations.read_only_hint)
                self.remote[t.name] = RemoteTool(
                    call=lambda args, name=t.name: self.call(name, args),
                    input_schema=t.input_schema, output_schema=t.output_schema,
                    read_only=read_only, timeout_s=self.timeout_s)
            self._ready.set()
            await self._stop.wait()

    # --- calls ------------------------------------------------------------------------------

    @property
    def names(self) -> list[str]:
        return list(self.definitions)

    def call(self, name: str, args: dict) -> dict:
        if self._loop is None or self._client is None:
            raise ToolUnavailable("503")
        future = asyncio.run_coroutine_threadsafe(self._client.call_tool(name, args), self._loop)
        try:
            result = future.result(self.timeout_s + 5)
        except TimeoutError:
            future.cancel()
            raise ToolUnavailable("timeout") from None
        except Exception as e:  # transport failure: the service is down
            raise ToolUnavailable("503") from e
        text = "".join(getattr(c, "text", "") for c in result.content)
        if result.is_error:
            raise ToolError(text.removeprefix(f"Error executing tool {name}: "))
        if result.structured_content is not None:
            return result.structured_content
        return json.loads(text)
