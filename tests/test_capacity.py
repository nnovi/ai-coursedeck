"""Capacity fixes from the HW4 review: the search no longer queues whole behind one lock (a
busy reranker gives the hybrid ranking instead of a wait), the search and its models load at
start-up instead of in the first request, and a job counts one request per question against
a bounded queue."""

import logging
import threading
from dataclasses import replace

import fakeredis
import pytest
from fastapi.testclient import TestClient
from prometheus_client import REGISTRY
from qdrant_client import QdrantClient
from test_agent import call, reply, text
from test_api import HIT, A, B, FakeLLM, make_app
from test_rag_index import CHUNKS, BagOfWordsEmbedder, OverlapReranker

from coursedeck.agent import tools as tools_mod
from coursedeck.agent.tools import TIMINGS, SearchArgs
from coursedeck.api.settings import Settings, parse_keys
from coursedeck.api.store import Store
from coursedeck.rag.index import Retriever

QUERY = "grading problem sets"
KEYS = parse_keys("alice:eecs:alice-key-0123456789,bob:eaps:bob-key-0123456789ab")


def metric(name: str, **labels) -> float:
    return REGISTRY.get_sample_value(name, labels) or 0.0


class WarmEmbedder(BagOfWordsEmbedder):
    warmed = 0

    def warm(self):
        self.warmed += 1


class WarmReranker(OverlapReranker):
    warmed = 0

    def warm(self):
        self.warmed += 1


@pytest.fixture
def search(tmp_path, monkeypatch):
    """search_corpus over the stand-in retriever of test_rag_index (no models, no files)."""
    chunks = [{**c, "title": c["doc_id"], "url": ""} for c in CHUNKS]  # what the tool shows
    r = Retriever("structure", embedder=WarmEmbedder(), reranker=WarmReranker(),
                  client=QdrantClient(":memory:"), chunks=chunks, index_dir=tmp_path)
    monkeypatch.setattr(tools_mod, "retriever", lambda: r)
    monkeypatch.setattr(tools_mod, "WRITE_CACHES", False)
    return r


# --- 1. the search: two locks, and no wait for a busy reranker ------------------------------

def test_reranking_apart_gives_the_same_hits_as_the_whole_search(search):
    whole = search.search(QUERY, k=2, mode="hybrid_rerank", rerank_top=3)
    ranked = search.search(QUERY, k=3, mode="hybrid")
    apart = search.rerank(QUERY, ranked, 2)
    assert [h.chunk["chunk_id"] for h in apart] == [h.chunk["chunk_id"] for h in whole]
    assert all(h.rerank_score is not None for h in apart)


def test_a_busy_reranker_gives_the_hybrid_ranking_instead_of_a_wait(search, monkeypatch):
    monkeypatch.setattr(tools_mod, "RERANK_WAIT_S", 0.05)
    args = SearchArgs(query=QUERY, k=2)
    normal = tools_mod.search_corpus(args)
    assert "rerank_skipped" not in normal[TIMINGS] and "rerank_s" in normal[TIMINGS]
    with tools_mod.RERANK_LOCK:  # another search is reranking
        busy = tools_mod.search_corpus(args)
    t = busy[TIMINGS]
    # the cheap stages ran while the reranker was taken: they have their own lock
    assert t["rerank_skipped"] == 1 and "embed_s" in t and "rerank_s" not in t
    assert 0.04 <= t["rerank_wait_s"] < 1
    hybrid = search.search(QUERY, k=2, mode="hybrid")
    assert [h["chunk_id"] for h in busy["results"]] == [h.chunk["chunk_id"] for h in hybrid]


def test_without_a_wait_limit_the_search_waits_for_the_reranker(search, monkeypatch):
    """The CLI and the evals set no limit: their tool results never depend on the load."""
    monkeypatch.setattr(tools_mod, "RERANK_WAIT_S", None)
    tools_mod.RERANK_LOCK.acquire()
    threading.Timer(0.2, tools_mod.RERANK_LOCK.release).start()
    t = tools_mod.search_corpus(SearchArgs(query=QUERY, k=2))[TIMINGS]
    assert "rerank_skipped" not in t and t["rerank_wait_s"] >= 0.15 and "rerank_s" in t


@pytest.fixture
def api(tmp_path, monkeypatch):
    settings = Settings(api_keys=KEYS, use_mcp=False, tool_names=["search_corpus"])
    redis, llm = fakeredis.FakeAsyncRedis(decode_responses=True), FakeLLM()
    with TestClient(make_app(settings, redis, llm)) as client:
        client.settings, client.llm, client.store = settings, llm, Store(redis)
        yield client


def test_an_answer_without_reranking_says_so_and_is_not_cached(api, monkeypatch):
    def unranked(args):
        return {TIMINGS: {"rerank_wait_s": 2.0, "rerank_skipped": 1}, "results": [HIT]}

    spec = tools_mod.TOOLS["search_corpus"]
    monkeypatch.setitem(tools_mod.TOOLS, "search_corpus", replace(spec, handler=unranked))
    before = metric("coursedeck_degraded_answers_total", mode="no_rerank")
    for _ in range(2):
        api.llm.script = [reply(call("search_corpus", {"query": "12.010 grading"}),
                                stop="tool_use"),
                          reply(text(f"Problem sets 25% [{HIT['chunk_id']}]."))]
        r = api.post("/v1/ask", headers=A, json={"question": "How is 12.010 graded?"})
        body = r.json()
        assert r.status_code == 200 and body["stop_reason"] == "end_turn"
        assert body["degraded"]["mode"] == "no_rerank" and body["cached"] is False
        assert body["timings"]["rerank_wait_s"] == 2.0
    assert len(api.llm.requests) == 4  # the second request was not served from the cache
    assert metric("coursedeck_degraded_answers_total", mode="no_rerank") == before + 2


