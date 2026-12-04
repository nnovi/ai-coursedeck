"""Agent loop and tool runtime without the API: a scripted fake client and fake tools."""

import copy
from types import SimpleNamespace

import pytest

from coursedeck.agent import tools as tools_mod
from coursedeck.agent.loop import Agent, Limits, ReplyCache
from coursedeck.agent.runtime import ToolRuntime, break_schema, parse_faults
from coursedeck.agent.tools import (
    DeckArgs,
    ToolSpec,
    create_deck_draft,
    idempotency_key,
    tool_definitions,
)


class EchoArgs(tools_mod.Args):
    text: str


class EchoResult(tools_mod.Result):
    text: str


def echo(args):
    return {"text": args.text}


def boom(args):
    raise RuntimeError("bug")


SPECS = {
    "echo": ToolSpec("echo", EchoArgs, EchoResult, echo, timeout_s=0.3),
    "boom": ToolSpec("boom", EchoArgs, EchoResult, boom),
    "act": ToolSpec("act", EchoArgs, EchoResult, echo, side_effect=True, safe_to_retry=False),
}


def runtime(**kw):
    return ToolRuntime(specs=SPECS, backoff_s=0.0, faults=kw.pop("faults", ""), **kw)


def test_parse_faults():
    f = parse_faults("search_corpus:503x2,schema")
    assert (f[0].tool, f[0].kind, f[0].remaining) == ("search_corpus", "503", 2)
    assert (f[1].tool, f[1].kind, f[1].remaining) == (None, "schema", None)
    with pytest.raises(ValueError):
        parse_faults("explode")


def test_invalid_arguments_are_returned_as_text():
    out = runtime().execute("echo", {"txt": "x"})
    assert out.is_error and "Invalid arguments" in out.content and "text" in out.content
    assert out.events[0]["event"] == "invalid_arguments"


def test_unknown_tool_and_tool_exception_do_not_raise():
    assert runtime().execute("nope", {}).is_error
    out = runtime().execute("boom", {"text": "x"})
    assert out.is_error and out.events[0]["event"] == "tool_exception"


def test_transient_errors_are_retried_then_reported():
    out = runtime(faults="echo:503x1").execute("echo", {"text": "hi"})
    assert not out.is_error and out.data == {"text": "hi"}
    assert [e["event"] for e in out.events] == ["tool_unavailable", "tool_ok"]
    out = runtime(faults="echo:429").execute("echo", {"text": "hi"})
    assert out.is_error and "rate-limited" in out.content
    assert sum(e["event"] == "tool_unavailable" for e in out.events) == 3  # 1 + 2 retries


def test_real_timeout():
    out = runtime(faults="echo:slowx1").execute("echo", {"text": "hi"})
    assert out.events[0] == {"event": "tool_unavailable", "tool": "echo", "reason": "timeout",
                             "attempt": 1}
    assert not out.is_error  # the retry succeeded


def test_changed_format_is_caught_by_the_result_schema():
    assert break_schema({"results": [{"text": "a", "id": 1}]}) == {
        "results_v2": [{"body": "a", "id": 1}]}
    out = runtime(faults="echo:schema").execute("echo", {"text": "hi"})
    assert out.is_error and "unexpected format" in out.content and "None" not in out.content
    assert out.events[-1]["event"] == "schema_error"


def timed(args):
    return {"_timings": {"rerank_s": 0.5}, "text": args.text}


def test_stage_timings_go_to_the_trace_not_to_the_model():
    """Timings differ on every call: in the tool result they would break the reply cache."""
    specs = {"timed": ToolSpec("timed", EchoArgs, EchoResult, timed)}
    out = ToolRuntime(specs=specs).execute("timed", {"text": "hi"})
    assert out.content == '{"text": "hi"}' and "_timings" not in out.data
    assert out.events[-1] == {"event": "tool_ok", "tool": "timed", "attempts": 1,
                              "timings": {"rerank_s": 0.5}}
    # the injected format change still hits the result, not the timings
    out = ToolRuntime(specs=specs, faults="schema").execute("timed", {"text": "hi"})
    assert out.is_error and out.events[-1]["event"] == "schema_error"


