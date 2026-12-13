"""The agent's tools: argument and result schemas (Pydantic), handlers, and tool specs.

Descriptions of tools and arguments live in prompts/tools/<version>.json, versioned like
prompts; the code owns types and limits. `tool_definitions()` merges the two into the
Anthropic tool format. Every tool does one thing:

- search_corpus: hybrid search + reranking over the block-2 corpus (read-only);
- list_course_runs: the runs of one course in the library (read-only);
- create_deck_draft: saves a presentation draft to the outbox (side effect: the runtime asks
  a human to confirm first, and an idempotency key makes a repeated call a no-op).
"""

import hashlib
import json
import os
import re
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

TOOL_PROMPTS = Path("prompts/tools")
OUTBOX = Path("outbox/decks")
COURSE_ID = r"^[A-Za-z0-9.\-]{1,16}$"
CHUNK_ID_RE = re.compile(r"\[([A-Za-z0-9_.\-]+#\d{3})\]")
# A handler may return its stage timings under this key. The runtime moves them to the
# trace before the result is validated: timings differ on every call, and a tool result the
# model sees must be the same for the same input (or the reply cache misses).
TIMINGS = "_timings"


class Args(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Result(BaseModel):
    model_config = ConfigDict(extra="ignore")


# --- search_corpus ------------------------------------------------------------------------

class SearchArgs(Args):
    query: str = Field(min_length=3, max_length=300)
    course_id: str | None = Field(default=None, pattern=COURSE_ID)
    year: int | None = Field(default=None, ge=1900, le=2100)
    lang: Literal["en", "uk"] | None = None
    k: int = Field(default=5, ge=1, le=8)


class SearchHit(Result):
    chunk_id: str
    doc_id: str
    course_id: str
    course_run: str
    title: str
    section: str
    url: str
    text: str


class SearchResult(Result):
    results: list[SearchHit]


@lru_cache(maxsize=1)
def _retriever():
    from coursedeck.rag.index import Retriever

    return Retriever("structure")


_RETRIEVER_INIT = threading.Lock()


def retriever():
    """The process's one retriever. Made under a lock: two first calls at once would open
    the local Qdrant folder twice, and the second open fails."""
    with _RETRIEVER_INIT:
        return _retriever()


# Two locks, because the stages of a search share no state across them. The local Qdrant
# client, BM25 and the query-embedding cache are not safe for concurrent threads (INDEX_LOCK:
# about 0.15 s per search); neither is the rerank cache (RERANK_LOCK: about 5 s of
# cross-encoder on CPU). A search waiting for the reranker no longer holds up the cheap
# stages of the others. Two reranks at once would not raise the throughput: one already
# takes every core.
INDEX_LOCK = threading.Lock()
RERANK_LOCK = threading.Lock()
# How long a search waits for the reranker before it returns the hybrid ranking without it
# (the answer then says `degraded: no_rerank`). The image sets 2 s for the API and the
# worker. Unset, a search waits as long as it takes: the CLI and the evals do, so their
# tool results never depend on the load.
_RERANK_WAIT = os.environ.get("COURSEDECK_RERANK_WAIT_S", "")
RERANK_WAIT_S: float | None = float(_RERANK_WAIT) if _RERANK_WAIT else None
# The API sets this to 0: writing the embedding cache (several MB) after every new query
# would slow requests down; the cache files in the image are for replays, not for traffic.
WRITE_CACHES = os.environ.get("COURSEDECK_SEARCH_CACHE_WRITE", "1") != "0"


# Hybrid candidates the cross-encoder rescores per search. Reranking is most of a search on
# CPU and grows linearly with this number: 30 candidates took about 8.5 s per new query in
# the HW4 benchmark. 15 kept retrieval recall and the agent task pass rate (REPORT §9); the
# block-2 RAG pipeline keeps its own default of 30.
RERANK_TOP = int(os.environ.get("COURSEDECK_RERANK_TOP", "15"))


def search_corpus(args: SearchArgs) -> dict:
    filters = {k: v for k, v in (("course_id", args.course_id), ("year", args.year),
                                 ("lang", args.lang)) if v is not None}
    t0 = time.perf_counter()
    timings: dict = {}
    with INDEX_LOCK:
        t1 = time.perf_counter()
        timings["lock_wait_s"] = t1 - t0  # queued behind the cheap stages of other searches
        r = retriever()  # the first call loads the chunks, builds BM25 and opens Qdrant
        timings["init_s"] = time.perf_counter() - t1
        loads = r.load_s
        # the hybrid ranking's top RERANK_TOP: the same candidates the whole search reranks
        ranked = r.search(args.query, RERANK_TOP, "hybrid", filters or None, timings=timings)
        if WRITE_CACHES:
            r.embedder.save()
    t2 = time.perf_counter()
    reranker_free = RERANK_LOCK.acquire(timeout=-1 if RERANK_WAIT_S is None else RERANK_WAIT_S)
    timings["rerank_wait_s"] = time.perf_counter() - t2  # the saturation point
    if reranker_free:
        try:
            hits = r.rerank(args.query, ranked, args.k, timings)
            if WRITE_CACHES:
                r.reranker.save()
        finally:
            RERANK_LOCK.release()
    else:  # degrade, do not queue: the hybrid order (R@5 0.87 instead of 1.00, REPORT §9.7)
        hits, timings["rerank_skipped"] = ranked[: args.k], 1
    if r.load_s != loads:
        timings["load_s"] = r.load_s - loads
    return {TIMINGS: {k: round(v, 4) for k, v in timings.items()}, "results": [{
        "chunk_id": h.chunk["chunk_id"], "doc_id": h.chunk["doc_id"],
        "course_id": h.chunk.get("course_id") or "", "course_run": h.chunk.get("version") or "",
        "title": h.chunk["title"][:120], "section": (h.chunk.get("section") or "")[-150:],
        "url": h.chunk.get("url") or "", "text": h.chunk["text"],
    } for h in hits]}


def warm_up() -> dict:
    """Everything the first search of a process would load: the chunks, BM25 and Qdrant
    (about 12 s), then both models with one inference each (about 5 s). The API and the job
    worker run it at start-up, so no request pays the cold start. Seconds per part."""
    t0 = time.perf_counter()
    with INDEX_LOCK:
        r = retriever()
        t1 = time.perf_counter()
        r.embedder.warm()
        t2 = time.perf_counter()
    with RERANK_LOCK:
        r.ensure_reranker().warm()
    t3 = time.perf_counter()
    return {"init_s": round(t1 - t0, 2), "embedder_s": round(t2 - t1, 2),
            "reranker_s": round(t3 - t2, 2), "total_s": round(t3 - t0, 2)}


# --- list_course_runs ---------------------------------------------------------------------

class RunsArgs(Args):
    course_id: str = Field(pattern=COURSE_ID)


class CourseRun(Result):
    version: str
    year: int | None
    is_latest: bool
    document_kinds: list[str]


class RunsResult(Result):
    course_id: str
    course_title: str
    runs: list[CourseRun]


class ToolError(Exception):
    """An error the model can act on (bad course id, missing data); sent back as text."""


def list_course_runs(args: RunsArgs) -> dict:
    chunks = [c for c in retriever().chunks if c.get("course_id") == args.course_id]
    if not chunks:
        raise ToolError(f"course {args.course_id!r} is not in the library")
    runs: dict[str, dict] = {}
    for c in chunks:
        run = runs.setdefault(c["version"], {"version": c["version"], "year": c.get("year"),
                                             "is_latest": c.get("is_latest", True),
                                             "document_kinds": set()})
        run["document_kinds"].add(c["kind"])
    return {"course_id": args.course_id, "course_title": chunks[0].get("course_title") or "",
            "runs": [{**r, "document_kinds": sorted(r["document_kinds"])}
                     for r in sorted(runs.values(), key=lambda r: r["year"] or 0)]}


# --- create_deck_draft --------------------------------------------------------------------

class Slide(Args):
    title: str = Field(min_length=1, max_length=120)
    bullets: list[str] = Field(min_length=1, max_length=6)
    sources: list[str] = Field(min_length=1)


class DeckArgs(Args):
    course_id: str = Field(pattern=COURSE_ID)
    title: str = Field(min_length=3, max_length=120)
    slides: list[Slide] = Field(min_length=1, max_length=12)


class DeckResult(Result):
    deck_id: str
    status: Literal["created", "already_exists"]
    path: str


def idempotency_key(args: DeckArgs) -> str:
    """Same course, title and slides -> same key, so a repeated or retried call is a no-op."""
    canonical = json.dumps(args.model_dump(), sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(canonical.encode()).hexdigest()[:16]


def create_deck_draft(args: DeckArgs, outbox: Path | None = None) -> dict:
    outbox = outbox or OUTBOX
    key = idempotency_key(args)
    path = outbox / f"deck-{key}.json"
    if path.exists():
        return {"deck_id": key, "status": "already_exists", "path": path.name}
    outbox.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"deck_id": key, **args.model_dump()}, ensure_ascii=False,
                              indent=1), encoding="utf-8")
    tmp.replace(path)  # atomic: a crash never leaves a half-written draft under the key
    # the file name only: the model needs no local directory, and the reply stays the same
    # wherever the outbox is (the evals use a temporary one), so cached replies replay
    return {"deck_id": key, "status": "created", "path": path.name}


