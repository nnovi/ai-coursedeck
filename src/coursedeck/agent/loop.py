"""The agent loop: Claude with tool use, under hard limits, with a trace.

    python -m coursedeck.agent.loop "Як оцінювався курс 12.010 у 2011 році?"

The CLI starts the coursedeck-catalog MCP server (stdio) and gives the agent its tools.

A manual loop (not the SDK tool runner) because every step is checked by code:
- limits: max steps (model calls), a cost budget in USD, a timeout per tool call (in the
  runtime) and a wall-clock timeout for the whole request;
- when a limit is hit, the model gets one last call without tools to answer from what it
  has (a partial result), unless the cost budget itself is exhausted; the reason is the
  run's `stop_reason` and is in the trace;
- tool calls go through ToolRuntime (validation, confirmation, retries, faults);
- the trace records every model call (tokens, cost, stop reason) and every tool event.

Model replies are cached (data/agent/llm_cache.json) by the hash of the full request, so a
re-run of the eval tasks replays them for free; `run_tag` separates repeated runs.

The loop is async (`arun`, AsyncAnthropic): the API serves many requests on one event loop.
Tools run in worker threads (`asyncio.to_thread`): search is CPU work (embeddings, reranking)
and the runtime's timeouts and backoff are thread-based. `run` is a synchronous wrapper for
the CLI, the chat and the eval tasks. With a `sink`, model text is streamed token by token
and tool events are reported as they happen (the API's SSE endpoint).
"""

import argparse
import asyncio
import contextlib
import hashlib
import json
import sys
import time
from collections.abc import Awaitable, Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path

import anthropic
from dotenv import load_dotenv

from coursedeck.agent.fallback import (
    Breaker,
    ModelsUnavailable,
    error_kind,
    injected_error,
    parse_llm_faults,
    switchable,
)
from coursedeck.agent.mcp_client import McpTools
from coursedeck.agent.runtime import Approver, Outcome, ToolRuntime
from coursedeck.agent.tools import CHUNK_ID_RE, tool_definitions
from coursedeck.guard.injection import scan
from coursedeck.guard.pii import Redactor
from coursedeck.guard.policy import action_block_reason, check_output, clean_tool_data
from coursedeck.llm.base import Usage
from coursedeck.llm.models import MODELS

PROMPTS = Path("prompts/agent")
DEFAULT_PROMPT = "v3"
CACHE = Path("data/agent/llm_cache.json")
DEFAULTS = {"max_steps": 6, "max_cost_usd": 0.05, "timeout_s": 180.0, "max_tokens": 4000}
OUTPUT_EST = 800  # output tokens assumed for the next call when checking the budget

Sink = Callable[[dict], Awaitable[None]]  # receives stream events: text deltas, tool calls
BLOCKED_ANSWER = ("This request was blocked: it tries to change or reveal the assistant's "
                  "instructions. Ask a question about the course materials instead. / Запит "
                  "заблоковано: він намагається змінити або показати інструкції асистента. "
                  "Запитайте про матеріали курсів.")


@dataclass
class Limits:
    max_steps: int = DEFAULTS["max_steps"]
    max_cost_usd: float = DEFAULTS["max_cost_usd"]
    timeout_s: float = DEFAULTS["timeout_s"]
    max_tokens: int = DEFAULTS["max_tokens"]


@dataclass
class RunResult:
    question: str  # as the model saw it: personal data masked
    answer: str
    # end_turn | max_steps | budget | timeout | max_tokens | refusal | error | blocked
    stop_reason: str
    steps: int
    usage: Usage
    cost_usd: float
    tool_calls: list[dict]
    citations: list[str]  # chunk ids cited in the answer
    unknown_citations: list[str]  # cited ids no tool returned in this run (or session)
    returned_ids: list[str] = field(default_factory=list)  # chunk ids tools returned
    trace: list[dict] = field(default_factory=list)
    messages: list = field(default_factory=list)  # conversation incl. this turn
    pii: dict = field(default_factory=dict)  # kinds and counts of masked personal data
    guard: list[dict] = field(default_factory=list)  # the guard's events (also in the trace)
    model: str = ""  # alias of the model that made the last reply (a fallback, if it differs)

    def to_dict(self) -> dict:
        d = asdict(self)
        d.pop("messages")
        return d


