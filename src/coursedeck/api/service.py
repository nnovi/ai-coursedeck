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
- answers citing a chunk id no tool returned.
"""

import hashlib
import json
import secrets
import time
import unicodedata
from dataclasses import asdict, dataclass, field
from functools import lru_cache
from pathlib import Path

from coursedeck.agent import tools
from coursedeck.agent.loop import DEFAULT_PROMPT, Agent, Limits, ReplyCache, Sink, stage_summary
from coursedeck.agent.runtime import ToolRuntime
from coursedeck.api.settings import ApiKey, Settings
from coursedeck.api.store import Reservation, Store
from coursedeck.guard.injection import scan
from coursedeck.guard.pii import Redactor
from coursedeck.llm.models import MODELS

CACHE_VERSION = "answer-v1"  # bump when the cached value's shape changes
CHUNKS = Path("data/rag/chunks.jsonl")
TOOLS_VERSION = "v1"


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
    trace: list[dict] = field(default_factory=list)

    def public(self) -> dict:
        d = self.__dict__.copy()
        d.pop("trace")
        return d


class AgentService:
    def __init__(self, settings: Settings, store: Store, llm, mcp: dict | None = None):
        """`llm`: the AsyncAnthropic client made at startup (a fake in tests); `mcp`: an
        McpTools connection per staff group."""
        self.settings, self.store, self.llm, self.mcp = settings, store, llm, mcp or {}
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
                      client=self.llm, tool_names=self.settings.tool_names, mcp=mcp)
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
        timings = {"total_s": round(time.perf_counter() - started, 4),
                   "ttft_s": round(first_text, 4) if first_text is not None else None,
                   **stage_summary(res.trace)}

        pending = []
        for action_id, tool, args in proposed:
            await self.store.add_pending(key.key_id, action_id, tool, args,
                                         self.settings.pending_ttl_s)
            pending.append({"action_id": action_id, "tool": tool, "args": args,
                            "confirm_url": f"/v1/actions/{action_id}/confirm",
                            "expires_in_s": self.settings.pending_ttl_s})
        # res.question is the masked question: the response, logs and cache never hold the
        # caller's personal data, only masks
        out = Answer(question=res.question, answer=res.answer, stop_reason=res.stop_reason,
                     citations=res.citations, steps=res.steps, cost_usd=res.cost_usd,
                     cached=False, model=self.model_id, prompt=self.prompt,
                     pending_actions=pending, tool_calls=res.tool_calls,
                     usage=asdict(res.usage), timings=timings, pii_masked=res.pii,
                     guard=res.guard, unverified_citations=res.unknown_citations,
                     trace=res.trace)
        cacheable = (self.settings.cache_ttl_s > 0 and res.stop_reason == "end_turn"
                     and res.answer and not pending and not res.unknown_citations
                     and not res.pii and not res.guard
                     and not any(c["is_error"] for c in res.tool_calls))
        if cacheable:
            value = out.public()
            # what describes this run, not the answer: a cache hit costs and takes nothing
            for k in ("question", "cached", "cost_usd", "pending_actions", "usage", "timings",
                      "pii_masked", "guard", "unverified_citations"):
                value.pop(k)
            await self.store.set_answer(self.cache_key(question, key), value,
                                        self.settings.cache_ttl_s)
        return out
