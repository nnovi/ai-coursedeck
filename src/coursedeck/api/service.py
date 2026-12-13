"""One question through the agent, as the API and the job worker run it: the answer cache,
the per-key budget, the agent with the caller's MCP group, and pending actions.

What goes into the answer-cache key: everything the answer depends on. That is the
normalized question, the model, the prompt and tool-description versions (including the
MCP server's tool definitions), the corpus version and the caller's staff group. The group
matters because the staff notes one group may read must never be served from the cache to
another.

What is never cached (see README, "What is not cached"):
- errors and partial answers (any stop other than end_turn, any failed tool call);
- answers that proposed an action: the action is per caller and must be confirmed;
- answers citing a chunk id no tool returned;
- degraded answers (a fallback model's, one without reranking, or search only): once the primary model is back,
  the same question gets its normal answer.

Degradation, in order (README, "When a dependency fails"):
1. the answer cache: a question answered before needs no model at all;
2. the primary model, then the fallback models (agent/fallback.py, with a circuit
   breaker); the answer says `degraded.mode = "fallback_model"`;
   A search that finds the reranker busy longer than RERANK_WAIT_S returns the hybrid
   order instead of waiting: `degraded.mode = "no_rerank"`, a full answer, not cached;
3. no model answers: the search runs without one and the answer lists the best passages
   with their citations, saying plainly that it is not a written answer
   (`stop_reason = "degraded"`, `degraded.mode = "search_only"`, HTTP 200);
4. the search fails too: `stop_reason = "error"`, and the API answers 503 with Retry-After.
"""

import asyncio
import hashlib
import json
import logging
import secrets
import time
import unicodedata
from dataclasses import asdict, dataclass, field
from functools import lru_cache
from pathlib import Path

from coursedeck.agent import tools
from coursedeck.agent.fallback import Breaker
from coursedeck.agent.loop import DEFAULT_PROMPT, Agent, Limits, ReplyCache, Sink, stage_summary
from coursedeck.agent.runtime import ToolRuntime
from coursedeck.api.settings import ApiKey, Settings
from coursedeck.api.store import Reservation, Store
from coursedeck.guard.injection import scan
from coursedeck.guard.pii import Redactor
from coursedeck.guard.policy import clean_tool_data
from coursedeck.llm.models import MODELS

log = logging.getLogger("coursedeck.api")
CACHE_VERSION = "answer-v1"  # bump when the cached value's shape changes
CHUNKS = Path("data/rag/chunks.jsonl")
TOOLS_VERSION = "v1"
SEARCH_ONLY_K = 3
SEARCH_ONLY_EXCERPT = 600  # characters of each passage
SEARCH_ONLY_HEADER = (
    "The language model is unavailable right now, so this is not a written answer: these "
    "are the passages of the course materials that best match your question. Ask again "
    "later for a full answer. / Мовна модель зараз недоступна, тому це не відповідь, а "
    "найближчі до запитання уривки матеріалів курсів. Спитайте пізніше, щоб отримати "
    "повну відповідь.")


def normalize(question: str) -> str:
    """Unicode NFKC, case-folded, whitespace collapsed, trailing punctuation dropped:
    "How is 12.010 graded?" and "how is  12.010 graded" share a cache entry."""
    q = " ".join(unicodedata.normalize("NFKC", question).split()).casefold()
    return q.rstrip(" ?!.;:")


@lru_cache(maxsize=1)
def corpus_version() -> str:
    """Hash of the chunk file the search runs on: a re-ingested corpus invalidates every
    cached answer."""
    return hashlib.sha256(CHUNKS.read_bytes()).hexdigest()[:16] if CHUNKS.exists() else "none"


class BudgetExceeded(Exception):
    pass


def has_pii(text: str) -> bool:
    return Redactor().redact(text) != text


def injection_rules(question: str) -> list[str]:
    """The input check, run by the API before the cache, the budget and the agent."""
    return sorted({f.rule for f in scan(question)})


@dataclass
class Answer:
    question: str
    answer: str
    stop_reason: str
    citations: list[str]
    steps: int
    cost_usd: float
    cached: bool
    model: str
    prompt: str
    pending_actions: list[dict] = field(default_factory=list)
    tool_calls: list[dict] = field(default_factory=list)
    usage: dict = field(default_factory=dict)  # tokens of this request (none when cached)
    timings: dict = field(default_factory=dict)  # seconds per stage, see stage_summary
    pii_masked: dict = field(default_factory=dict)  # kinds and counts, never the values
    guard: list[dict] = field(default_factory=list)  # what the guardrails did
    unverified_citations: list[str] = field(default_factory=list)
    degraded: dict | None = None  # None, or how this answer was made: mode, reason, model
    trace: list[dict] = field(default_factory=list)

    def public(self) -> dict:
        d = self.__dict__.copy()
        d.pop("trace")
        return d