# --- specs --------------------------------------------------------------------------------

@dataclass(frozen=True)
class ToolSpec:
    name: str
    args_model: type[Args]
    result_model: type[Result]
    handler: Callable[[Args], dict]
    side_effect: bool = False  # needs human confirmation; never retried automatically
    safe_to_retry: bool = True  # read-only: retried with backoff on timeout / 429 / 503
    timeout_s: float = 30.0


TOOLS: dict[str, ToolSpec] = {t.name: t for t in [
    ToolSpec("search_corpus", SearchArgs, SearchResult, search_corpus, timeout_s=60.0),
    ToolSpec("list_course_runs", RunsArgs, RunsResult, list_course_runs),
    ToolSpec("create_deck_draft", DeckArgs, DeckResult, create_deck_draft, side_effect=True,
             safe_to_retry=False),
]}


def _describe(schema: dict, descriptions: dict) -> dict:
    """Pydantic JSON schema with the argument descriptions from the prompts file."""
    schema = json.loads(json.dumps(schema))
    for name, prop in schema.get("properties", {}).items():
        if name in descriptions:
            prop["description"] = descriptions[name]
    return schema


def tool_definitions(names: list[str] | None = None, version: str = "v1",
                     extra: dict | None = None) -> list[dict]:
    """Anthropic tool definitions. `extra` maps a name to a ready definition (MCP tools)."""
    texts = json.loads((TOOL_PROMPTS / f"{version}.json").read_text(encoding="utf-8"))
    out = []
    for name in names if names is not None else list(TOOLS):
        if extra and name in extra:
            out.append(extra[name])
            continue
        spec, text = TOOLS[name], texts[name]
        missing = set(spec.args_model.model_fields) - set(text["args"])
        if missing:
            raise ValueError(f"{name}: no description for arguments {sorted(missing)}")
        out.append({"name": name, "description": text["description"],
                    "input_schema": _describe(spec.args_model.model_json_schema(),
                                              text["args"])})
    return out
