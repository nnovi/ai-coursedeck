import json

import pytest
from qdrant_client import QdrantClient

from coursedeck.llm.base import LLMResponse, Usage
from coursedeck.rag.answer import (
    DONT_KNOW,
    Answerer,
    LLMCache,
    Source,
    check_claims,
    route,
    select_sources,
)
from coursedeck.rag.index import Hit, Retriever
from tests.test_rag_index import CHUNKS, BagOfWordsEmbedder, OverlapReranker

COURSE_CHUNKS = [
    {**CHUNKS[2], "course_id": "12.010", "year": 2024, "n_tokens": 20, "title": "Syllabus",
     "version": "Fall 2024", "course_title": "Scientific Programming", "section": "Grading",
     "url": "https://example.org/f24"},
    {**CHUNKS[3], "course_id": "12.010", "year": 2011, "n_tokens": 20, "title": "Syllabus",
     "version": "Fall 2011", "course_title": "Scientific Programming", "section": "Grading",
     "url": "https://example.org/f11"},
]


class FakeAdapter:
    """Returns a fixed reply and records the requests."""

    def __init__(self, reply: dict):
        self.reply, self.requests = reply, []

    def complete(self, request):
        self.requests.append(request)
        return LLMResponse(json.dumps(self.reply), "end_turn", Usage(1000, 50), 0.5)


def make(tmp_path, reply, **kw):
    retriever = Retriever("structure", embedder=BagOfWordsEmbedder(), reranker=OverlapReranker(),
                          client=QdrantClient(":memory:"), chunks=COURSE_CHUNKS,
                          index_dir=tmp_path)
    adapter = FakeAdapter(reply)
    return Answerer(retriever, adapter=adapter, cache=LLMCache(tmp_path / "llm.json"), **kw), adapter


def test_route_course_and_year():
    assert route("Grading in 12.010 in Fall 2011?", COURSE_CHUNKS) == {"course_id": "12.010",
                                                                       "year": 2011}
    assert route("Grading in 12.010?", COURSE_CHUNKS) == {"course_id": "12.010", "is_latest": True}
    # a year without a run of that course falls back to the latest run
    assert route("12.010 in 2030", COURSE_CHUNKS) == {"course_id": "12.010", "is_latest": True}
    assert route("What is grading?", COURSE_CHUNKS) == {}


def test_select_sources_respects_budget():
    hits = [Hit({**CHUNKS[0], "n_tokens": n, "chunk_id": str(i)}, 0.0) for i, n in
            enumerate([300, 900, 200])]
    picked = select_sources(hits, budget=600)
    assert [s.chunk["chunk_id"] for s in picked] == ["0", "2"]  # 900 skipped, 200 still fits
    assert [s.n for s in picked] == [1, 2]


def test_check_claims_verifies_quotes_and_numbers():
    sources = [Source(1, COURSE_CHUNKS[0], 0.9)]
    claims = check_claims([
        {"text": "Problem sets are 35%.", "sources": [1], "quote": "problem  sets 35% of the grade"},
        {"text": "Invented.", "sources": [1], "quote": "exams are 90%"},
        {"text": "Bad source.", "sources": [7], "quote": "problem sets"},
    ], sources)
    assert [c.quote_found for c in claims] == [True, False, False]
    assert [c.valid_sources for c in claims] == [True, True, False]


def test_answer_cites_routed_run(tmp_path):
    reply = {"answerable": True, "claims": [
        {"text": "In Fall 2011 problem sets were 50%.", "sources": [1],
         "quote": "problem sets 50%"}]}
    a, adapter = make(tmp_path, reply)
    ans = a.answer("Grading problem sets in 12.010 in 2011")
    assert ans.filters == {"course_id": "12.010", "year": 2011}
    assert [s.chunk["year"] for s in ans.sources] == [2011]  # the 2024 run is filtered out
    assert ans.status == "answered" and ans.claims[0].quote_found
    assert "[1]" in ans.text and "https://example.org/f11" in ans.text
    assert "Fall 2011" in adapter.requests[0].messages[0].parts[0].text


def test_unanswerable_reply_and_cache(tmp_path):
    a, _ = make(tmp_path, {"answerable": False, "claims": []})
    ans = a.answer("Grading problem sets in 12.010?")
    assert ans.status == "unknown_model" and ans.text == DONT_KNOW["en"]
    a.cache.save()
    b, adapter_b = make(tmp_path, {"answerable": True, "claims": []})  # cache wins
    again = b.answer("Grading problem sets in 12.010?")
    assert again.cached and again.status == "unknown_model" and not adapter_b.requests


def test_retrieval_gate_skips_the_model(tmp_path):
    a, adapter = make(tmp_path, {"answerable": True, "claims": []}, min_rerank=0.5)
    ans = a.answer("Що таке квантова хромодинаміка?")
    assert ans.status == "unknown_retrieval" and ans.text == DONT_KNOW["uk"]
    assert not adapter.requests


@pytest.mark.parametrize("version", ["v1", "v2"])
def test_prompt_versions_exist(version, tmp_path):
    a, _ = make(tmp_path, {"answerable": False, "claims": []}, prompt=version)
    assert "sources" in a.system.lower()