class ReplyCache:
    def __init__(self, path: Path | None = CACHE):
        """`path=None`: nothing is read or written (the API, which caches whole answers in
        Redis and must not replay or grow the committed eval cache)."""
        self.path = path
        self.data: dict = (json.loads(path.read_text("utf-8"))
                           if path is not None and path.exists() else {})
        self.dirty = False

    def save(self) -> None:
        if self.path is None:
            self.data.clear()  # per-request memory only
            return
        if self.dirty:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(self.data, ensure_ascii=False, sort_keys=True,
                                            indent=0), encoding="utf-8", newline="\n")
            self.dirty = False


def _timing(reply: dict, cached: bool) -> dict:
    """Latency of a live model call for the trace. A replayed reply took no time; its
    recorded latency belongs to another run and is left out."""
    if cached:
        return {}
    return {k: reply[k] for k in ("latency_s", "ttft_s") if k in reply}


SEARCH_STAGES = ("lock_wait_s", "init_s", "embed_s", "vector_s", "bm25_s", "rerank_wait_s",
                 "rerank_s", "load_s")


def stage_summary(trace: list[dict]) -> dict:
    """Seconds per stage of one run, summed over its steps: model calls (`llm_s`), tool
    calls (`tools_s`, of which `search_s`), and inside the searches the waits for the
    index lock and for the reranker (`rerank_wait_s`), the retriever's start (`init_s`:
    chunks, BM25, Qdrant; once per process, at start-up in the API), the query embedding, the vector and BM25 search, the reranking and model loads
    (`load_s`, a cold start, also counted inside the stage that needed the model)."""
    out = dict.fromkeys(("llm_s", "tools_s", "search_s", *SEARCH_STAGES), 0.0)
    out["llm_calls"] = out["tool_calls"] = 0
    for e in trace:
        if e.get("event") == "llm":
            out["llm_calls"] += 1
            out["llm_s"] += e.get("latency_s", 0.0)
        elif e.get("event") == "tool_call":
            out["tool_calls"] += 1
            out["tools_s"] += e.get("duration_s", 0.0)
            if e.get("tool") == "search_corpus":
                out["search_s"] += e.get("duration_s", 0.0)
        elif e.get("event") == "tool_ok":
            for k, v in (e.get("timings") or {}).items():
                if k in out:
                    out[k] += v
    return {k: round(v, 4) if isinstance(v, float) else v for k, v in out.items()}


def _plain(content) -> list[dict]:
    """Content blocks as plain dicts (what the API accepts back and the cache stores)."""
    out = []
    for b in content:
        d = b if isinstance(b, dict) else b.model_dump(exclude_none=True)
        out.append(d)
    return out