def test_side_effects_need_confirmation_and_are_not_retried():
    asked = []
    deny = runtime(approver=lambda t, a: asked.append(t) or False)
    out = deny.execute("act", {"text": "x"})
    assert asked == ["act"] and "did not confirm" in out.content and out.data is None
    out = runtime(approver=lambda t, a: True, faults="act:503").execute("act", {"text": "x"})
    assert sum(e["event"] == "tool_unavailable" for e in out.events) == 1  # no auto-retry


def test_deck_idempotency(tmp_path):
    args = DeckArgs(course_id="18.404J", title="NFAs",
                    slides=[{"title": "NFA", "bullets": ["b"], "sources": ["d#000"]}])
    first = create_deck_draft(args, tmp_path)
    again = create_deck_draft(args, tmp_path)
    assert first["status"] == "created" and again["status"] == "already_exists"
    assert first["deck_id"] == again["deck_id"] == idempotency_key(args)
    assert len(list(tmp_path.glob("deck-*.json"))) == 1


def test_tool_definitions_take_descriptions_from_prompts():
    defs = {d["name"]: d for d in tool_definitions()}
    assert set(defs) == {"search_corpus", "list_course_runs", "create_deck_draft"}
    q = defs["search_corpus"]["input_schema"]["properties"]["query"]
    assert "focused query" in q["description"] and q["maxLength"] == 300


# --- loop with a scripted model -----------------------------------------------------------

def reply(*blocks, stop="end_turn", inp=1000, out=100):
    usage = SimpleNamespace(input_tokens=inp, output_tokens=out, cache_read_input_tokens=0,
                            cache_creation_input_tokens=0)
    return SimpleNamespace(content=list(blocks), stop_reason=stop, usage=usage)


def text(t):
    return {"type": "text", "text": t}


def call(name, args, i="t1"):
    return {"type": "tool_use", "id": i, "name": name, "input": args}


class FakeClient:
    def __init__(self, script):
        self.script, self.requests = list(script), []
        self.messages = self

    async def create(self, **req):  # stands in for AsyncAnthropic().messages.create
        self.requests.append(copy.deepcopy(req))  # the loop keeps appending to messages
        return self.script.pop(0)


def agent(tmp_path, script, limits=None, faults=""):
    client = FakeClient(script)
    a = Agent(client=client, runtime=runtime(faults=faults), limits=limits or Limits(),
              cache=ReplyCache(tmp_path / "c.json"), tool_names=["search_corpus"])
    a.tools = [{"name": "echo", "description": "d", "input_schema": {"type": "object"}}]
    return a, client


def test_loop_runs_tools_and_stops_at_end_turn(tmp_path):
    a, client = agent(tmp_path, [reply(call("echo", {"text": "hi"}), stop="tool_use"),
                                 reply(text("done [doc#001]"))])
    res = a.run("q")
    assert res.stop_reason == "end_turn" and res.steps == 2 and res.answer == "done [doc#001]"
    assert res.unknown_citations == ["doc#001"]  # no tool returned this chunk
    tool_result = client.requests[1]["messages"][-1]["content"][0]
    assert tool_result["type"] == "tool_result" and tool_result["is_error"] is False


def test_max_steps_gives_a_partial_answer_without_tools(tmp_path):
    loop = [reply(call("echo", {"text": "x"}, f"t{i}"), stop="tool_use") for i in range(2)]
    a, client = agent(tmp_path, [*loop, reply(text("partial"))], Limits(max_steps=2))
    res = a.run("check everything")
    assert res.stop_reason == "max_steps" and res.answer == "partial"
    final = client.requests[-1]
    assert final["tool_choice"] == {"type": "none"}
    assert final["messages"][-1]["role"] == "system"
    assert any(e["event"] == "limit" for e in res.trace)


def test_budget_is_checked_before_the_call(tmp_path):
    # a $0.00001 budget cannot pay for even one call: no model call is made at all
    a, client = agent(tmp_path, [], Limits(max_cost_usd=0.00001))
    res = a.run("q")
    assert res.stop_reason == "budget" and client.requests == [] and "incomplete" in res.answer


def test_replies_are_cached(tmp_path):
    a, _ = agent(tmp_path, [reply(text("hello"))])
    a.run("q")
    b, client = agent(tmp_path, [])  # empty script: must come from the cache
    assert b.run("q").answer == "hello" and client.requests == []
