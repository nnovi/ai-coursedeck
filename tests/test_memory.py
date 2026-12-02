"""Short-term and long-term memory and feedback, with a scripted fake client (no API)."""

from datetime import UTC, datetime, timedelta

from test_agent import FakeClient, call, reply, runtime, text

from coursedeck.agent.loop import Agent, ReplyCache
from coursedeck.agent.memory import Conversation, LongTermMemory, Session

T0 = datetime(2026, 11, 30, tzinfo=UTC)


class Clock:
    def __init__(self, t=T0):
        self.t = t

    def __call__(self):
        return self.t


def session(tmp_path, script, clock=None, conv=None):
    client = FakeClient(script)
    agent = Agent(client=client, runtime=runtime(), cache=ReplyCache(tmp_path / "c.json"),
                  tool_names=[])
    agent.tools = [{"name": "echo", "description": "d", "input_schema": {"type": "object"}}]
    memory = LongTermMemory(tmp_path / "memory.json", clock=clock or Clock())
    return Session(agent, memory, conv, feedback_path=tmp_path / "fb.jsonl"), client


def system_text(request) -> str:
    return "\n".join(b["text"] for b in request["system"])


def test_correction_changes_the_next_request(tmp_path):
    """Before/after: the correction from feedback is in the next request, not the first."""
    s, client = session(tmp_path, [reply(text("Fall 2024: 25% each")),
                                   reply(text("Fall 2011: 80% / 20%"))])
    s.ask("How is 12.010 graded?")
    assert len(client.requests[0]["system"]) == 1  # no memory block yet
    rec = s.feedback(-1, "When I ask about 12.010, I mean the Fall 2011 run.")
    s.ask("How is 12.010 graded?")
    assert "I mean the Fall 2011 run" in system_text(client.requests[1])
    assert client.requests[1]["system"][0]["cache_control"]  # memory is after the cached block
    assert "cache_control" not in client.requests[1]["system"][1]
    assert rec["rating"] == -1 and (tmp_path / "fb.jsonl").read_text("utf-8").count("\n") == 1


def test_memory_survives_sessions_and_expires(tmp_path):
    clock = Clock()
    m = LongTermMemory(tmp_path / "m.json", ttl_days=90, clock=clock)
    m.add("I teach the Fall 2011 run of 12.010", "preference")
    m.add("i teach the fall 2011 run of 12.010!", "preference")  # same fact: refreshed
    assert len(LongTermMemory(tmp_path / "m.json", clock=clock).facts) == 1
    clock.t = T0 + timedelta(days=91)
    later = LongTermMemory(tmp_path / "m.json", ttl_days=90, clock=clock)
    assert later.facts == [] and len(later.removed) == 1


def test_using_a_fact_keeps_it_alive_and_cap_drops_least_recent(tmp_path):
    clock = Clock()
    m = LongTermMemory(tmp_path / "m.json", ttl_days=90, max_facts=2, clock=clock)
    a = m.add("fact a")
    clock.t += timedelta(days=1)
    m.add("fact b")
    clock.t += timedelta(days=60)
    m.render()  # both used now
    clock.t += timedelta(days=60)  # 121 days after creation, 60 after last use
    assert len(LongTermMemory(tmp_path / "m.json", clock=clock).facts) == 2
    m.add("fact c")
    assert [f.text for f in m.facts if f.id == a.id] == [] and len(m.facts) == 2
    assert m.forget(m.facts[0].id) and len(m.facts) == 1


def test_short_term_history_is_compacted_into_a_summary(tmp_path):
    conv = Conversation(max_tokens=40, keep_turns=1)
    s, client = session(tmp_path, [
        reply(call("echo", {"text": "x"}), stop="tool_use"),
        reply(text("Fall 2011 was graded 80/20 [doc#001]. " * 4)),
        reply(text("It had no final exam [doc#001].")),
        reply(text("- 12.010 Fall 2011: 80% homework, 20% project [doc#001]")),  # summary
        reply(text("Yes.")),
        reply(text("- summary 2")),  # the third turn is folded too
    ], conv=conv)
    s.ask("How was 12.010 graded in Fall 2011?")
    assert conv.summary == ""  # one turn: nothing to fold yet
    second = s.ask("Did it have a final exam?")
    event = next(e for e in second.trace if e["event"] == "memory_summary")
    assert event["turns_folded"] == 1 and event["tokens_after"] < event["tokens_before"]
    assert conv.summary.startswith("- 12.010") and len(conv.turns) == 1
    s.ask("Is that right?")
    req = client.requests[-2]  # the agent's call; the last one folds this turn too
    assert "Earlier in this conversation (summary)" in system_text(req)
    assert "- 12.010 Fall 2011" in system_text(req)
    assert [m["content"] for m in req["messages"]] == [
        "Did it have a final exam?", "It had no final exam [doc#001].", "Is that right?"]


def test_history_is_sent_with_the_next_question(tmp_path):
    s, client = session(tmp_path, [reply(text("A1")), reply(text("A2"))])
    s.ask("Q1")
    s.ask("Q2")
    msgs = client.requests[1]["messages"]
    assert [m["content"] for m in msgs] == ["Q1", "A1", "Q2"]