class Agent:
    def __init__(self, model: str = "haiku", prompt: str = DEFAULT_PROMPT,
                 tools_version: str = "v1",
                 runtime: ToolRuntime | None = None, approver: Approver | None = None,
                 limits: Limits | None = None, effort: str | None = "low",
                 cache: ReplyCache | None = None, client=None, run_tag: str = "",
                 tool_names: list[str] | None = None, extra_tools: dict | None = None,
                 mcp=None, guard: bool = True, fallbacks: list[str] | None = None,
                 breaker: Breaker | None = None):
        """`mcp` (an McpTools connection) adds the MCP server's tools; a server tool
        replaces a local tool of the same name (list_course_runs moved to the server).
        `guard`: the guardrails of coursedeck.guard (input checks, PII masking, cleaning of
        tool results, the action policy, output checks); off only in tests of the bare
        loop. `fallbacks`: models tried after `model` fails (agent/fallback.py), with
        `breaker` skipping a model that keeps failing; none in the CLI and the evals."""
        self.guard = guard
        self.spec = MODELS[model]
        self.chain = [self.spec, *(MODELS[f] for f in fallbacks or ())]
        if any(s.provider != "anthropic" for s in self.chain):
            raise ValueError("the agent loop speaks the Anthropic API: fallbacks must be "
                             "Anthropic models")
        self.breaker = breaker
        self.llm_faults = parse_llm_faults()  # LLM_FAULTS: drills only, empty otherwise
        self.system = (PROMPTS / f"{prompt}.md").read_text(encoding="utf-8")
        self.prompt = prompt
        self.runtime = runtime or ToolRuntime(approver=approver)
        if mcp is not None:
            extra_tools = {**(extra_tools or {}), **mcp.definitions}
            self.runtime.remote.update(mcp.remote)
            if tool_names is None:
                local = [n for n in ("search_corpus", "list_course_runs", "create_deck_draft")
                         if n not in mcp.definitions]
                tool_names = [local[0], *mcp.names, *local[1:]]
        self.tools = tool_definitions(tool_names, tools_version, extra_tools)
        self.limits = limits or Limits()
        self.effort = effort
        self.cache = cache or ReplyCache()
        self._client = client
        self.run_tag = run_tag
        self._loop: asyncio.AbstractEventLoop | None = None  # for the sync wrappers

    @property
    def client(self):
        """An AsyncAnthropic client. The API passes the one it created at startup; the CLI
        gets its own on first use (bound to this agent's event loop)."""
        if self._client is None:
            self._client = anthropic.AsyncAnthropic(timeout=60.0, max_retries=2)
        return self._client

    def _sync(self, coro):
        """Run a coroutine on this agent's own event loop, kept across calls: the async
        client's connection pool belongs to the loop it was first used on."""
        if self._loop is None or self._loop.is_closed():
            self._loop = asyncio.new_event_loop()
        return self._loop.run_until_complete(coro)

    def _price(self, input_tokens: int, output_tokens: int, spec=None) -> float:
        """Upper-bound price (no cache discount) of a call with these token counts."""
        return (spec or self.spec).cost(Usage(input_tokens=input_tokens,
                                              output_tokens=output_tokens))

    def _request(self, messages: list, with_tools: bool, context: str | None = None) -> dict:
        system = [{"type": "text", "text": self.system,
                   # stable prefix (tools + system) is cached across steps and questions
                   "cache_control": {"type": "ephemeral"}}]
        if context:  # memory: changes between sessions, so after the cache breakpoint
            system.append({"type": "text", "text": context})
        req = {"model": self.spec.model_id, "max_tokens": self.limits.max_tokens,
               "system": system, "messages": messages}
        if self.tools:
            req["tools"] = self.tools
            if not with_tools:
                req["tool_choice"] = {"type": "none"}
        if self.effort:
            req["output_config"] = {"effort": self.effort}
        return req

    async def _call(self, req: dict, sink: Sink | None = None) -> tuple[dict, bool]:
        key = hashlib.sha256((self.run_tag + json.dumps(req, sort_keys=True,
                                                        ensure_ascii=False)).encode()).hexdigest()
        if key in self.cache.data:
            reply = self.cache.data[key]
            if sink is not None:  # a cached reply is "streamed" in one piece
                for b in reply["content"]:
                    if b["type"] == "text" and b.get("text"):
                        await sink({"event": "text", "text": b["text"]})
            return reply, True
        t0 = time.perf_counter()
        ttft = None
        if sink is None:
            resp = await self.client.messages.create(**req)
        else:
            async with self.client.messages.stream(**req) as stream:
                async for delta in stream.text_stream:
                    if ttft is None:
                        ttft = round(time.perf_counter() - t0, 3)
                    await sink({"event": "text", "text": delta})
                resp = await stream.get_final_message()
        u = resp.usage
        reply = {"content": _plain(resp.content), "stop_reason": resp.stop_reason,
                 "usage": {"input_tokens": u.input_tokens, "output_tokens": u.output_tokens,
                           "cache_read_tokens": u.cache_read_input_tokens or 0,
                           "cache_write_tokens": u.cache_creation_input_tokens or 0},
                 "latency_s": round(time.perf_counter() - t0, 3)}
        if ttft is not None:
            reply["ttft_s"] = ttft
        self.cache.data[key] = reply
        self.cache.dirty = True
        return reply, False

    async def _call_chain(self, req: dict, sink: Sink | None, trace: list[dict], step: int,
                          start: int = 0) -> tuple[dict, bool, int]:
        """One model call through the fallback chain, from model `start` on; returns the
        reply, whether it was replayed, and the index of the model that made it. Raises the
        error that ended the chain, or ModelsUnavailable if every breaker is open.

        The primary model's request is the same dict as without a chain, so the reply cache
        (and the committed eval replays) keep matching. When a streamed call fails midway,
        the client has seen part of its text: the sink then gets `fallback`, and the text
        of this step starts again from the next model."""
        failed = False
        for i in range(start, len(self.chain)):
            spec = self.chain[i]
            if self.breaker is not None and not self.breaker.allow(spec.alias):
                trace.append({"event": "llm_skipped", "step": step, "model": spec.alias,
                              "reason": "circuit_open"})
                continue
            if failed:
                trace.append({"event": "fallback", "step": step, "model": spec.alias})
                if sink is not None:
                    await sink({"event": "fallback", "model": spec.model_id})
            try:
                if spec.alias in self.llm_faults:
                    raise injected_error(spec.alias, self.llm_faults[spec.alias])
                reply, cached = await self._call(
                    req if spec is self.spec else {**req, "model": spec.model_id}, sink)
            except anthropic.APIError as e:  # after the SDK's own retries
                opened = self.breaker is not None and self.breaker.failure(spec.alias)
                trace.append({"event": "llm_error", "step": step, "model": spec.alias,
                              "kind": error_kind(e), "error": f"{type(e).__name__}: {e}",
                              **({"circuit": "opened"} if opened else {})})
                if not switchable(e):
                    raise
                failed = True
                last = e
                continue
            if self.breaker is not None:
                self.breaker.success(spec.alias)
            return reply, cached, i
        if failed:
            raise last
        raise ModelsUnavailable("every model's circuit breaker is open")

    async def acomplete(self, system: str, user: str,
                        max_tokens: int = 600) -> tuple[str, float]:
        """One call without tools (used for memory summaries); returns text and cost."""
        req = {"model": self.spec.model_id, "max_tokens": max_tokens,
               "system": [{"type": "text", "text": system}],
               "messages": [{"role": "user", "content": user}]}
        reply, _ = await self._call(req)
        self.cache.save()
        text = "".join(b.get("text", "") for b in reply["content"] if b["type"] == "text")
        return text, self.spec.cost(Usage(**reply["usage"]))

    def complete(self, system: str, user: str, max_tokens: int = 600) -> tuple[str, float]:
        return self._sync(self.acomplete(system, user, max_tokens))

    def run(self, question: str, history: list | None = None, context: str | None = None,
            known_ids: set[str] | None = None) -> RunResult:
        """Synchronous `arun` (CLI, chat, eval tasks)."""
        return self._sync(self.arun(question, history, context, known_ids))

    async def arun(self, question: str, history: list | None = None,
                   context: str | None = None, known_ids: set[str] | None = None,
                   sink: Sink | None = None) -> RunResult:
        """`history`: earlier turns as messages; `context`: memory for the system prompt;
        `known_ids`: chunk ids returned earlier in the session (citable again); `sink`:
        receives text deltas and tool events while the run goes on.

        With the guard on, nothing below this point sees the user's personal data: the
        question and the memory context are masked first, so the model, its tool arguments,
        the trace and the result only ever hold masks such as [PHONE_1]."""
        trace: list[dict] = [{"event": "start", "model": self.spec.model_id,
                              "prompt": self.prompt, "limits": asdict(self.limits)}]
        red, guard_events = Redactor(), []
        tainted, actions = False, set()  # injection seen in a tool result; side effects

        def note(event: dict) -> None:
            event = {"event": "guard", **event}
            guard_events.append(event)
            trace.append(event)

        if self.guard:
            found = scan(question)
            question = red.redact(question)
            if found:  # blocked before any model call: no cost, no tool
                note({"check": "injection_input", "action": "blocked",
                      "rules": sorted({f.rule for f in found})})
                trace.append({"event": "stop", "stop_reason": "blocked", "steps": 0,
                              "cost_usd": 0.0, "elapsed_s": 0.0})
                return RunResult(question, BLOCKED_ANSWER, "blocked", 0, Usage(), 0.0, [], [],
                                 [], [], trace, [], red.found, guard_events)
            context = red.redact(context) if context else context
            if red.found:
                note({"check": "pii_input", "action": "masked", "found": red.found})
        messages = list(history or []) + [{"role": "user", "content": question}]
        usage, cost, steps, tool_calls = Usage(), 0.0, 0, []
        returned_ids: set[str] = set()
        returned_urls: set[str] = set()
        known = set(known_ids or ())
        started = time.perf_counter()
        stop, final_text = "error", ""
        active = 0  # index in the chain of the model answering; a fallback stays for the run

        prompt_est = len(self.system + (context or "") + json.dumps(self.tools) +
                         json.dumps(messages, ensure_ascii=False)) // 3
        while True:
            # Projected cost of the next call: the conversation so far plus the new tool
            # results (~3 characters per token), and up to OUTPUT_EST output tokens. The check
            # runs before the call, so one large call cannot overshoot the budget.
            spec = self.chain[active]
            next_cost = self._price(prompt_est, OUTPUT_EST, spec)
            limit = None
            if steps >= self.limits.max_steps:
                limit = "max_steps"
            elif cost + next_cost > self.limits.max_cost_usd:
                limit = "budget"
            elif time.perf_counter() - started > self.limits.timeout_s:
                limit = "timeout"
            if limit:
                stop = limit
                trace.append({"event": "limit", "limit": limit, "steps": steps,
                              "cost_usd": round(cost, 6),
                              "next_call_estimate_usd": round(next_cost, 6)})
                # One last call without tools gives a partial answer; under the budget
                # limit its output is capped to what the budget has left.
                max_out = self.limits.max_tokens
                if limit == "budget":
                    left = self.limits.max_cost_usd - cost - self._price(prompt_est, 0, spec)
                    max_out = min(1500, int(left / spec.output_price * 1e6))
                reply = None
                if max_out >= 200:
                    messages.append({"role": "system", "content": (
                        f"Limit reached ({limit}). Answer now with what you found so far, "
                        "briefly, say that the answer may be incomplete, and do not call "
                        "tools.")})
                    req = self._request(messages, with_tools=False, context=context)
                    req["max_tokens"] = max_out
                    if sink is not None:
                        await sink({"event": "limit", "limit": limit})
                    try:  # a model error here used to escape the loop as a 500
                        reply, cached, active = await self._call_chain(
                            req, sink, trace, steps + 1, active)
                    except (anthropic.APIError, ModelsUnavailable):
                        messages.pop()  # the next turn of a chat must not carry it
                if reply is not None:
                    spec = self.chain[active]
                    u = Usage(**reply["usage"])
                    usage, cost = usage + u, cost + spec.cost(u)
                    trace.append({"event": "llm", "step": steps + 1, "final": True,
                                  "stop_reason": reply["stop_reason"], "cached": cached,
                                  **reply["usage"], **_timing(reply, cached),
                                  **({"model": spec.alias} if active else {})})
                    messages.append({"role": "assistant", "content": reply["content"]})
                    final_text = "".join(b.get("text", "") for b in reply["content"]
                                         if b["type"] == "text")
                else:
                    done = "; ".join(
                        f"{c['tool']}({json.dumps(c['args'], ensure_ascii=False)[:80]})"
                        for c in tool_calls)
                    why = ("the cost budget for this request is used up" if max_out < 200 else
                           f"{limit} reached, and the language model is unavailable")
                    final_text = (f"Stopped: {why}, so the answer is incomplete. Tool calls "
                                  f"made: {done or 'none'}.")
                break

            steps += 1
            try:
                reply, cached, active = await self._call_chain(
                    self._request(messages, with_tools=True, context=context), sink, trace,
                    steps, active)
            except (anthropic.APIError, ModelsUnavailable):  # in the trace already
                stop, final_text = "error", "The language model is unavailable right now."
                break
            spec = self.chain[active]
            u = Usage(**reply["usage"])
            usage, cost = usage + u, cost + spec.cost(u)
            prompt_est = u.prompt_tokens + u.output_tokens
            trace.append({"event": "llm", "step": steps, "stop_reason": reply["stop_reason"],
                          "cached": cached, "cost_usd": round(spec.cost(u), 6),
                          **reply["usage"], **_timing(reply, cached),
                          **({"model": spec.alias} if active else {})})
            content = reply["content"]
            messages.append({"role": "assistant", "content": content})
            calls = [b for b in content if b["type"] == "tool_use"]
            if reply["stop_reason"] != "tool_use" or not calls:
                stop = reply["stop_reason"]
                final_text = "".join(b.get("text", "") for b in content if b["type"] == "text")
                break
            results = []
            for b in calls:
                if sink is not None:
                    await sink({"event": "tool_call", "tool": b["name"], "args": b["input"]})
                blocked = None
                if self.guard and self.runtime.has_side_effect(b["name"]):
                    action = json.dumps(b["input"], sort_keys=True)  # a resend is the same
                    blocked = action_block_reason(b["name"], question, tainted,
                                                  len(actions - {action}))
                    if blocked is None:
                        actions.add(action)
                t_tool = time.perf_counter()
                if blocked:
                    note({"check": "action_policy", "tool": b["name"], "action": "blocked",
                          "reason": blocked})
                    out = Outcome(f"Blocked by policy: {blocked}. The action was not run and "
                                  "was not proposed to the user. Do not call it again in this "
                                  "request; tell the user why.", True, [])
                else:
                    # in a worker thread: search is CPU-bound, and the runtime's timeouts,
                    # backoff and the MCP bridge block
                    out = await asyncio.to_thread(self.runtime.execute, b["name"], b["input"])
                    if self.guard and not out.is_error and out.data is not None:
                        out, injected = self._clean(b["name"], out, red, note)
                        tainted |= injected
                tool_s = round(time.perf_counter() - t_tool, 4)
                if sink is not None:
                    await sink({"event": "tool_result", "tool": b["name"],
                                "is_error": out.is_error})
                tool_calls.append({"tool": b["name"], "args": b["input"],
                                   "is_error": out.is_error})
                trace.append({"event": "tool_call", "step": steps, "tool": b["name"],
                              "args": b["input"], "is_error": out.is_error,
                              "duration_s": tool_s, "result_preview": out.content[:300]})
                trace.extend(out.events)
                if out.data and b["name"] == "search_corpus":
                    returned_ids |= {h["chunk_id"] for h in out.data.get("results", [])}
                    returned_urls |= {h["url"] for h in out.data.get("results", [])
                                      if h.get("url")}
                results.append({"type": "tool_result", "tool_use_id": b["id"],
                                "content": out.content, "is_error": out.is_error})
            messages.append({"role": "user", "content": results})  # all results, one message
            prompt_est += sum(len(r["content"]) for r in results) // 3

        if self.guard and final_text:
            final_text, events = check_output(final_text, returned_urls, self.system, red)
            for e in events:
                note(e)
        cited = list(dict.fromkeys(CHUNK_ID_RE.findall(final_text)))
        trace.append({"event": "stop", "stop_reason": stop, "steps": steps,
                      "cost_usd": round(cost, 6),
                      "elapsed_s": round(time.perf_counter() - started, 2)})
        self.cache.save()
        return RunResult(question, final_text.strip(), stop, steps, usage, round(cost, 6),
                         tool_calls, cited,
                         [c for c in cited if c not in returned_ids | known],
                         sorted(returned_ids), trace, messages, red.found, guard_events,
                         self.chain[active].alias)

    @staticmethod
    def _clean(tool: str, out: Outcome, red: Redactor, note) -> tuple[Outcome, bool]:
        """A tool result with injected lines cut out and high-risk PII masked. The content
        is re-serialized only when something changed, so clean results stay byte-identical
        and the reply cache keeps matching."""
        data, findings, changed = clean_tool_data(out.data, red)
        if findings:
            note({"check": "injection_tool", "tool": tool, "action": "removed",
                  "rules": sorted({f.rule for f in findings})})
        if changed and not findings:
            note({"check": "pii_tool", "tool": tool, "action": "masked"})
        if not changed:
            return out, False
        return Outcome(json.dumps(data, ensure_ascii=False), False, out.events, data), bool(
            findings)