class AgentService:
    def __init__(self, settings: Settings, store: Store, llm, mcp: dict | None = None,
                 breaker: Breaker | None = None):
        """`llm`: the AsyncAnthropic client made at startup (a fake in tests); `mcp`: an
        McpTools connection per staff group; `breaker`: the process's circuit breaker of
        the models (None: every call tries every model)."""
        self.settings, self.store, self.llm, self.mcp = settings, store, llm, mcp or {}
        self.breaker = breaker
        self.prompt = settings.prompt or DEFAULT_PROMPT
        self.model_id = MODELS[settings.model].model_id

    def cache_key(self, question: str, key: ApiKey) -> str:
        mcp = self.mcp.get(key.group)
        parts = {"v": CACHE_VERSION, "q": normalize(question), "model": self.model_id,
                 "prompt": self.prompt, "tools": TOOLS_VERSION,
                 "mcp_tools": sorted(json.dumps(d, sort_keys=True)
                                     for d in mcp.definitions.values()) if mcp else [],
                 "tool_names": self.settings.tool_names, "corpus": corpus_version(),
                 "rerank_top": tools.RERANK_TOP, "group": key.group,
                 "can_act": self.settings.can_act(key)}  # another tool set, another answer
        return hashlib.sha256(json.dumps(parts, sort_keys=True).encode()).hexdigest()

    async def cached(self, question: str, key: ApiKey) -> Answer | None:
        if self.settings.cache_ttl_s <= 0:  # the answer cache is off (benchmarks)
            return None
        if has_pii(question):  # personal questions are never cached (nor looked up)
            return None
        hit = await self.store.get_answer(self.cache_key(question, key))
        if hit is None:
            return None
        return Answer(**{**hit, "question": question, "cached": True, "cost_usd": 0.0})

    async def reserve(self, key: ApiKey) -> Reservation:
        res = await self.store.reserve(key.key_id, self.settings.request_max_usd,
                                       self.settings.daily_budget_usd)
        if res is None:
            raise BudgetExceeded(key.key_id)
        return res

    def agent(self, key: ApiKey, approver, max_cost_usd: float) -> Agent:
        """The agent for this key. A key without the right to act does not get the tools
        with side effects at all (least privilege), and its approver refuses anyway."""
        mcp = self.mcp.get(key.group)
        can_act = self.settings.can_act(key)
        runtime = ToolRuntime(approver=approver if can_act else (lambda tool, args: False))
        agent = Agent(model=self.settings.model, prompt=self.prompt, runtime=runtime,
                      limits=Limits(max_cost_usd=max_cost_usd), cache=ReplyCache(None),
                      client=self.llm, tool_names=self.settings.tool_names, mcp=mcp,
                      fallbacks=[m for m in self.settings.fallback_models
                                 if m != self.settings.model], breaker=self.breaker)
        if not can_act:
            agent.tools = [t for t in agent.tools if not runtime.has_side_effect(t["name"])]
        return agent

    async def run(self, question: str, key: ApiKey, reservation: Reservation,
                  sink: Sink | None = None) -> Answer:
        """Run the agent within the reserved budget; settle the budget, keep proposed
        actions pending for this key, and cache the answer if it may be cached."""
        proposed: list[tuple[str, str, dict]] = []

        def approver(tool: str, args: dict) -> str:  # never runs an action: keeps it pending
            action_id = secrets.token_urlsafe(9)
            proposed.append((action_id, tool, args))
            return action_id

        started, first_text = time.perf_counter(), None

        async def timed_sink(event: dict) -> None:
            nonlocal first_text
            if first_text is None and event.get("event") == "text":
                first_text = time.perf_counter() - started
            await sink(event)

        spent = reservation.usd  # if the run fails unexpectedly, the reservation is kept
        try:
            res = await self.agent(key, approver, reservation.usd).arun(
                question, sink=timed_sink if sink is not None else None)
            spent = res.cost_usd
        finally:
            await self.store.settle(reservation, spent)
        degraded, answer, stop, citations = None, res.answer, res.stop_reason, res.citations
        tool_calls, trace, guard = res.tool_calls, res.trace, res.guard
        model = MODELS[res.model].model_id if res.model else self.model_id
        if res.stop_reason == "error" and self.settings.degraded_search:
            found = await self.search_only(res.question)
            trace = [*trace, *found["events"]]
            guard = [*guard, *(e for e in found["events"] if e["event"] == "guard")]
            if found["hits"] is not None:
                answer, stop, citations = found["answer"], "degraded", found["citations"]
                tool_calls = [*tool_calls, found["tool_call"]]
                degraded = {"mode": "search_only", "reason": llm_failure(res.trace)}
                if sink is not None:
                    await sink({"event": "degraded", **degraded})
                    await sink({"event": "text", "text": answer})
        elif model != self.model_id:
            degraded = {"mode": "fallback_model", "model": model,
                        "reason": llm_failure(res.trace)}
        elif rerank_skipped(trace):
            degraded = {"mode": "no_rerank", "reason": "the reranker was busy with other "
                        "searches: the passages are in hybrid-search order"}
        timings = {"total_s": round(time.perf_counter() - started, 4),
                   "ttft_s": round(first_text, 4) if first_text is not None else None,
                   **stage_summary(trace)}

        pending = []
        for action_id, tool, args in proposed:
            await self.store.add_pending(key.key_id, action_id, tool, args,
                                         self.settings.pending_ttl_s)
            pending.append({"action_id": action_id, "tool": tool, "args": args,
                            "confirm_url": f"/v1/actions/{action_id}/confirm",
                            "expires_in_s": self.settings.pending_ttl_s})
        # res.question is the masked question: the response, logs and cache never hold the
        # caller's personal data, only masks
        out = Answer(question=res.question, answer=answer, stop_reason=stop,
                     citations=citations, steps=res.steps, cost_usd=res.cost_usd,
                     cached=False, model=model, prompt=self.prompt,
                     pending_actions=pending, tool_calls=tool_calls,
                     usage=asdict(res.usage), timings=timings, pii_masked=res.pii,
                     guard=guard, unverified_citations=res.unknown_citations,
                     degraded=degraded, trace=trace)
        cacheable = (self.settings.cache_ttl_s > 0 and res.stop_reason == "end_turn"
                     and degraded is None
                     and res.answer and not pending and not res.unknown_citations
                     and not res.pii and not res.guard
                     and not any(c["is_error"] for c in res.tool_calls))
        if cacheable:
            value = out.public()
            # what describes this run, not the answer: a cache hit costs and takes nothing
            for k in ("question", "cached", "cost_usd", "pending_actions", "usage", "timings",
                      "pii_masked", "guard", "unverified_citations", "degraded"):
                value.pop(k)
            await self.store.set_answer(self.cache_key(question, key), value,
                                        self.settings.cache_ttl_s)
        return out

    async def search_only(self, question: str) -> dict:
        """The answer when no model answers: the search alone, through the same runtime
        (validation, timeout, retries) and the same cleaning of tool results as in the
        agent. `question` is already masked. `hits` is None if the search failed too."""
        args = {"query": question[:300], "k": SEARCH_ONLY_K}
        t0 = time.perf_counter()
        out = await asyncio.to_thread(ToolRuntime().execute, "search_corpus", args)
        duration = round(time.perf_counter() - t0, 4)
        events = [{"event": "tool_call", "step": 0, "tool": "search_corpus", "args": args,
                   "is_error": out.is_error, "duration_s": duration,
                   "result_preview": out.content[:300]}, *out.events]
        tool_call = {"tool": "search_corpus", "args": args, "is_error": out.is_error}
        if out.is_error or out.data is None:
            events.append({"event": "degraded", "mode": "none",
                           "reason": "the search failed too"})
            return {"hits": None, "events": events, "tool_call": tool_call}
        data, findings, _ = clean_tool_data(out.data, Redactor())
        if findings:
            events.append({"event": "guard", "check": "injection_tool", "tool": "search_corpus",
                           "action": "removed", "rules": sorted({f.rule for f in findings})})
        hits = data.get("results", [])
        events.append({"event": "degraded", "mode": "search_only", "passages": len(hits)})
        return {"hits": hits, "events": events, "tool_call": tool_call,
                "answer": search_only_answer(hits),
                "citations": [h["chunk_id"] for h in hits]}