# --- 2. the cold start: everything the first search needs loads at start-up --------------

def test_warm_up_loads_the_index_and_both_models(search):
    t = tools_mod.warm_up()
    assert search.embedder.warmed == 1 and search.reranker.warmed == 1
    assert {"init_s", "embedder_s", "reranker_s", "total_s"} <= set(t)


def test_the_api_warms_the_search_up_before_it_serves(monkeypatch):
    calls = []
    monkeypatch.setattr(tools_mod, "warm_up", lambda: calls.append("warm") or {})
    settings = Settings(api_keys=KEYS, use_mcp=False, warm_up=True)
    app = make_app(settings, fakeredis.FakeAsyncRedis(decode_responses=True), FakeLLM())
    assert calls == []
    with TestClient(app) as c:
        assert calls == ["warm"]  # before the first request could arrive
        assert c.get("/health").status_code == 200


def test_a_failed_warm_up_is_logged_and_the_api_still_starts(monkeypatch, caplog):
    def broken():
        raise OSError("no space left for the model download")

    monkeypatch.setattr(tools_mod, "warm_up", broken)
    settings = Settings(api_keys=KEYS, use_mcp=False, warm_up=True)
    app = make_app(settings, fakeredis.FakeAsyncRedis(decode_responses=True), FakeLLM())
    with caplog.at_level(logging.ERROR, logger="coursedeck"), TestClient(app) as c:
        assert c.get("/health").status_code == 200
    assert "warm-up failed" in caplog.text


def test_warm_up_is_on_by_default_outside_the_tests(monkeypatch):
    monkeypatch.delenv("COURSEDECK_WARMUP", raising=False)
    assert Settings.from_env().warm_up is True and Settings().warm_up is False


# --- 3. jobs: one request per question, a bounded queue -----------------------------------

QUESTIONS = ["How is 12.010 graded?", "What is 18.404J about?", "Who teaches 6.006?"]


def test_a_job_counts_one_request_per_question(api):
    api.settings.rate_limit = 5
    assert api.post("/v1/jobs", headers=A, json={"questions": QUESTIONS}).status_code == 202
    r = api.post("/v1/jobs", headers=A, json={"questions": QUESTIONS})  # 3 + 3 > 5
    assert r.status_code == 429 and int(r.headers["Retry-After"]) > 0
    assert "per question" in r.json()["detail"]
    # the refused job did not use up the window: 3 + 1 + 1 = 5
    codes = [api.post("/v1/ask", headers=A, json={"question": f"Question {i}?"}).status_code
             for i in range(3)]
    assert codes == [200, 200, 429]


def test_the_job_queue_is_bounded(api):
    api.settings.job_queue_max, api.settings.jobs_per_key = 2, 10
    before = metric("coursedeck_rejected_requests_total", reason="job_queue_full")
    for headers in (A, B):
        assert api.post("/v1/jobs", headers=headers,
                        json={"questions": QUESTIONS[:1]}).status_code == 202
    r = api.post("/v1/jobs", headers=B, json={"questions": QUESTIONS[:1]})
    assert r.status_code == 503 and int(r.headers["Retry-After"]) > 0
    assert api.portal.call(api.store.queue_length) == 2
    assert metric("coursedeck_rejected_requests_total", reason="job_queue_full") == before + 1
    # a refused job is not counted against the rate limit either
    assert api.portal.call(api.store.r.get, "rl:" + next(
        k.key_id for k in KEYS.values() if k.name == "bob") + ":60") == "1"


def test_one_key_cannot_fill_the_queue(api):
    api.settings.jobs_per_key = 2
    ids = [api.post("/v1/jobs", headers=A, json={"questions": QUESTIONS[:1]}).json()["job_id"]
           for _ in range(2)]
    r = api.post("/v1/jobs", headers=A, json={"questions": QUESTIONS[:1]})
    assert r.status_code == 429 and "2 jobs" in r.json()["detail"]
    assert api.post("/v1/jobs", headers=B, json={"questions": QUESTIONS[:1]}).status_code == 202
    # a worker finishes one of alice's jobs: she may queue another
    taken = api.portal.call(api.store.next_job, "w1", 0.1)
    assert taken == ids[0]
    api.portal.call(api.store.finish_job, "w1", taken)
    assert api.post("/v1/jobs", headers=A, json={"questions": QUESTIONS[:1]}).status_code == 202


def test_an_expired_job_does_not_hold_its_keys_slot(api):
    api.settings.jobs_per_key = 1
    job_id = api.post("/v1/jobs", headers=A, json={"questions": QUESTIONS[:1]}).json()["job_id"]
    assert api.post("/v1/jobs", headers=A, json={"questions": QUESTIONS[:1]}).status_code == 429
    api.portal.call(api.store.r.delete, f"job:{job_id}")  # its TTL ran out
    assert api.post("/v1/jobs", headers=A, json={"questions": QUESTIONS[:1]}).status_code == 202