def console_approver(tool: str, args: dict) -> bool:
    print(f"\nThe agent wants to run {tool}:")
    print(json.dumps(args, ensure_ascii=False, indent=1)[:1500])
    return input("Allow? [y/N] ").strip().lower() in {"y", "yes", "т", "так"}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("question")
    ap.add_argument("--model", default="haiku", choices=list(MODELS))
    ap.add_argument("--prompt", default=DEFAULT_PROMPT)
    ap.add_argument("--no-mcp", action="store_true",
                    help="do not start the coursedeck-catalog MCP server (local tools only)")
    ap.add_argument("--trace", action="store_true", help="print the trace")
    args = ap.parse_args()
    load_dotenv()
    if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
        sys.stdout.reconfigure(encoding="utf-8")
    with contextlib.ExitStack() as stack:
        mcp = None if args.no_mcp else stack.enter_context(McpTools.stdio())
        agent = Agent(model=args.model, prompt=args.prompt, approver=console_approver, mcp=mcp)
        res = agent.run(args.question)
    print(res.answer)
    print(f"\n[{res.stop_reason}; {res.steps} steps; tools: "
          f"{[c['tool'] for c in res.tool_calls]}; ${res.cost_usd:.5f}]")
    if args.trace:
        print(json.dumps(res.trace, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