def search_only_answer(hits: list[dict]) -> str:
    if not hits:
        return (SEARCH_ONLY_HEADER + "\n\nThe search found no matching passage. / "
                "Пошук не знайшов відповідних уривків.")
    parts = [SEARCH_ONLY_HEADER]
    for i, h in enumerate(hits, 1):
        where = " — ".join(x for x in (h["title"], h["section"]) if x)
        text = " ".join(h["text"].split())
        if len(text) > SEARCH_ONLY_EXCERPT:
            text = text[:SEARCH_ONLY_EXCERPT].rsplit(" ", 1)[0] + " …"
        parts.append(f"{i}. {where} [{h['chunk_id']}]\n{text}" + (f"\n{h['url']}"
                                                                    if h["url"] else ""))
    return "\n\n".join(parts)


def rerank_skipped(trace: list[dict]) -> bool:
    """A search of this run returned without reranking (agent/tools.py, RERANK_WAIT_S)."""
    return any(e.get("event") == "tool_ok" and (e.get("timings") or {}).get("rerank_skipped")
               for e in trace)


async def warm_up_search() -> None:
    """The search and its models at start-up (API lifespan, job worker). A failure is
    logged, not fatal: the first search then loads them, as before."""
    try:
        log.info("search warmed up: %s", await asyncio.to_thread(tools.warm_up))
    except Exception:
        log.exception("search warm-up failed; the first search will load it")


def llm_failure(trace: list[dict]) -> str:
    """Why the model chain failed or moved on, from the trace: the kinds of the model
    errors (`connection`, `529`, `timeout`, ...) and open breakers."""
    kinds = [f"{e.get('model', '?')}: {e.get('kind', 'error')}" for e in trace
             if e.get("event") == "llm_error"]
    kinds += [f"{e['model']}: circuit_open" for e in trace if e.get("event") == "llm_skipped"]
    return "; ".join(dict.fromkeys(kinds)) or "unknown"
