"""The coursedeck-catalog MCP server and the agent as its client, without the API.

The server runs in-process (mcp.client.Client accepts an MCPServer), with its own small
catalog and notes; one test starts the real stdio subprocess.
"""

import asyncio
from types import SimpleNamespace

import pytest
from mcp.client import Client

from coursedeck.agent.loop import Agent, ReplyCache
from coursedeck.agent.mcp_client import McpTools
from coursedeck.agent.runtime import ToolRuntime
from coursedeck.catalog_server import create_server

CATALOG = {
    "18.404J": {"course_title": "Theory of Computation", "runs": [
        {"version": "Fall 2020", "year": 2020, "is_latest": True,
         "document_kinds": ["syllabus"]}]},
    "12.010": {"course_title": "Computational Methods", "runs": []},
    "2.001": {"course_title": "Mechanics", "runs": []},
}
NOTES = [
    {"course_id": "18.404J", "group": "eecs", "updated": "2026-09-02", "notes": ["pset 4 optional"]},
    {"course_id": "12.010", "group": "eaps", "updated": "2026-09-05", "notes": ["Julia allowed"]},
]


def server(group="eecs"):
    return create_server(group=group, catalog=CATALOG, notes=NOTES)


def call(srv, name, args):
    async def go():
        async with Client(srv) as c:
            return await c.call_tool(name, args)
    return asyncio.run(go())


def error_text(result) -> str:
    assert result.is_error
    return result.content[0].text


def test_tools_are_read_only_and_described_from_prompts():
    async def go():
        async with Client(server()) as c:
            return (await c.list_tools()).tools
    tools = {t.name: t for t in asyncio.run(go())}
    assert set(tools) == {"list_course_runs", "get_course_notes"}
    for t in tools.values():
        assert t.annotations.read_only_hint and not t.annotations.destructive_hint
        assert t.description and t.input_schema["properties"]["course_id"]["description"]


def test_notes_of_own_group():
    r = call(server("eecs"), "get_course_notes", {"course_id": "18.404J"})
    assert not r.is_error and r.structured_content["notes"] == ["pset 4 optional"]


def test_notes_of_another_group_are_forbidden():
    text = error_text(call(server("eecs"), "get_course_notes", {"course_id": "12.010"}))
    assert "403 Forbidden" in text and "eaps" in text and "Julia" not in text


def test_no_group_means_no_access():
    text = error_text(call(server(""), "get_course_notes", {"course_id": "18.404J"}))
    assert "403 Forbidden" in text


def test_group_cannot_be_claimed_in_arguments():
    r = call(server("eecs"), "get_course_notes", {"course_id": "12.010", "group": "eaps"})
    assert "403 Forbidden" in error_text(r)


@pytest.mark.parametrize("course_id", ["../../.env", "12.010; DROP TABLE notes", "*", ""])
def test_arguments_are_validated(course_id):
    text = error_text(call(server(), "get_course_notes", {"course_id": course_id}))
    assert "pattern" in text or "validation" in text


def test_only_courses_in_the_catalog():
    assert "404" in error_text(call(server(), "list_course_runs", {"course_id": "99.999"}))
    assert "404" in error_text(call(server(), "get_course_notes", {"course_id": "2.001"}))
    r = call(server(), "list_course_runs", {"course_id": "18.404J"})
    assert r.structured_content["runs"][0]["version"] == "Fall 2020"


# --- the agent side ------------------------------------------------------------------------

@pytest.fixture
def mcp():
    with McpTools(server("eecs")) as m:
        yield m


def test_runtime_sends_server_errors_back_as_text(mcp):
    rt = ToolRuntime(remote=mcp.remote, backoff_s=0.0)
    out = rt.execute("get_course_notes", {"course_id": "12.010"})
    assert out.is_error and "403 Forbidden" in out.content
    assert [e["event"] for e in out.events] == ["tool_error"]  # not retried
    ok = rt.execute("get_course_notes", {"course_id": "18.404J"})
    assert not ok.is_error and ok.data["notes"] == ["pset 4 optional"]


def test_runtime_validates_arguments_against_the_server_schema(mcp):
    out = ToolRuntime(remote=mcp.remote).execute("get_course_notes", {"course_id": "../x"})
    assert out.is_error and out.events[0]["event"] == "invalid_arguments"


def test_faults_and_changed_format_on_remote_tools(mcp):
    rt = ToolRuntime(remote=mcp.remote, backoff_s=0.0, faults="get_course_notes:503x1")
    out = rt.execute("get_course_notes", {"course_id": "18.404J"})
    assert not out.is_error and out.events[-1] == {"event": "tool_ok", "tool": "get_course_notes",
                                                   "attempts": 2}
    rt = ToolRuntime(remote=mcp.remote, faults="get_course_notes:schema")
    out = rt.execute("get_course_notes", {"course_id": "18.404J"})
    assert out.is_error and out.events[-1]["event"] == "schema_error"


def test_agent_uses_server_tools(mcp, tmp_path):
    a = Agent(mcp=mcp, cache=ReplyCache(tmp_path / "c.json"), client=SimpleNamespace())
    names = [t["name"] for t in a.tools]
    assert names == ["search_corpus", "list_course_runs", "get_course_notes", "create_deck_draft"]
    runs = next(t for t in a.tools if t["name"] == "list_course_runs")
    assert runs["input_schema"]["title"] == "list_course_runsArguments"  # the server's schema
    assert "list_course_runs" in a.runtime.remote


def test_stdio_server_starts_and_answers():
    with McpTools.stdio(group="eecs") as m:
        out = ToolRuntime(remote=m.remote).execute("list_course_runs", {"course_id": "5.13"})
    assert not out.is_error and {r["version"] for r in out.data["runs"]} == {"Fall 2003",
                                                                            "Fall 2006"}
